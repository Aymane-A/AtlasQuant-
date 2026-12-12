"""M5 baseline development only; no freeze, ML fitting or deployment."""
import argparse, hashlib, json, math
from pathlib import Path
from datetime import datetime, timezone
import numpy as np
import pandas as pd
from scipy.special import log_ndtr, ndtri
P=.05
WINDOWS=(250,500,750)
LAMBDAS=(.94,.97,.99)

def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def empirical(x):
    x=np.sort(np.asarray(x,float)); n=len(x); k=P*n
    if not n or not np.isfinite(x).all(): raise ValueError('invalid sample')
    m=int(math.floor(k+1e-12)); frac=max(0.,k-m)
    q=x[max(0,math.ceil((1-P)*n-1e-12)-1)]
    e=(x[n-m:].sum()+(frac*x[n-m-1] if frac>1e-12 else 0))/k
    return float(q),float(max(q,e))
def gaussian(mu,s):
    if not np.isfinite([mu,s]).all() or s<=0: return (np.nan,np.nan)
    z=ndtri(P)
    return -np.expm1(mu+s*z),-np.expm1(mu+s*s/2+log_ndtr(z-s)-math.log(P))
def predict(loss):
    n=len(loss); r=np.full(n,np.nan); valid=np.isfinite(loss)&(loss<1); r[valid]=np.log1p(-loss[valid])
    ids=[f'{b}_{w}' for b in ('B0','B1') for w in WINDOWS]+[f'B2_{l}' for l in LAMBDAS]+[f'B4_{l}_{w}' for l in LAMBDAS for w in WINDOWS]
    out={k:np.full((n,2),np.nan) for k in ids}
    states={l:dict(v=None,gap=0,init=[],res=np.full(n,np.nan)) for l in LAMBDAS}
    for i in range(n):
        for w in WINDOWS:
            if i>=w:
                x=loss[i-w:i]; x=x[np.isfinite(x)]
                if len(x)>=math.ceil(.95*w):
                    out[f'B0_{w}'][i]=empirical(x)
                    rr=r[i-w:i]; rr=rr[np.isfinite(rr)]
                    if len(rr)>=math.ceil(.95*w): out[f'B1_{w}'][i]=gaussian(rr.mean(),rr.std(ddof=1))
        for l,st in states.items():
            if i:
                j=i-1; a=r[j]
                if not np.isfinite(a):
                    st['gap']+=1; st['init']=[]
                    if st['gap']>3: st['v']=None; st['res'][:]=np.nan
                else:
                    st['gap']=0
                    if st['v'] is None:
                        st['init'].append(a); st['init']=st['init'][-60:]
                        if len(st['init'])==60 and not np.all(np.asarray(st['init'])==st['init'][0]):
                            v=np.var(st['init'],ddof=1)
                            if v>0 and np.isfinite(v): st['v']=v
                    else:
                        st['res'][j]=a/math.sqrt(st['v']); st['v']=l*st['v']+(1-l)*a*a
            if st['v'] is not None and st['v']>0:
                s=math.sqrt(st['v']); out[f'B2_{l}'][i]=gaussian(0,s)
                for w in WINDOWS:
                    if i>=w:
                        x=st['res'][i-w:i]; x=x[np.isfinite(x)]
                        if len(x)>=math.ceil(.95*w): out[f'B4_{l}_{w}'][i]=empirical(-np.expm1(s*x))
    return out

def scores(y,a):
    q,e=a.T; h=np.hypot(.05,e); A=q+np.maximum(y-q,0)/P
    weight=np.where(e>=0,(.05/h)**2/(1+e/h),1-e/h)
    return np.maximum(.95*(y-q),-.05*(y-q)),weight*A-.05**2/h

def tests():
    assert np.allclose(empirical(np.arange(1,101)),(95,98))
    assert np.allclose(empirical(np.arange(1,26)),(24,24.8))
    q,e=gaussian(0,.03); assert q<e<1
    rng=np.random.default_rng(42); x=-np.expm1(rng.normal(0,.03,1000)); a=predict(x); b=predict(x[:800]); assert len(a)==18
    for k in a: assert np.allclose(a[k][:800],b[k],equal_nan=True)
    x[800:804]=np.nan; c=predict(x); assert np.isnan(c['B2_0.94'][804:863]).all(); assert np.isfinite(c['B2_0.94'][864]).all(); assert np.isnan(c['B4_0.94_250'][864]).all()
    return ['empirical_integer','empirical_fractional','gaussian_coherence','18_configs','prefix_invariance','gap_reset','warmup','residual_clear']

