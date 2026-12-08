import numpy as np

def paired_ci(y,a,b,metric,block=72,reps=2000,seed=42):
    n=len(y)
    if n<2*block: return None
    rng=np.random.default_rng(seed); values=[]
    for _ in range(reps):
        ix=(rng.integers(0,n-block+1,size=int(np.ceil(n/block)))[:,None]+np.arange(block)).ravel()[:n]
        ok=np.isin(y[ix],[0,1]) & np.isin(a[ix],[0,1]) & np.isin(b[ix],[0,1]); j=ix[ok]
        if len(j) and len(np.unique(y[j]))==2: values.append(metric(y[j],a[j])-metric(y[j],b[j]))
    return np.quantile(values,[.025,.975]).tolist() if len(values)>=.9*reps else None
