from pathlib import Path
import time
import uuid
import numpy as np
import pandas as pd
import requests
from threadpoolctl import threadpool_limits
from ..features import build
from ..training import infer
from ..config import LABELS, RAW
from ..data import load
from .protocol import verify, model, utc
from .sources import fetch, request, decode, compare, DataIssue
from .storage import read, publish, digest, lock
from .reports import observations, validate, refresh, health


def clock():
    return pd.Timestamp.now(tz='UTC')


def event(root,kind,now,**values):
    payload={'event':kind,'at':utc(now).isoformat(),**values}
    publish(Path(root)/'monitoring_logs'/(uuid.uuid4().hex+'.json'),payload)
    return payload


def infer_record(artifact,bars,protocol,observed_at,retrieved_at,execution_at,quality,snapshot_file,snapshot,prospective):
    asof=utc(observed_at).floor('D')
    if bars.empty or bars.index[-1]!=asof or bars.index[-1]>retrieved_at:
        raise DataIssue('stale: latest closed daily candle absent')
    if not bars.index.is_monotonic_increasing or not bars.index.is_unique:
        raise DataIssue('Invalid daily order/duplicates')
    features=build(bars)
    trained=utc(artifact['trained_through'])
    features=features.loc[features.index>trained]
    if features.empty or features.index[-1]!=asof:
        raise DataIssue('stale: latest complete daily feature window unavailable')
    if features.index[0]!=trained+pd.Timedelta(days=1):
        raise DataIssue('Full causal post-training replay missing')
    if not quality.get('latest_source_compatible'):
        raise DataIssue('Daily/hourly source discrepancy or missing hourly coverage')
    start=time.perf_counter()
    labels,p,states,_=infer(artifact,features,continuation=True)
    latency=time.perf_counter()-start
    row=features.iloc[-1]
    warnings=['Model posterior is not calibrated semantic accuracy']
    if features.index.to_series().diff().dropna().ne(pd.Timedelta(days=1)).any():
        warnings.append('Replay contains historical feature gaps; frozen HMM resets across gaps')
    record={'schema':1,'prospective':prospective,'status':'success',
        'observation_timestamp':asof.isoformat(),'retrieval_timestamp':utc(retrieved_at).isoformat(),
        'execution_timestamp':utc(execution_at).isoformat(),
        'last_market_candle_open':(asof-pd.Timedelta(days=1)).isoformat(),
        'last_market_candle_available':asof.isoformat(),
        'model_version':artifact['version'],'model_sha256':protocol['model_sha256'],
        'protocol_hash':protocol['protocol_hash'],'feature_configuration_hash':protocol['feature_configuration_hash'],
        'features':{k:float(v) for k,v in row.items()},'selected_state':int(states[-1].argmax()),
        'regime':str(labels[-1]),'probabilities':dict(zip(LABELS,p[-1].tolist())),
        'state_probabilities':states[-1].tolist(),'confidence':float(p[-1].max()),
        'posterior_entropy':float(-(p[-1]*np.log(np.maximum(p[-1],1e-300))).sum()),
        'daily_realized_volatility_from_hourly_returns':quality.get('intraday_realized_volatility'),
        'rolling_daily_volatility_7d':float(row.volatility),'daily_log_return':float(row['return']),
        'freshness_seconds':float((utc(retrieved_at)-asof).total_seconds()),
        'inference_latency_seconds':latency,'inference':'causal forward filter; no smoothing',
        'snapshot_file':snapshot_file,'snapshot_hash':digest(snapshot),'data_quality':quality,'warnings':warnings}
    record['record_hash']=digest(record)
    return record


