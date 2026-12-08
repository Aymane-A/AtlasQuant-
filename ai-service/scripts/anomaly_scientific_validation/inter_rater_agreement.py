import pandas as pd
import numpy as np

def read_labels(path):
    d=pd.read_csv(path); d['timestamp']=pd.to_datetime(d.timestamp,utc=True)
    if d.timestamp.duplicated().any() or not d.label.isin([-1,0,1]).all(): raise ValueError('Invalid labels')
    return d.set_index('timestamp').label

def kappa(a,b):
    a,b=np.asarray(a),np.asarray(b)
    if len(a)!=len(b) or not len(a): return None
    p=(a==b).mean(); e=sum((a==v).mean()*(b==v).mean() for v in [-1,0,1]); return float((p-e)/(1-e)) if e<1 else None
if __name__=='__main__':
    import sys
    a,b=map(read_labels,sys.argv[1:]); d=pd.concat([a,b],axis=1).dropna(); print({'paired':len(d),'kappa':kappa(d.iloc[:,0],d.iloc[:,1]),'unpaired':len(a.index.union(b.index))-len(d)})
