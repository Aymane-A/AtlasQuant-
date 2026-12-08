"""Read-only frozen-model diagnostic; run from any directory with --root."""
import argparse, hashlib, json, sys, time, zipfile
from pathlib import Path
from urllib.request import urlopen
from urllib.parse import urlencode
import numpy as np
import pandas as pd
from scipy.stats import ks_2samp, wasserstein_distance

HOUR=3600000
DATA_HASH='97a5632c4c436077ab4d5e41f898fc55447bb6a832d680b51443953aa0e70991'
MODEL_HASH='10b728272b3fda16e4c94ac3ad8a9c15ee21ff54ba36a44ca0493fd18d6cf08f'

def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def download(start,end):
    rows=[]
    while start<end:
        url='https://data-api.binance.vision/api/v3/klines?'+urlencode(dict(symbol='BTCUSDT',interval='1h',startTime=start,endTime=end-1,limit=1000))
        for attempt in range(3):
            try:
                with urlopen(url,timeout=30) as f: batch=json.load(f)
                break
            except OSError:
                if attempt==2: raise
                time.sleep(2**attempt)
        if not isinstance(batch,list) or not batch: raise ValueError('Empty or invalid Binance response')
        times=[int(k[0]) for k in batch]
        if times!=sorted(set(times)) or times[0]<start or times[-1]>=end or any(t%HOUR for t in times): raise ValueError('Invalid candle timestamps')
        rows.extend(k[:6] for k in batch if int(k[6])<end)
        start=times[-1]+HOUR
    return pd.DataFrame(rows,columns=['open_time','open','high','low','close','volume'])

def drift(a,b):
    a=np.asarray(a.dropna(),float); b=np.asarray(b.dropna(),float)
    if not len(a) or not len(b): return {'status':'insufficient_data'}
    edges=np.unique(np.quantile(a,np.linspace(0,1,11))[1:-1]); edges=np.r_[-np.inf,edges,np.inf]
    p=np.histogram(a,edges)[0]+0.5; q=np.histogram(b,edges)[0]+0.5; p=p/p.sum(); q=q/q.sum()
    return dict(n_reference=len(a),n_comparison=len(b),psi=float(np.sum((q-p)*np.log(q/p))),ks=float(ks_2samp(a,b).statistic),wasserstein=float(wasserstein_distance(a,b)),reference_quantiles=np.quantile(a,[0,.5,.95,.99,1]).tolist(),comparison_quantiles=np.quantile(b,[0,.5,.95,.99,1]).tolist())

def rates(t):
    out={}
    for c in ['robust_severity','iforest_severity','severity']:
        counts=t[c].value_counts().to_dict(); n=sum(counts.get(k,0) for k in ['Normal','Elevated','Extreme']); out[c]={'counts':counts,'scored':n,'alert_rate':(counts.get('Elevated',0)+counts.get('Extreme',0))/n if n else None}
    return out

