import numpy as np
import pandas as pd


def hourly_frame(frame):
    d = frame.copy()
    if 'open_time' in d:
        d['timestamp'] = pd.to_datetime(d['open_time'], unit='ms', utc=True)
    else:
        d['timestamp'] = pd.to_datetime(d['timestamp'], utc=True, errors='raise')
    cols = ['open', 'high', 'low', 'close', 'volume']
    d[cols] = d[cols].apply(pd.to_numeric, errors='raise')
    if d.empty or d.timestamp.isna().any() or d.timestamp.duplicated().any():
        raise ValueError('Empty data, invalid or duplicate timestamp')
    if not d.timestamp.is_monotonic_increasing:
        raise ValueError('Data must be chronological')
    if (d.timestamp != d.timestamp.dt.floor('h')).any():
        raise ValueError('Hourly timestamps must be aligned')
    values = d[cols].to_numpy()
    if np.isinf(values).any():
        raise ValueError('Infinite OHLCV')
    complete = d[cols].notna().all(axis=1)
    invalid = ((d[['open', 'high', 'low', 'close']] <= 0).any(axis=1)
               | (d.volume < 0) | (d.high < d[['open', 'close', 'low']].max(axis=1))
               | (d.low > d[['open', 'close', 'high']].min(axis=1)))
    if (complete & invalid).any():
        raise ValueError('Invalid OHLCV geometry or value')
    d.loc[~complete | (d.volume == 0), cols] = np.nan
    return d.set_index('timestamp')[cols].asfreq('h')


def daily_bars(frame, now=None):
    d = hourly_frame(frame)
    if now is not None:
        now = pd.Timestamp(now)
        if now.tzinfo is None:
            raise ValueError('now must be timezone-aware')
        d = d[d.index + pd.Timedelta(hours=1) <= now]
    bars = d.resample('D').agg({'open':'first', 'high':'max', 'low':'min', 'close':'last', 'volume':'sum'})
    complete = d.notna().all(axis=1).resample('D').sum() == 24
    bars.loc[~complete, :] = np.nan
    # Index is availability time, not candle-open time.
    bars.index += pd.Timedelta(days=1)
    bars.index.name = 'as_of'
    return bars


def load(path):
    return daily_bars(pd.read_csv(path))
