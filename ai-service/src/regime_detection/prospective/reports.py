from pathlib import Path
import numpy as np
import pandas as pd
from ..config import LABELS
from ..labeling import classify
from .protocol import utc, model, MODEL
from .storage import read, publish, digest


def validate(record,protocol,root,artifact=None):
    if record.get('record_hash')!=digest({k:v for k,v in record.items() if k!='record_hash'}):
        raise ValueError('Prediction checksum mismatch')
    if record['status']!='success' or record['protocol_hash']!=protocol['protocol_hash']:
        raise ValueError('Prediction status/protocol mismatch')
    if record['model_version']!=protocol['model_version'] or record['feature_configuration_hash']!=protocol['feature_configuration_hash']:
        raise ValueError('Prediction model/feature mismatch')
    day=utc(record['observation_timestamp'])
    retrieved=utc(record['retrieval_timestamp']); executed=utc(record['execution_timestamp'])
    if day!=day.floor('D') or not day<=retrieved<=executed:
        raise ValueError('Prediction chronology mismatch')
    if record['prospective']:
        if day.date().isoformat()<protocol['first_day'] or not day+pd.Timedelta(minutes=protocol['slot_minutes_utc'])<=executed<=day+pd.Timedelta(minutes=protocol['deadline_minutes_utc']):
            raise ValueError('Outside preregistered observation window')
    p=np.array(list(record['probabilities'].values()),dtype=float)
    states=np.array(record['state_probabilities'],dtype=float)
    if list(record['probabilities'])!=list(LABELS) or p.shape!=(5,) or states.shape!=(5,):
        raise ValueError('Posterior dimensions mismatch')
    for values in (p,states):
        if not np.isfinite(values).all() or (values<0).any() or not np.isclose(values.sum(),1,atol=1e-10):
            raise ValueError('Invalid posterior probabilities')
    artifact=model() if artifact is None else artifact
    label,expected=classify(states[None,:],artifact['profiles'],artifact['config']['confidence'])
    if not np.allclose(expected[0],p,atol=1e-10) or label[0]!=record['regime']:
        raise ValueError('Semantic mapping mismatch')
    if record['selected_state']!=int(states.argmax()) or not np.isclose(record['confidence'],p.max()):
        raise ValueError('Confidence or state mismatch')
    if not np.isfinite(list(record['features'].values())).all():
        raise ValueError('Invalid feature values')
    snapshot=(Path(root)/record['snapshot_file']).resolve()
    if not snapshot.is_relative_to(Path(root).resolve()) or digest(read(snapshot))!=record['snapshot_hash']:
        raise ValueError('Market snapshot missing/corrupt')
    if not record['data_quality']['latest_source_compatible']:
        raise ValueError('Incompatible daily/hourly data')
    return record


def observations(root,protocol):
    records=[]; invalid=[]
    artifact=model()
    for file in sorted((Path(root)/'predictions').glob('*.json')):
        try:
            r=validate(read(file),protocol,root,artifact)
            if not r['prospective'] or file.stem!=r['observation_timestamp'][:10]:
                raise ValueError('Wrong prediction date/name')
            records.append(r)
        except Exception as exc:
            invalid.append({'file':file.name,'error':str(exc)})
    days=[r['observation_timestamp'] for r in records]
    if len(days)!=len(set(days)):
        raise ValueError('Duplicate observation dates')
    return records,invalid


