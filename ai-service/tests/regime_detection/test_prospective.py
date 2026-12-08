"""Synthetic data is test-only; never used by the production prospective runner."""
import json
from pathlib import Path
import sys
import numpy as np
import pandas as pd
import pytest
import requests

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'src'))
from regime_detection.config import LABELS, OUTPUT
from regime_detection.prospective import protocol as prot, runner, reports
from regime_detection.prospective.storage import publish, read, digest, lock, path
from regime_detection.prospective.sources import compare, decode, DataIssue

# ✅ Fichiers live de HAR-LAD (paper-log) qui grandissent légitimement : exclus du hash baseline.
# Tous les autres fichiers (modèles, code, données historiques, résultats gelés) restent protégés.
LIVE_GROWING = {'ai-service/data/live/candles.csv','ai-service/data/live/forecasts.csv',
                'ai-service/data/live/run_log.csv','ai-service/results/live_eval_latest.json'}


@pytest.fixture
def context(tmp_path,monkeypatch):
    artifact=prot.model()
    config={'first_day':'2026-11-14','slot_minutes_utc':10,'deadline_minutes_utc':120,
        'model_version':artifact['version'],'model_sha256':prot.sha(prot.MODEL),
        'feature_configuration_hash':'test-feature-hash','protocol_hash':'test-protocol-hash',
        'source_parity':{'relative_tolerance':1e-7,'price_absolute_tolerance':1e-7,'volume_absolute_tolerance':1e-5}}
    monkeypatch.setattr(runner,'verify',lambda _:config)
    idx=pd.date_range('2024-01-01','2026-12-31',freq='D',tz='UTC')
    rng=np.random.default_rng(19); close=100*np.exp(np.cumsum(rng.normal(0,.01,len(idx))))
    bars=pd.DataFrame({'open':close,'high':close*1.02,'low':close*.98,'close':close,'volume':rng.uniform(50,100,len(idx))},index=idx)
    def fetch(now,p):
        return bars.loc[:now.floor('D')],{'synthetic_test_only':True,'date':now.isoformat()}, {'latest_source_compatible':True,'intraday_realized_volatility':.002}
    return tmp_path,config,bars,fetch


def execute(context,date='2026-11-14 00:11',**kwargs):
    root,p,bars,fetch=context
    now=pd.Timestamp(date,tz='UTC')
    return runner.once(root,fetcher=fetch,now_fn=lambda:now,**kwargs)


@pytest.mark.scientific
def test_frozen_historical_reproduction_and_model():
    assert prot.RAW.is_file(), f"Missing scientific dataset: {prot.RAW}"
    assert prot.model()['version']=='129529e9b41acd8a'
    result=prot.reproduce()
    assert result['rows']==420 and result['max_probability_error']<1e-10


@pytest.mark.scientific
def test_initialize_and_compatibility(tmp_path,monkeypatch):
    assert prot.RAW.is_file(), f"Missing scientific dataset: {prot.RAW}"
    p=prot.initialize(tmp_path,pd.Timestamp('2026-11-13 17:00',tz='UTC'))
    assert p['first_day']=='2026-11-14'
    assert prot.verify(tmp_path)==p
    monkeypatch.setattr(prot,'sha',lambda _: 'changed')
    with pytest.raises(ValueError,match='integrity'): prot.verify(tmp_path)


def test_one_shot_persistence_duplicate_and_causal_features(context):
    root,p,bars,fetch=context
    assert execute(context)['status']=='success'
    record=read(root/'predictions/2026-11-14.json')
    assert record['selected_state'] in range(5)
    assert record['confidence']==pytest.approx(max(record['probabilities'].values()))
    assert sum(record['state_probabilities'])==pytest.approx(1)
    expected=np.log(bars.close.loc['2026-11-14']/bars.close.loc['2026-11-13'])
    assert record['features']['return']==pytest.approx(expected)
    assert execute(context)['status']=='duplicate'
    assert len(list((root/'predictions').glob('*.json')))==1
    assert reports.health(root,p,pd.Timestamp('2026-11-14 01:00',tz='UTC'))['duplicate_attempts_prevented']==1
    assert (root/'daily_reports/2026-11-14.json').exists()


def test_no_backfill_and_missing_days(context):
    root,p,_,_=context
    assert execute(context,'2026-11-14 05:00')['status']=='not_due'
    assert execute(context,'2026-11-15 00:11')['status']=='success'
    h=reports.health(root,p,pd.Timestamp('2026-11-15 03:00',tz='UTC'))
    assert h['completed_days']==1 and h['expected_days']==2
    assert h['missing_days']==['2026-11-14'] and h['successful_day_rate']==.5
    assert not (root/'predictions/2026-11-14.json').exists()
    assert read(root/'daily_reports/2026-11-15.json')['previous_day_regime'] is None


@pytest.mark.parametrize('failure',['api','stale','parity','missing_features'])
def test_failures_do_not_publish(context,failure):
    root,p,bars,fetch=context; now=pd.Timestamp('2026-11-14 00:11',tz='UTC')
    def bad(now,p):
        if failure=='api': raise requests.ConnectionError('offline')
        b,s,q=fetch(now,p)
        if failure=='stale': b=b.iloc[:-1]
        if failure=='parity': q['latest_source_compatible']=False
        if failure=='missing_features': b=b.copy(); b.loc[b.index[-3],'close']=np.nan
        return b,s,q
    result=runner.once(root,fetcher=bad,now_fn=lambda:now)
    assert result['status'].endswith('_error')
    assert not list((root/'predictions').glob('*.json'))
    h=reports.health(root,p,now)
    assert h['completed_days']==0 and h['failed_inference_count']==1
    if failure=='api': assert h['api_failure_count']==1


