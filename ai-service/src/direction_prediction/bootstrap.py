import numpy as np
from sklearn.metrics import matthews_corrcoef

def paired(frame, baseline, repetitions=2000):
    # Nonoverlapping calendar-week blocks, resampled within each fold.
    rng=np.random.default_rng(42)
    # Use global row positions instead of fold-local positions.
    groups=[]
    for _,f in frame.groupby('fold'):
        weeks=f.index.as_unit('ns').asi8//(168*3600*10**9)
        groups.append([frame.index.get_indexer(g.index) for _,g in f.groupby(weeks)])
    y=frame.target.to_numpy(); c=frame.C1.to_numpy(); b=frame[baseline].to_numpy()
    vals=[]
    for _ in range(repetitions):
        ix=np.concatenate([g[j] for g in groups for j in rng.integers(len(g),size=len(g))])
        vals.append(matthews_corrcoef(y[ix],c[ix])-matthews_corrcoef(y[ix],b[ix]))
    return np.quantile(vals,[.025,.975]).tolist()