def health(root,protocol,now,records=None):
    now=utc(now)
    if records is None: records,invalid=observations(root,protocol)
    else: invalid=[]
    records=[r for r in records if utc(r['execution_timestamp'])<=now]
    end=now.floor('D')
    if now<end+pd.Timedelta(minutes=protocol['slot_minutes_utc']): end-=pd.Timedelta(days=1)
    if len(records)>=30: end=min(end,utc(records[29]['observation_timestamp']))
    first=pd.Timestamp(protocol['first_day'],tz='UTC')
    expected=[t.date().isoformat() for t in pd.date_range(first,end,freq='D')] if end>=first else []
    completed={r['observation_timestamp'][:10] for r in records}
    missing=[d for d in expected if d not in completed and now>pd.Timestamp(d,tz='UTC')+pd.Timedelta(minutes=protocol['deadline_minutes_utc'])]
    pending=[d for d in expected if d not in completed and d not in missing]
    events=[]
    for f in (Path(root)/'monitoring_logs').glob('*.json'):
        e=read(f)
        if utc(e['at'])<=now and not e.get('commissioning',False): events.append(e)
    results=[e for e in events if e['event']=='attempt_result']
    failed=[e for e in results if e['status'].endswith('_error')]
    successes=sum(e['status']=='success' for e in results)
    starts={e['attempt_id'] for e in events if e['event']=='attempt_start'}
    finishes={e['attempt_id'] for e in results}
    aged_starts={e['attempt_id'] for e in events if e['event']=='attempt_start' and (now-utc(e['at'])).total_seconds()>600}
    return {'expected_days':len(expected),'completed_days':len(records),'target_valid_days':30,
        'nominal_end_day':(first+pd.Timedelta(days=29)).date().isoformat(),
        'missing_days':missing,'pending_days':pending,'completed_dates':sorted(completed),
        'successful_day_rate':len(records)/len(expected) if expected else None,
        'successful_attempt_rate':successes/(successes+len(failed)) if successes+len(failed) else None,
        'failed_inference_count':len(failed),'api_failure_count':sum(e['status']=='api_error' for e in failed),
        'stale_data_events':sum(e['status']=='stale_error' for e in failed),
        'duplicate_records':0,'duplicate_attempts_prevented':sum(e['status']=='duplicate' for e in results),
        'interrupted_attempts':len(aged_starts-finishes),'pending_attempts':len((starts-finishes)-aged_starts),
        'recovery_events':sum(e['event']=='recovered_report' for e in events),
        'invalid_records':invalid,'monitoring_uptime_seconds':None,
        'uptime_note':'No system uptime claim; foreground session elapsed time is recorded separately',
        'complete':len(records)>=30 and not invalid}


def summary(records):
    n=len(records)
    matrix=np.zeros((5,5),dtype=int); state_matrix=np.zeros((5,5),dtype=int)
    runs={k:[] for k in LABELS}; last=None; run=0
    for r in records:
        adjacent=last is not None and utc(r['observation_timestamp'])-utc(last['observation_timestamp'])==pd.Timedelta(days=1)
        if adjacent:
            matrix[LABELS.index(last['regime']),LABELS.index(r['regime'])]+=1
            state_matrix[last['selected_state'],r['selected_state']]+=1
        if last is not None and (not adjacent or last['regime']!=r['regime']):
            runs[last['regime']].append(run); run=0
        run+=1; last=r
    if last: runs[last['regime']].append(run)
    counts=matrix.sum(axis=1,keepdims=True)
    transition=np.divide(matrix,counts,out=np.zeros((5,5)),where=counts>0)
    fields=('return','volatility','momentum','drawdown','trend')
    economic={}
    for label in LABELS:
        group=[r for r in records if r['regime']==label]
        economic[label]={'days':len(group),'features':{}}
        for name in fields:
            values=[r['features'][name] for r in group]
            economic[label]['features'][name]={'mean':float(np.mean(values)) if values else None,
                'median':float(np.median(values)) if values else None,'min':float(min(values)) if values else None,
                'max':float(max(values)) if values else None,'observations':values}
        economic[label]['mean_confidence']=float(np.mean([r['confidence'] for r in group])) if group else None
        economic[label]['positive_return_fraction']=float(np.mean([r['features']['return']>0 for r in group])) if group else None
        economic[label]['negative_return_fraction']=float(np.mean([r['features']['return']<0 for r in group])) if group else None
        economic[label]['weak_trend_fraction']=float(np.mean([abs(r['features']['trend'])<.2 for r in group])) if group else None
        other=[r['features']['volatility'] for r in records if r['regime']!=label]
        economic[label]['mean_rolling_volatility_relative_to_other_regimes']=(float(np.mean([r['features']['volatility'] for r in group])/np.mean(other)) if group and other and np.mean(other)>0 else None)
        economic[label]['intraday_realized_volatility_observations']=[r['daily_realized_volatility_from_hourly_returns'] for r in group]
    probs=np.array([list(r['probabilities'].values()) for r in records])
    return {'days':n,'label_order':list(LABELS),
        'distribution':{k:sum(r['regime']==k for r in records)/n if n else None for k in LABELS},
        'transition_counts':matrix.tolist(),'transition_probabilities':transition.tolist(),
        'transition_rows_with_evidence':(counts[:,0]>0).tolist(),
        'state_transition_counts':state_matrix.tolist(),
        'classification_consistency':float(np.trace(matrix)/matrix.sum()) if matrix.sum() else None,
        'state_persistence':float(np.trace(state_matrix)/state_matrix.sum()) if state_matrix.sum() else None,
        'durations_days':runs,'duration_note':'Runs break at missing days; boundary runs are censored',
        'confidence':{'mean':float(probs.max(axis=1).mean()) if n else None,
            'mean_semantic_probabilities':dict(zip(LABELS,probs.mean(axis=0).tolist())) if n else None,
            'mean_entropy':float(-(probs*np.log(np.maximum(probs,1e-300))).sum(axis=1).mean()) if n else None,
            'values':[r['confidence'] for r in records],
            'groups':{key:sum(lo<=r['confidence']<hi for r in records) for key,lo,hi in [('below_0.6',0,.6),('0.6_to_0.9',.6,.9),('0.9_to_1',.9,1.000001)]},
            'brier_score':None,'calibration_curve':None,'reason':'No independent regime ground truth'},
        'economic':economic,'rolling_last_7_completed':{'days':min(n,7),
            'mean_confidence':float(np.mean([r['confidence'] for r in records[-7:]])) if n else None},
        'interpretation':'Contemporaneous descriptive association, not predictive accuracy or profitability'}


