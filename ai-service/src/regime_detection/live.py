"""Independent closed daily Binance data and causal informational inference."""
import pandas as pd
import requests
from .data import hourly_frame
from .features import build
from .training import infer
from .config import LABELS


def fetch_daily(now):
    response = requests.get('https://data-api.binance.vision/api/v3/klines',
                            params={'symbol':'BTCUSDT','interval':'1d','limit':1000},timeout=30)
    response.raise_for_status()
    rows = response.json()
    if not isinstance(rows,list) or not rows:
        raise ValueError('No Binance daily data')
    # A daily bar is usable only after its full UTC day has closed.
    frame = pd.DataFrame([{'timestamp':pd.to_datetime(k[0],unit='ms',utc=True),
        'open':k[1],'high':k[2],'low':k[3],'close':k[4],'volume':k[5]}
        for k in rows if pd.to_datetime(k[0],unit='ms',utc=True)+pd.Timedelta(days=1)<=now])
    if frame.empty or (frame.timestamp != frame.timestamp.dt.floor('D')).any():
        raise ValueError('Missing or unaligned daily candles')
    validated = hourly_frame(frame).loc[frame.timestamp]
    validated = validated.asfreq('D')
    validated.index += pd.Timedelta(days=1)
    validated.index.name = 'as_of'
    return validated


def predict(artifact,bars,now):
    now = pd.Timestamp(now)
    if now.tzinfo is None:
        raise ValueError('Timezone-aware now required')
    if not bars.index.is_unique or not bars.index.is_monotonic_increasing:
        raise ValueError('Invalid daily order')
    bars = bars.loc[bars.index<=now]
    f = build(bars)
    if f.empty or f.index[-1] != now.floor('D'):
        raise ValueError('Latest closed daily features missing or stale')
    trained = pd.Timestamp(artifact['trained_through'])
    f = f.loc[f.index>trained]
    if f.empty or f.index[0] != trained+pd.Timedelta(days=1):
        raise ValueError('Full post-training replay unavailable; fetch more history, do not reset silently')
    labels,p,states,_ = infer(artifact,f,continuation=True)
    return {'as_of':str(f.index[-1]),'observed_at':str(now),'model_version':artifact['version'],
            'regime':str(labels[-1]),'probabilities':dict(zip(LABELS,p[-1].tolist())),
            'state_probabilities':states[-1].tolist(),'confidence':float(p[-1].max()),
            'daily_realized_volatility':float(f.volatility.iloc[-1]),'config':artifact['config'],
            'source':'Binance BTCUSDT closed UTC daily bars','inference':'causal filtered',
            'experimental':True}