def main():
    p=argparse.ArgumentParser(); p.add_argument('--source',type=Path); p.add_argument('--self-test',action='store_true'); args=p.parse_args()
    checks=tests(); print('Synthetic checks:',checks,flush=True)
    if args.self_test:return
    root=Path('risk_management_artifacts/protocol'); src=args.source or sorted(root.glob('phase1_review_*'))[-1]
    manifest=json.loads((src/'SHA256_MANIFEST.json').read_text()); assert set(manifest)=={'CLAUSE_RESOLUTION_REVIEW.json','DEVELOPMENT_DAILY.csv','FOLDS.json','PHASE1_REPORT.json','TESTS.json'}
    assert all(sha(src/k)==v for k,v in manifest.items()); assert manifest['DEVELOPMENT_DAILY.csv']=='11b14bdddcd2e114bca4d67be42fa6ae322d8457955fc04e7554166420b50891'
    d=pd.read_csv(src/'DEVELOPMENT_DAILY.csv'); t=pd.to_datetime(d.decision_time,utc=True); m=pd.to_datetime(d.maturity_time,utc=True); anchor=pd.to_datetime(d.anchor_open_utc,utc=True)
    assert len(d)==2008 and anchor.is_monotonic_increasing and (anchor.diff().dropna()==pd.Timedelta(days=1)).all() and (m-t==pd.Timedelta(days=1)).all() and (anchor<pd.Timestamp('2025-07-01',tz='UTC')).all()
    y=d.loss_24h.to_numpy(dtype=float, copy=True); y[~d.target_valid.to_numpy(bool)]=np.nan; assert np.all(y[np.isfinite(y)]<1)
    # At daily decision i, preceding daily return has just matured. No later loss is used.
    a=predict(y); rows=[]; selection=[]; metrics=[]
    for fold in range(1,6):
        start=pd.Timestamp('2023-01-01',tz='UTC')+pd.DateOffset(months=6*(fold-1)); end=start+pd.DateOffset(months=6)
        blocks=[]
        for j in range(3):
            lo=start-pd.Timedelta(days=180-60*j); hi=lo+pd.Timedelta(days=60); sched=(anchor>=lo)&(anchor<hi); ev=sched&(m<hi)&np.isfinite(y); blocks.append((sched.to_numpy(),ev.to_numpy()))
        eligible=[]; diagnostics={}
        for k,v in a.items():
            ok=np.isfinite(v).all(axis=1)&(v[:,0]<=v[:,1])&(v[:,1]<=1); rates=[float(ok[s].mean()) for s,e in blocks]; counts=[int((ok&e).sum()) for s,e in blocks]; diagnostics[k]={'availability':rates,'pairs':counts}
            if min(rates)>=.98 and min(counts)>=50: eligible.append(k)
        common=np.logical_or.reduce([e for s,e in blocks]);
        for k in eligible: common &= np.isfinite(a[k]).all(axis=1)&(a[k][:,0]<=a[k][:,1])&(a[k][:,1]<=1)
        ranking=[]
        if eligible and all((common&e).sum()>=50 for s,e in blocks):
            for k in eligible:
                pin,joint=scores(y[common],a[k][common]); ranking.append((float(pin.mean()),float(joint.mean()),k))
        ranking.sort(); chosen=ranking[0][2] if ranking else None
        selection.append(dict(fold=fold,selected=chosen,ranking=ranking,diagnostics=diagnostics,common_pairs=int(common.sum()) if eligible else 0))
        sched=((anchor>=start)&(anchor<end)).to_numpy(); ev=sched&(m<end).to_numpy()&np.isfinite(y)
        for k,v in a.items():
            ok=np.isfinite(v).all(axis=1)&(v[:,0]<=v[:,1])&(v[:,1]<=1); pair=ev&ok
            pin,joint=scores(y[pair],v[pair]); q,e=v[pair].T; A=q+np.maximum(y[pair]-q,0)/P
            metrics.append(dict(fold=fold,config=k,selected=k==chosen,scheduled=int(sched.sum()),available=int((sched&ok).sum()),pairs=int(pair.sum()),pinball=float(pin.mean()) if len(pin) else None,joint=float(joint.mean()) if len(pin) else None,exceedance=float((y[pair]>q).mean()) if len(pin) else None,es_residual=float((e-A).mean()) if len(pin) else None))
            for i in np.flatnonzero(sched): rows.append(dict(fold=fold,anchor=str(anchor[i]),config=k,var=v[i,0],es=v[i,1],available=bool(ok[i]),evaluation_pair=bool(pair[i]),selected=k==chosen))
        print('Fold',fold,'benchmark',chosen,flush=True)
    assert all(sha(src/k)==v for k,v in manifest.items())
    out=root/('phase2_review_'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')); out.mkdir(parents=True,exist_ok=False)
    pd.DataFrame(rows).to_csv(out/'BASELINE_PREDICTIONS.csv',index=False)
    for name,obj in [('SELECTION.json',selection),('METRICS.json',metrics),('TESTS.json',checks),('PHASE2_REPORT.json',dict(status='PENDING_REVIEW',source=str(src),source_manifest=manifest,configurations=18,training_authorized=False,freeze_authorized=False,production_authorized=False,limitations=['daily decision uses just matured prior return; actual issuance not simulated','operational availability distinct from evaluation pairs','descriptive only; no confirmatory inference','baseline availability does not require ML features','no outer benchmark retuning']))]:
        (out/name).write_text(json.dumps(obj,indent=2,allow_nan=False),encoding='utf-8')
    (out/'SHA256_MANIFEST.json').write_text(json.dumps({p.name:sha(p) for p in out.iterdir()},indent=2),encoding='utf-8'); print(out)
if __name__=='__main__':main()
