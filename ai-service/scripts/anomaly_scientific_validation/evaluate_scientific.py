import numpy as np
import pandas as pd
import argparse,json
from bootstrap_ci import paired_ci

def metrics(y,p):
    y,p=np.asarray(y),np.asarray(p); tp=int(((y==1)&(p==1)).sum()); fp=int(((y==0)&(p==1)).sum()); fn=int(((y==1)&(p==0)).sum()); tn=int(((y==0)&(p==0)).sum())
    def div(a,b): return a/b if b else None
    return dict(tp=tp,fp=fp,fn=fn,tn=tn,precision=div(tp,tp+fp),recall=div(tp,tp+fn),f1=div(2*tp,2*tp+fp+fn),fpr=div(fp,fp+tn))

def evaluate(d):
    d=d.copy(); d.timestamp=pd.to_datetime(d.timestamp,utc=True)
    if d.timestamp.duplicated().any() or (d.timestamp!=d.timestamp.dt.floor('h')).any(): raise ValueError('Invalid timestamps')
    d=d.set_index('timestamp').sort_index().asfreq('h'); cols=['combined','robust','iforest','classical']; y=d.label.to_numpy(); arrays={c:d[c].to_numpy() for c in cols}; ok=np.isin(y,[0,1]);
    for x in arrays.values(): ok &= np.isin(x,[0,1])
    arrays['always_normal']=np.zeros(len(y)); result={'status':'PILOT_ONLY','hours':len(y),'common_evaluable':int(ok.sum()),'excluded':int((~ok).sum()),'metrics':{c:metrics(y[ok],x[ok]) for c,x in arrays.items()},'paired_f1_difference_ci':{}}
    for c in cols[1:]:
        a=np.where(ok,arrays['combined'],np.nan); b=np.where(ok,arrays[c],np.nan)
        result['paired_f1_difference_ci'][c]={str(k):paired_ci(y,a,b,lambda yy,pp:metrics(yy,pp)['f1'],block=k) for k in [24,48,72]}
    return result
if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('input'); p.add_argument('output'); a=p.parse_args()
    with open(a.output,'x',encoding='utf8') as f: json.dump(evaluate(pd.read_csv(a.input)),f,indent=2,allow_nan=False)