def main():
    p=argparse.ArgumentParser(); p.add_argument('--root',type=Path,required=True); p.add_argument('--reports',type=Path,required=True); p.add_argument('--run',default='diagnostics_v1'); args=p.parse_args()
    root=args.root.resolve(); ai=root/'ai-service'; sys.path.insert(0,str(ai))
    from src.anomaly_detection.data import load_hourly,hourly_frame
    from src.anomaly_detection.features import build_features
    from src.anomaly_detection.frozen import FrozenDetector
    raw=ai/'data/raw/BTCUSDT_1h_raw.csv'; det=ai/'anomaly_ops/detector'; meta=json.loads((det/'detector.json').read_text())
    if digest(raw)!=DATA_HASH or digest(det/'iforest.pkl')!=MODEL_HASH or meta['iforest_sha256']!=MODEL_HASH: raise ValueError('Integrity check failed')
    if Path(args.run).name!=args.run or args.run in ('','.','..'): raise ValueError('Invalid run name')
    model=FrozenDetector.load(det); cutoff=pd.Timestamp(model.trained_through); hist=load_hourly(raw)
    if hist.index[-1]!=cutoff: raise ValueError('Cutoff mismatch')
    out=ai/'anomaly_detection_artifacts'/args.run; out.mkdir(parents=True,exist_ok=False)
    def save(name,obj): (out/name).write_text(json.dumps(obj,indent=2,allow_nan=False,default=lambda x:x.item() if isinstance(x,np.generic) else str(x)),encoding='utf-8')
    save('integrity_report.json',{'dataset_sha256':digest(raw),'model_sha256':digest(det/'iforest.pkl'),'metadata':meta})
    end=pd.Timestamp.now(tz='UTC').floor('h'); start=cutoff+pd.Timedelta(hours=1)
    new=download(int(start.timestamp()*1000),int(end.timestamp()*1000)); new.to_csv(out/'post_training.csv',index=False)
    post=hourly_frame(new).reindex(pd.date_range(start,end-pd.Timedelta(hours=1),freq='h')); save('data_quality.json',{'expected_hours':len(post),'downloaded_rows':len(new),'missing_or_invalid_hours':int(post.isna().any(axis=1).sum())})
    history_features=build_features(hist,model.cfg); ref=history_features.iloc[-model.cfg.iforest_train_hours:].dropna(); joined=pd.concat([hist.tail(1000),post]); features=build_features(joined,model.cfg); scored=model.score(features).loc[start:]; scored.to_csv(out/'frozen_replay.csv')
    periods={'all':features.loc[start:],'dec03_06':features.loc['2026-12-03':'2026-12-06']}; save('feature_drift.json',{k:{c:drift(ref[c],v[c]) for c in ref} for k,v in periods.items()})
    reference_scores=model.score(history_features.tail(9760)).loc[ref.index]; save('score_drift.json',{c:drift(reference_scores[c],scored[c]) for c in ['robust_score','iforest_score']}); save('alarm_rate_comparison.json',{'training_reference_in_sample':rates(reference_scores),'post_training':rates(scored),'dec03_06':rates(scored.loc['2026-12-03':'2026-12-06'])})
    with zipfile.ZipFile(args.reports) as z: reports=[json.loads(z.read(n)) for n in z.namelist() if n.endswith('.json')]
    seen=set(); comparisons=[]
    for r in sorted(reports,key=lambda r:r['timestamp']):
        ts=pd.Timestamp(r['timestamp']); row={'timestamp':str(ts)}
        if ts in seen: raise ValueError('Duplicate live timestamp')
        seen.add(ts)
        if ts not in scored.index: comparisons.append(dict(row,status='missing_replay')); continue
        # API limit includes the currently open candle, normally leaving 999 closed candles.
        window=joined.loc[:ts].tail(999); replay=model.score(build_features(window,model.cfg)).iloc[-1]
        for c in ['robust_score','iforest_score']:
            val=float(replay[c]); observed=r.get(c); row[c+'_difference']=val-float(observed) if np.isfinite(val) and observed is not None else None
            row[c+'_match']=bool(np.isfinite(val) and observed is not None and np.isclose(val,float(observed),rtol=1e-8,atol=1e-10))
        for c in ['severity','robust_severity','iforest_severity']: row[c+'_match']=bool(replay[c]==r[c])
        row['cutoff_match']=bool(pd.Timestamp(r['trained_through'])==cutoff); row['status']='compared'; comparisons.append(row)
    save('live_parity.json',{'window_assumption':999,'rtol':1e-8,'atol':1e-10,'reports':comparisons}); pd.DataFrame(comparisons).to_csv(out/'live_window_replay.csv',index=False)
    matched=sum(x.get('robust_score_match',False) and x.get('iforest_score_match',False) for x in comparisons)
    (out/'DIAGNOSTIC_REPORT.md').write_text(f'# Frozen diagnostic\n\nReports: {len(reports)}; both scores match: {matched}.\n\nSee JSON files for drift and alert rates. Reference scores are in-sample. Replay is retrospective; reconstructed candles and assumed 999-row windows are not exact runtime provenance. KS is descriptive because observations are dependent. No accuracy or production-readiness claim.\n',encoding='utf-8')
    print(out)
if __name__=='__main__': main()
