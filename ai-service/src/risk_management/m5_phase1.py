"""M5 phase 1 development dataset review. No fitting, freeze or Git writes."""
import hashlib, json, subprocess
from pathlib import Path
from datetime import datetime, timezone
import numpy as np
import pandas as pd
ROOT=Path(__file__).resolve().parents[2]
P=ROOT/'risk_management_artifacts/protocol'
RAW=ROOT/'data/raw/BTCUSDT_1h_raw.csv'
EXPECTED='97a5632c4c436077ab4d5e41f898fc55447bb6a832d680b51443953aa0e70991'
ORDER='ret_1h ret_6h ret_24h ret_72h rv_24h dsv_24h neg_freq_24h drawdown_24h range_mean_24h rv_72h dsv_72h neg_freq_72h drawdown_72h range_mean_72h range_1h rel_volume_24h volume_change_24h'.split()
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def require(ok,msg):
    if not ok: raise RuntimeError(msg)
def dump(p,obj):
    with p.open('x',encoding='utf-8') as f: json.dump(obj,f,indent=2,allow_nan=False)
def features(f):
    c,h,l,v=(f[k].where(f.eligible).astype(float) for k in ['close','high','low','volume'])
    lc=np.log(c); r=lc.diff(); rg=np.log(h)-np.log(l); x=pd.DataFrame(index=f.index)
    for n in (1,6,24,72): x[f'ret_{n}h']=(lc-lc.shift(n)).where(c.rolling(n+1).count()==n+1)
    for n in (24,72):
        x[f'rv_{n}h']=r.rolling(n).std(ddof=1)
        x[f'dsv_{n}h']=r.clip(upper=0).pow(2).rolling(n).mean()
        x[f'neg_freq_{n}h']=r.lt(0).where(r.notna()).astype(float).rolling(n).mean()
        x[f'drawdown_{n}h']=1-c/c.rolling(n).max()
        x[f'range_mean_{n}h']=rg.rolling(n).mean()
    x['range_1h']=rg; x['rel_volume_24h']=v/v.shift(1).rolling(24).mean()
    total=v.rolling(24).sum(); x['volume_change_24h']=np.log(total)-np.log(total.shift(24))
    return x[ORDER].replace([np.inf,-np.inf],np.nan)
def target(f):
    c=f.close.where(f.eligible); ok=f.eligible.astype(int).rolling(25).sum().shift(-24).eq(25)
    return (1-c.shift(-24)/c).where(ok).replace([np.inf,-np.inf],np.nan)
def tests():
    idx=pd.date_range('2020-01-01',periods=240,freq='h',tz='UTC'); c=np.exp(np.arange(240)*.001)
    f=pd.DataFrame(dict(close=c,high=c*1.01,low=c*.99,volume=2.,eligible=True),index=idx)
    x=features(f); y=target(f); g=f.copy(); g.loc[idx[140]:,'close']*=2
    gap=f.copy(); gap.loc[idx[100],'eligible']=False; z=features(gap)
    checks=dict(order=list(x)==ORDER,warmup=not x.iloc[:72].notna().all(axis=1).any(),ready=x.iloc[72].notna().all(),prefix=np.allclose(x.iloc[:140],features(f.iloc[:140]),equal_nan=True),future=np.allclose(x.iloc[:140],features(g).iloc[:140],equal_nan=True),gap=z.ret_72h.iloc[100:173].isna().all(),recovery=z.iloc[173].notna().all(),target_gap=target(gap).iloc[76:101].isna().all(),target_tail=y.iloc[-24:].isna().all(),target_exact=np.isclose(y.iloc[80],1-np.exp(.024)),return_exact=np.isclose(x.ret_72h.iloc[80],.072),volume=np.isclose(x.rel_volume_24h.iloc[80],1),downside=x.dsv_72h.iloc[80]==0,negative_frequency=x.neg_freq_72h.iloc[80]==0,range_exact=np.isclose(x.range_1h.iloc[80],np.log(1.01/.99)),drawdown=x.drawdown_72h.iloc[80]==0)
    return {k:bool(v) for k,v in checks.items()}
