import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import precision_recall_fscore_support
from src.direction_prediction.models import candidate
from src.direction_prediction.baselines import predict_baselines
from src.direction_prediction.metrics import evaluate
from src.direction_prediction.data import hourly_frame
from src.direction_prediction.features import build_features
from src.direction_prediction.labels import build_labels
from src.direction_prediction.splits import folds
CLASSES=np.array([-1,0,1]); END=pd.Timestamp('2025-07-01',tz='UTC')
ALPHAS=(.25,.5,.75,1.); THRESHOLDS=(.2,.25,.3,.35,.4,.45,.5)
FAMILIES=('D0','D1','D2','D3','D4','D5')
def configs(f):
    for a in ALPHAS if f in ('D2','D3','D4','D5') else (0.,):
        for b in THRESHOLDS if f in ('D1','D3','D5') else (None,):
            for u in THRESHOLDS if b is not None else (None,): yield (a,b,u)
def weights(y,a):
    if set(y)!=set(CLASSES): raise ValueError('Missing class')
    return {int(c):float((len(y)/(3*(y==c).sum()))**a) for c in CLASSES}
def decide(q,b,u):
    if not np.isfinite(q).all() or (q<0).any() or not np.allclose(q.sum(1),1): raise ValueError('Invalid probabilities')
    if b is None: return CLASSES[q.argmax(1)]
    x=q[:,0]/b; z=q[:,2]/u
    return np.where(np.maximum(x,z)<1,0,np.where(x>=z,-1,1))
def prepare(raw):
    raw=raw[pd.to_datetime(raw.open_time,unit='ms',utc=True)<END]
    x=hourly_frame(raw); f=build_features(x); y=build_labels(x)
    ok=f.notna().all(axis=1)&y.target.notna(); return f.loc[ok],y.loc[ok]
def masks(idx,a,b): return idx+pd.Timedelta(hours=28)<a,(idx>=a)&(idx+pd.Timedelta(hours=4)<b)
def inner_bounds(a):
    d=pd.date_range(end=a,periods=4,freq='6MS'); return list(zip(d[:-1],d[1:]))
def fit(f,a,x,y,z):
    w=weights(y,a)
    sw=np.array([w[int(c)] for c in y],dtype=float)
    if f in ('D4','D5'):
        m=make_pipeline(StandardScaler(),LogisticRegression(max_iter=2000,random_state=42))
        m.fit(x,y,logisticregression__sample_weight=sw)
    else:
        m=candidate()
        if a: m.fit(x,y,sample_weight=sw)
        else: m.fit(x,y)
    if not np.array_equal(m.classes_,CLASSES): raise ValueError('Unexpected class order')
    q=m.predict_proba(z)
    if q.shape!=(len(z),3): raise ValueError('Unexpected probability shape')
    decide(q,None,None)
    return q

def stats(y,p,q=None):
    m=evaluate(y,p,q); pr,re,f1,s=precision_recall_fscore_support(y,p,labels=CLASSES,zero_division=0)
    return m,pr,re,f1,s
def checks(s,ref,base):
    m,pr,re,*_=s
    return {k:bool(v) for k,v in dict(mcc_gain=m['mcc']-ref['mcc']>=.02,macro_f1_gain=m['macro_f1']-ref['macro_f1']>=.03,bearish_recall=re[0]>=.2,neutral_recall=re[1]>=.65,bullish_recall=re[2]>=.2,bearish_precision=pr[0]>=.35,bullish_precision=pr[2]>=.35,**{f'mcc_vs_{k}':m['mcc']>base[k]['mcc'] for k in ('B0','B1','B2','B3')}).items()}
def predict_split(x,y,tr,te,requests):
    a=x.loc[tr]; z=x.loc[te]; t=y.target.loc[tr].astype(int); truth=y.target.loc[te].astype(int)
    if set(t)!=set(CLASSES) or set(truth)!=set(CLASSES): raise ValueError('Missing class in split')
    base=predict_baselines(a,t,z,y.threshold.loc[te]); cache={}; out=dict(base)
    for f,c in requests:
        alpha,b,u=c; key=('LR' if f in ('D4','D5') else 'HGB',alpha)
        if key not in cache: cache[key]=fit(f,alpha,a,t,z)
        q=cache[key]; out[(f,c)]=(decide(q,b,u),q)
    return truth,out