def daily(record,prior):
    previous=next((r for r in prior if utc(record['observation_timestamp'])-utc(r['observation_timestamp'])==pd.Timedelta(days=1)),None)
    warnings=list(record['warnings'])
    recent=(prior+[record])[-7:]
    if previous and abs(record['confidence']-previous['confidence'])>.25: warnings.append('Confidence jump exceeds 0.25')
    if len(recent)>=7:
        diagnostics=summary(recent)
        if diagnostics['classification_consistency'] is not None and diagnostics['classification_consistency']<.5: warnings.append('More than half of adjacent classifications switched')
        if len({r['regime'] for r in recent})==1 and all(utc(recent[i]['observation_timestamp'])-utc(recent[i-1]['observation_timestamp'])==pd.Timedelta(days=1) for i in range(1,7)): warnings.append('Same regime for seven consecutive days')
        if sum(r['regime']=='Unknown' for r in recent)/7>.25: warnings.append('Frequent Unknown classifications')
        if not any(r['regime']=='Sideways Market' for r in prior+[record]): warnings.append('Sideways remains absent; do not force labels')
    if record['confidence']>=.9 and abs(record['features']['return'])>2*record['features']['volatility']: warnings.append('High confidence alongside a large daily return')
    if record['confidence']<.6 and abs(record['features']['return'])<.5*record['features']['volatility']: warnings.append('Low confidence alongside a small daily return')
    return {'observation':record,'previous_day_regime':previous['regime'] if previous else None,
        'previous_day_missing':previous is None,'transition_occurred':record['regime']!=previous['regime'] if previous else None,
        'confidence_change':record['confidence']-previous['confidence'] if previous else None,
        'rolling_probability_diagnostics':summary(recent)['confidence'],'warnings':warnings}


def refresh(root,protocol,now,event_callback=None):
    root=Path(root); records,invalid=observations(root,protocol)
    if invalid: raise ValueError('Corrupt prospective records: '+str(invalid))
    recovered=0
    for i,r in enumerate(records):
        target=root/'daily_reports'/f"{r['observation_timestamp'][:10]}.json"
        if not target.exists():
            report=daily(r,records[:i])
            report['monitoring_health_at_observation']=health(root,protocol,r['execution_timestamp'],records[:i+1])
            publish(target,report); recovered+=1
        stability=root/'stability'/f"{r['observation_timestamp'][:10]}.json"
        if not stability.exists(): publish(stability,summary(records[:i+1]))
    for end in range(7,len(records)+1,7):
        target=root/'weekly_reports'/f'completed_{end:02}.json'
        if not target.exists(): publish(target,{'sample':'prospective','completed_days':end,
            'latest_seven':summary(records[end-7:end]),'cumulative':summary(records[:end])})
    if recovered and event_callback: event_callback('recovered_report',{'count':recovered})
    h=health(root,protocol,now)
    historical=read(MODEL.parent/'core_hmm_5/test/metrics.json')
    report={'as_of':utc(now).isoformat(),'status':'complete' if h['complete'] else 'in_progress',
        'reliability':h,'prospective':summary(records),
        'historical_reference':{'sample':'historical_v2 holdout; excluded from prospective statistics',
            'rows':historical['rows'],'distribution':historical['distribution'],
            'state_persistence':historical['state_persistence'],'mean_confidence':historical['mean_confidence']},
        'limitations':['Thirty days cannot establish regime accuracy or trading profitability',
                      'No independently verified reference labels; Brier/calibration unavailable',
                      'Single asset and frozen model; missing Sideways is a limitation, not a target to fix'],
        'recommendation':'Continue unchanged observation; independently labeled evaluation before integration'}
    token=utc(now).strftime('%Y%m%dT%H%M%S%f')
    target=root/'reliability'/f'{token}.json'
    if not target.exists(): publish(target,report)
    if h['complete'] and not (root/'final_report/report.json').exists(): publish(root/'final_report/report.json',report)
    return report