def test_commissioning_never_counts(context):
    root,p,_,_=context
    assert execute(context,'2026-11-13 17:00',commissioning=True)['status']=='success'
    assert reports.health(root,p,pd.Timestamp('2026-11-14 03:00',tz='UTC'))['completed_days']==0
    assert len(list((root/'commissioning').glob('*.json')))==1


def test_restart_recovers_reports_and_releases_lock(context,monkeypatch):
    root,p,_,_=context
    original=runner.refresh
    calls=0
    def crash(*args,**kwargs):
        nonlocal calls
        calls+=1
        if calls==2: raise RuntimeError('simulated report-stage interruption')
        return original(*args,**kwargs)
    monkeypatch.setattr(runner,'refresh',crash)
    assert execute(context)['status']=='success'
    assert not (root/'daily_reports/2026-11-14.json').exists()
    monkeypatch.setattr(runner,'refresh',original)
    assert execute(context)['status']=='duplicate'
    assert (root/'daily_reports/2026-11-14.json').exists()
    assert reports.health(root,p,pd.Timestamp('2026-11-14 01:00',tz='UTC'))['recovery_events']==1
    with pytest.raises(RuntimeError):
        with lock(root): raise RuntimeError('crash')
    with lock(root): pass


def test_probability_corruption_not_counted(context):
    root,p,_,_=context; execute(context)
    file=root/'predictions/2026-11-14.json'; r=read(file)
    r['state_probabilities'][0]=-1
    r['record_hash']=digest({k:v for k,v in r.items() if k!='record_hash'})
    file.write_text(json.dumps(r))
    valid,invalid=reports.observations(root,p)
    assert not valid and len(invalid)==1


def test_atomic_no_overwrite_and_isolation(tmp_path):
    target=tmp_path/'record.json'; publish(target,{'v':1})
    with pytest.raises(FileExistsError): publish(target,{'v':2})
    assert read(target)=={'v':1}
    with pytest.raises(ValueError): path(OUTPUT.parent/'data/live/forecasts.csv')
    with pytest.raises(ValueError): path(OUTPUT/'historical_v2/model.json')
    with lock(tmp_path):
        with pytest.raises(OSError):
            with lock(tmp_path): pass
    # Repository integrity is checked by conftest.py.


def test_source_parity_and_closed_timestamp_validation():
    idx=pd.date_range('2026-11-13',periods=24,freq='h',tz='UTC')
    hourly=pd.DataFrame({'timestamp':idx,'open':100.,'high':102.,'low':99.,'close':101.,'volume':1.})
    daily=pd.DataFrame({'open':[100.],'high':[102.],'low':[99.],'close':[101.],'volume':[24.]},index=pd.DatetimeIndex([idx[0]+pd.Timedelta(days=1)]))
    tolerance={'relative_tolerance':1e-7,'price_absolute_tolerance':1e-7,'volume_absolute_tolerance':1e-5}
    assert compare(daily,hourly,tolerance)['all_overlapping_days_match']
    assert not compare(daily,hourly.iloc[:-1],tolerance)['all_overlapping_days_match']
    daily.loc[:,'close']=100.
    assert not compare(daily,hourly,tolerance)['all_overlapping_days_match']
    t=idx[0]; ms=int(t.timestamp()*1000)
    with pytest.raises(DataIssue,match='close timestamp'): decode([[ms,100,102,99,101,24,ms]],'1d',idx[-1]+pd.Timedelta(days=1))
    with pytest.raises(ValueError): prot.utc('2026-11-14')


def test_weekly_and_final_completion_requires_actual_records(context):
    root,p,_,_=context
    # Exercise a full synthetic run only inside pytest's isolated temporary folder.
    for day in pd.date_range('2026-11-14',periods=30,freq='D'):
        assert execute(context,str(day+pd.Timedelta(minutes=11)))['status']=='success'
        if day.day==20: assert (root/'weekly_reports/completed_07.json').exists()
        if day==pd.Timestamp('2026-12-12'): assert not (root/'final_report/report.json').exists()
    final=read(root/'final_report/report.json')
    assert final['reliability']['completed_days']==30 and final['status']=='complete'
    assert sum(final['prospective']['distribution'].values())==pytest.approx(1)
    assert np.asarray(final['prospective']['transition_counts']).sum()==29
    assert final['prospective']['confidence']['brier_score'] is None
    assert execute(context,'2026-12-14 00:11')['status']=='complete'


def test_late_inference_is_not_published(context):
    root,p,bars,fetch=context
    times=iter([pd.Timestamp('2026-11-14 01:59',tz='UTC')]+[pd.Timestamp('2026-11-14 02:01',tz='UTC')]*8)
    result=runner.once(root,fetcher=fetch,now_fn=lambda:next(times))
    assert result['status']=='data_error'
    assert not list((root/'predictions').glob('*.json'))


def test_saved_snapshot_corruption_blocks_count(context):
    root,p,_,_=context; execute(context)
    r=read(root/'predictions/2026-11-14.json')
    (root/r['snapshot_file']).write_text('{}')
    records,invalid=reports.observations(root,p)
    assert not records and invalid


def test_repeated_inference_is_identical_and_rejects_future(context):
    root,p,bars,fetch=context
    now=pd.Timestamp('2026-11-14 00:11',tz='UTC')
    b,s,q=fetch(now,p)
    args=(prot.model(),b,p,now,now,now,q,'unused',s,True)
    a=runner.infer_record(*args); other=runner.infer_record(*args)
    assert a['probabilities']==other['probabilities'] and a['features']==other['features']
    with pytest.raises(DataIssue): runner.infer_record(prot.model(),bars,p,now,now,now,q,'unused',s,True)