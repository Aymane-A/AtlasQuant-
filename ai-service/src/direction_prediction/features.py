import numpy as np
import pandas as pd
from .config import VOL_WINDOW

def build_features(x):
    p = np.log(x.close)
    r = p.diff()
    f = pd.DataFrame(index=x.index)
    for h in (1,4,12,24):
        f[f'ret_{h}'] = p.diff(h).where(x.close.rolling(h+1).count() == h+1)
    for h in (24,72,VOL_WINDOW):
        f[f'rv_{h}'] = r.rolling(h).std()
    f['range'] = np.log(x.high/x.low)
    f['body'] = np.log(x.close/x.open)
    f['volume_ratio'] = np.log(x.volume/x.volume.shift(1).rolling(168).median())
    for h in (24,72,168):
        f[f'trend_{h}'] = p-p.rolling(h).mean()
    f['hour_sin'] = np.sin(2*np.pi*x.index.hour/24)
    f['hour_cos'] = np.cos(2*np.pi*x.index.hour/24)
    return f.replace([np.inf,-np.inf],np.nan)