@threadpool_limits.wrap(limits=1)
def once(root,commissioning=False,fetcher=fetch,now_fn=clock):
    root=Path(root)
    with lock(root):
        attempt=uuid.uuid4().hex; now=utc(now_fn())
        event(root,'attempt_start',now,attempt_id=attempt,commissioning=commissioning)
        status='compatibility_error'; details={}
        try:
            protocol=verify(root)
            if not commissioning:
                # Reconstruct reports after a crash before attempting new work.
                refresh(root,protocol,now,lambda kind,d:event(root,kind,now,**d))
                records,invalid=observations(root,protocol)
                if invalid: raise ValueError('Invalid persisted observations')
                if len(records)>=30:
                    status='complete'
                elif any(r['observation_timestamp'][:10]==now.date().isoformat() for r in records):
                    status='duplicate'
                elif now.date().isoformat()<protocol['first_day'] or not protocol['slot_minutes_utc']<=((now-now.floor('D')).total_seconds()/60)<=protocol['deadline_minutes_utc']:
                    status='not_due'
                else:
                    status='ready'
            else:
                status='ready'
            if status=='ready':
                try:
                    bars,snapshot,quality=fetcher(now,protocol)
                except requests.RequestException as exc:
                    status='api_error'; raise exc
                except Exception as exc:
                    status='data_error'; raise exc
                retrieved=utc(now_fn())
                snapshot={**snapshot,'retrieval_started_at':now.isoformat(),'retrieval_finished_at':retrieved.isoformat()}
                snapshot_file=f'data_quality/snapshots/{attempt}.json'
                publish(root/snapshot_file,snapshot)
                publish(root/'data_quality'/f'{attempt}.json',quality)
                if retrieved.floor('D')!=now.floor('D'):
                    raise DataIssue('Retrieval crossed UTC observation date')
                execution=utc(now_fn())
                record=infer_record(model(),bars,protocol,now,retrieved,execution,quality,snapshot_file,snapshot,not commissioning)
                # Re-read actual wall clock after computation, not a fabricated slot time.
                record['execution_timestamp']=utc(now_fn()).isoformat()
                record['record_hash']=digest({k:v for k,v in record.items() if k!='record_hash'})
                if not commissioning and utc(record['execution_timestamp'])>now.floor('D')+pd.Timedelta(minutes=protocol['deadline_minutes_utc']):
                    raise DataIssue('Inference finished after the observation deadline; no prediction published')
                validate(record,protocol,root)
                directory='commissioning' if commissioning else 'predictions'
                filename=attempt if commissioning else now.date().isoformat()
                publish(root/directory/(filename+'.json'),record)
                status='success'; details={'prediction_file':f'{directory}/{filename}.json'}
        except Exception as exc:
            if isinstance(exc,DataIssue): status='stale_error' if str(exc).startswith('stale:') else 'data_error'
            elif status=='ready': status='compatibility_error'
            details={'error':f'{type(exc).__name__}: {exc}'}
        result=event(root,'attempt_result',utc(now_fn()),attempt_id=attempt,status=status,commissioning=commissioning,**details)
        if not commissioning and status not in ('compatibility_error',):
            try:
                refresh(root,protocol,utc(now_fn()))
            except Exception as exc:
                event(root,'report_error',utc(now_fn()),error=str(exc))
        return result


def monitor(root):
    started=clock(); session=uuid.uuid4().hex; ticks=time.monotonic()
    event(root,'session_start',started,session_id=session)
    try:
        while True:
            result=once(root)
            print(result,flush=True)
            if result['status']=='complete': break
            if result['status']=='compatibility_error':
                raise RuntimeError('Compatibility check failed; monitor stopped without changing model')
            p=verify(root)
            now=clock(); slot=now.floor('D')+pd.Timedelta(minutes=p['slot_minutes_utc'])
            deadline=now.floor('D')+pd.Timedelta(minutes=p['deadline_minutes_utc'])
            if now<slot: seconds=(slot-now).total_seconds()
            elif now>deadline or result['status'] in ('success','duplicate'):
                seconds=(slot+pd.Timedelta(days=1)-now).total_seconds()
            else: seconds=p['retry_seconds']
            # Short interruptible waits keep foreground Ctrl+C responsive.
            until=time.monotonic()+seconds
            while time.monotonic()<until:
                time.sleep(min(30,max(0,until-time.monotonic())))
    except KeyboardInterrupt:
        pass
    finally:
        event(root,'session_stop',clock(),session_id=session,elapsed_seconds=time.monotonic()-ticks)


def historical_source_check(root,now):
    p=verify(root); now=utc(now)
    historical=load(RAW).iloc[-7:]
    start=historical.index[0]-pd.Timedelta(days=1); end=historical.index[-1]
    rows=request('1d',now,start,end)
    _,remote=decode(rows,'1d',now)
    # Read the original hourly file, never write to it or use it for new predictions.
    hourly=pd.read_csv(RAW)
    stamps=pd.to_datetime(hourly.open_time,unit='ms',utc=True)
    hourly=hourly.loc[(stamps>=start)&(stamps<end)]
    from ..data import hourly_frame
    normalized=hourly_frame(hourly).reset_index()
    comparison=compare(remote,normalized,p['source_parity'])
    comparison.update(sample='historical source-consistency only; excluded from prospective observations',
                      retrieved_at=now.isoformat(),daily_response=rows)
    target=Path(root)/'data_quality'/('historical_overlap_'+now.strftime('%Y%m%dT%H%M%S%f')+'.json')
    publish(target,comparison)
    return comparison


def replay(root,record_path):
    """Read-only recomputation from the exact retrieved snapshot; never a new day."""
    root=Path(root).resolve(); file=Path(record_path).resolve()
    if not file.is_relative_to(root): raise ValueError('Record must belong to this prospective run')
    p=verify(root); record=validate(read(file),p,root)
    snapshot=read(root/record['snapshot_file'])
    _,bars=decode(snapshot['daily_response'],'1d',utc(snapshot['retrieval_started_at']))
    result=infer_record(model(),bars,p,utc(record['observation_timestamp']),
        utc(record['retrieval_timestamp']),utc(record['execution_timestamp']),record['data_quality'],
        record['snapshot_file'],snapshot,record['prospective'])
    for key in ('features','probabilities','state_probabilities','selected_state','regime','confidence'):
        if result[key]!=record[key]: raise ValueError('Replay mismatch: '+key)
    return {'record':str(file),'reproduced':True,'new_observation_created':False}