def main():
    from .data_eligibility import build_eligibility
    folders=sorted(P.glob('exploratory_freeze_review_*'))
    require(bool(folders),'Missing freeze review'); src=folders[-1]
    manifest=json.loads((src/'SHA256_MANIFEST.json').read_text(encoding='utf-8-sig'))
    require(len(manifest)==11 and all(Path(n).name==n and sha(src/n)==h for n,h in manifest.items()),'Invalid source manifest')
    design=json.loads((src/'ML_DESIGN_FINAL.json').read_text(encoding='utf-8-sig')); require(design['features']==ORDER and design['stage_counts']=={'C1':8,'C2':54},'Design mismatch')
    require(sha(RAW)==EXPECTED,'Raw hash mismatch')
    checks=tests(); require(all(checks.values()),str(checks))
    # Full source is read only for integrity/eligibility; no holdout feature or loss computation.
    frame=build_eligibility(pd.read_csv(RAW,float_precision='round_trip'))
    require(len(frame)==59160 and int(frame.eligible.sum())==59120,'Eligibility mismatch')
    end=pd.Timestamp('2025-07-01',tz='UTC'); frame=frame.loc[frame.index<end].copy()
    x=features(frame); y=target(frame); d=x.copy(); d['loss_24h']=y
    d['decision_time']=d.index+pd.Timedelta(hours=1); d['maturity_time']=d.decision_time+pd.Timedelta(days=1)
    d['feature_valid']=x.notna().all(axis=1); d['target_valid']=y.notna(); d['eligible_anchor']=frame.eligible
    d=d.loc[d.index.hour==0].copy(); d.loc[d.maturity_time>=end,'loss_24h']=np.nan; d['target_valid']=d.loss_24h.notna()
    bounds=pd.date_range('2023-01-01', '2025-07-01',freq='6MS',tz='UTC'); folds=[]
    d['period']='INITIAL'; d['evaluation_pair']=False
    for i,(a,b) in enumerate(zip(bounds[:-1],bounds[1:]),1):
        m=(d.decision_time>=a)&(d.decision_time<b); valid=m&d.feature_valid&d.target_valid&(d.maturity_time<b)
        d.loc[m,'period']=f'F{i}'; d.loc[m,'evaluation_pair']=valid[m]
        folds.append(dict(fold=i,start=str(a),end=str(b),scheduled=int(m.sum()),pairs=int(valid.sum()),availability=float(valid.sum()/m.sum()),training_pairs=int((d.feature_valid&d.target_valid&(d.maturity_time<a)).sum())))
    require(len(folds)==5 and all(f['pairs']>=100 for f in folds),'Fold feasibility failure')
    # Real prefix test on development data only.
    cut=len(frame)//2; checks['real_prefix']=bool(np.allclose(x.iloc[:cut],features(frame.iloc[:cut]),equal_nan=True,rtol=1e-9,atol=1e-12)); require(checks['real_prefix'],'Prefix failure')
    require(sha(RAW)==EXPECTED and all(sha(src/n)==h for n,h in manifest.items()),'Source changed')
    out=P/('phase1_review_'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')); out.mkdir()
    d.to_csv(out/'DEVELOPMENT_DAILY.csv',index_label='anchor_open_utc',float_format='%.17g')
    clauses={'status':'REVIEW_ONLY','alpha':.95,'deferred':['B3','C3','alpha_99'],'outer_tuning':'Once at fold start; monthly refits with fixed outer hyperparameters. Historical OOF q tuning remains prefix-specific.','inner_blocks':'Three consecutive 60 calendar day blocks ending at cutoff UTC midnight; labels strictly mature before each fit and validation end; minimum 180 fit and 50 validation rows.','ewma':'Nonoverlapping daily 24h log returns matured by decision, prior variance residual, reset on fourth missing day and clear residuals.','projection':'Reject nonfinite; q=min(q_raw,1), e=min(1,max(q,e_raw)).','benchmark':'Training-only inner pinball then joint then ID; >=98% availability each inner block and pooled, 100% coherence; common paired timestamps; no fallback.','feature_order':ORDER,'boundary_note':'Evaluation maturity strictly before fold end; training maturity strictly before cutoff. Boundary rows remain in dataset for later eligible training, not earlier evaluation.','unresolved':'Exhaustive original clause reconciliation and real nested OOF estimator feasibility still required; no freeze or training authorization.'}
    dump(out/'CLAUSE_RESOLUTION_REVIEW.json',clauses); dump(out/'TESTS.json',checks); dump(out/'FOLDS.json',folds)
    dump(out/'PHASE1_REPORT.json',dict(verdict='DEVELOPMENT_DATASET_PENDING_REVIEW',rows=len(d),tests_passed=sum(checks.values()),raw_sha256=EXPECTED,source_manifest=manifest,script_sha256=sha(Path(__file__)),training_authorized=False,freeze_authorized=False,production_authorized=False,holdout_features_or_targets_computed=False,limitations=['Full raw read for eligibility only; no validation or holdout outcomes computed.','No actual nested OOF fitting or baseline computation.','No full Git snapshot; raw and freeze inputs verified unchanged.','Synthetic tests not exhaustive.']))
    dump(out/'SHA256_MANIFEST.json',{p.name:sha(p) for p in sorted(out.iterdir()) if p.is_file()})
    print(out); print(json.dumps(folds,indent=2)); print('DEVELOPMENT_DATASET_PENDING_REVIEW')
if __name__=='__main__': main()
