import numpy as np
import pandas as pd

def hourly_frame(raw):
    t = pd.DatetimeIndex(pd.to_datetime(raw['open_time'], unit='ms', utc=True))
    if not len(t) or t.hasnans or t.has_duplicates or not t.is_monotonic_increasing or not (t == t.floor('h')).all():
        raise ValueError('Invalid hourly timestamps')
    cols = ['open','high','low','close','volume']
    x = raw[cols].apply(pd.to_numeric, errors='raise').set_axis(t)
    x.index.name = 'timestamp'
    valid = np.isfinite(x).all(axis=1) & (x[['open','high','low','close']] > 0).all(axis=1) & (x.volume > 0) & (x.high >= x[['open','close','low']].max(axis=1)) & (x.low <= x[['open','close','high']].min(axis=1))
    x.loc[~valid] = np.nan
    return x.asfreq('h')
