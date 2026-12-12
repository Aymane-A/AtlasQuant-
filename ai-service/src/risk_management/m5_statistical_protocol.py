"""Proposal only: audit development baselines and freeze a candidate policy. No holdout access."""
import argparse, hashlib, json, datetime, math
from pathlib import Path
import numpy as np
import pandas as pd
try:
    from . import m5_phase2 as b
except ImportError:
    import m5_phase2 as b

def need(x,msg):
    if not x: raise RuntimeError(msg)
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p): return json.loads(p.read_text(encoding='utf-8'))
def write(p,x): p.write_text(json.dumps(x,indent=2,allow_nan=False),encoding='utf-8')
def verify(p):
    m=read(p/'SHA256_MANIFEST.json'); need(bool(m),'empty manifest')
    for k,v in m.items(): need(Path(k).name==k and sha(p/k)==v,'hash mismatch '+k)
    return m

def select(a,y,anchor,maturity,start):
    blocks=[]
    for j in range(3):
        lo=start-pd.Timedelta(days=180-60*j); hi=lo+pd.Timedelta(days=60)
        s=(anchor>=lo)&(anchor<hi); e=s&(maturity<hi)&np.isfinite(y); blocks.append((s,e))
    ok={k:np.isfinite(v).all(axis=1)&(v[:,0]<=v[:,1])&(v[:,1]<=1) for k,v in a.items()}
    eligible=[k for k in a if all(s.sum()==60 and ok[k][s].mean()>=.98 and (ok[k]&e).sum()>=50 for s,e in blocks)]
    common=np.logical_or.reduce([e for s,e in blocks])
    for k in eligible: common &= ok[k]
    ranking=[]
    if eligible and all((common&e).sum()>=50 for s,e in blocks):
        for k in eligible:
            pin,joint=b.scores(y[common],a[k][common]); ranking.append((float(pin.mean()),float(joint.mean()),k))
    ranking.sort(); return ranking, int(common.sum())

def run(root):
    final=sorted(root.glob('final_evaluation_*'))[-1]; fm=verify(final); report=read(final/'FINAL_REPORT.json'); need(report['verdict']=='NO_WINNER','unexpected closure')
    sources=read(final/'SOURCE_MANIFESTS.json'); dirs={}
    for prefix in ('phase1_review','phase2_review'):
        p=next((p for p in sorted(root.glob(prefix+'_*'),reverse=True) if read(p/'SHA256_MANIFEST.json')==sources[prefix]),None); need(p is not None,'source missing '+prefix); verify(p); dirs[prefix]=p
    d=pd.read_csv(dirs['phase1_review']/'DEVELOPMENT_DAILY.csv'); anchor=pd.DatetimeIndex(pd.to_datetime(d.anchor_open_utc,utc=True)); maturity=pd.DatetimeIndex(pd.to_datetime(d.maturity_time,utc=True)); decision=pd.DatetimeIndex(pd.to_datetime(d.decision_time,utc=True))
    need(anchor.equals(pd.date_range('2020-01-01','2025-06-30',tz='UTC')),'development calendar'); need((decision-anchor==pd.Timedelta(hours=1)).all() and (maturity-decision==pd.Timedelta(days=1)).all(),'timing')
    y=d.loss_24h.to_numpy(float,copy=True); y[~d.target_valid.to_numpy(bool)]=np.nan; need(np.all(y[np.isfinite(y)]<1),'loss support')
    a=b.predict(y); need(len(a)==18,'grid'); old=read(dirs['phase2_review']/'SELECTION.json'); replay=[]
    for i in range(5):
        start=pd.Timestamp('2023-01-01',tz='UTC')+pd.DateOffset(months=6*i); ranking,n=select(a,y,anchor,maturity,start); need(bool(ranking),'no eligible benchmark'); need(ranking[0][2]==old[i]['selected'] and n==old[i]['common_pairs'],'selection mismatch'); need([r[2] for r in ranking]==[r[2] for r in old[i]['ranking']] and np.allclose([r[:2] for r in ranking],[r[:2] for r in old[i]['ranking']],rtol=1e-10,atol=1e-12),'ranking mismatch'); replay.append(dict(fold=i+1,selected=ranking[0][2],pairs=n,ranking=ranking))
    csv=pd.read_csv(dirs['phase2_review']/'BASELINE_PREDICTIONS.csv'); need(len(csv)==912*18 and not csv.duplicated(['anchor','config']).any(),'prediction grid'); ix=anchor.get_indexer(pd.to_datetime(csv.anchor,utc=True)); need((ix>=0).all(),'dates');
    for k,v in a.items():
        mask=csv.config==k; need(mask.sum()==912,'configuration coverage'); need(np.allclose(v[ix[mask]],csv.loc[mask,['var','es']].to_numpy(),rtol=1e-10,atol=1e-12,equal_nan=True),'prediction mismatch '+k)
    policy=dict(status='PROPOSED_NOT_APPROVED',asset='BTCUSDT Binance spot',alpha=.95,horizon_hours=24,loss='1-C(t+24)/C(t)',decision='daily 01:00 UTC',selection='Jan 1 and Jul 1 at 01:00 UTC; fixed until next selection',grid=list(a),windows_calendar_days=[250,500,750],ewma_lambdas=[.94,.97,.99],warmup=60,gap_hold=3,reset='gap > 3; clear residuals',window_valid_fraction=.95,inner='three preceding 60-calendar-day blocks ending at selection date 00:00 UTC; labels mature strictly before each block end',eligibility='98% forecast availability and 50 evaluable pairs per block; intersection of eligible configs must have 50 pairs per block',ranking='ascending mean pinball, then mean joint score scale .05, then config ID',fallback='none; unavailable if selection or selected forecast fails',state='daily update with prior loss matured by nominal decision; no future labels; historical availability assumed',issuance='actual timestamp within 60 minutes of nominal and strictly before maturity; no backfill as live',provenance='record input hashes, code hash, selected configuration, selection cutoff, decision, issuance, forecast, missing reason; append-only unique decision key',historical_validation='proposed July 2025 through June 2026, already historical and not globally unseen; exact data access and boundary plan require separate approval',prospective='proposed 60 consecutive days operational assessment; 180/365 descriptive calibration; no equivalence or superiority claim',operational_gate='98% availability, 100% finite coherent issued forecasts, zero duplicates, late issuance or provenance violations',holdout_authorized=False,prospective_authorized=False,production_authorized=False,limitations=['Policy chosen after development results; replay is not independent validation','Historical arrival times not observed','No valid confirmatory inference method established','Runtime issuance and append-only logging not implemented here'])
    policy['code_sha256']={'baseline':sha(Path(b.__file__)),'protocol':sha(Path(__file__))}; policy['source_manifests']={'closure':fm,'phase1':sources['phase1_review'],'phase2':sources['phase2_review']}
    out=root/('statistical_protocol_review_'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')); out.mkdir(); write(out/'POLICY_CANDIDATE.json',policy); write(out/'BASELINE_REPLAY.json',replay); write(out/'REPORT.json',dict(status='PENDING_POLICY_APPROVAL',configurations=18,predictions_replayed=len(csv),folds_replayed=5,policy_sha256=sha(out/'POLICY_CANDIDATE.json'),holdout_authorized=False,production_authorized=False)); write(out/'SHA256_MANIFEST.json',{p.name:sha(p) for p in out.iterdir()}); print(out)
if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--root',type=Path,default=Path('risk_management_artifacts/protocol')); run(p.parse_args().root)
