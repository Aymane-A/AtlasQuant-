import numpy as np
import pandas as pd
import requests
from ..data import hourly_frame, daily_bars
from .protocol import utc

ENDPOINT = 'https://data-api.binance.vision/api/v3/klines'


class DataIssue(ValueError):
    pass


def request(interval,now,start=None,end=None):
    params = {'symbol':'BTCUSDT','interval':interval,'limit':1000}
    if start is not None: params['startTime']=int(utc(start).timestamp()*1000)
    params['endTime']=int(utc(end if end is not None else now).timestamp()*1000)-1
    r = requests.get(ENDPOINT,params=params,timeout=(10,30))
    r.raise_for_status()
    payload = r.json()
    if not isinstance(payload,list) or not payload:
        raise DataIssue('Empty or malformed market response')
    return payload


def decode(rows,interval,now):
    delta = pd.Timedelta(days=1) if interval=='1d' else pd.Timedelta(hours=1)
    records = []
    for k in rows:
        t = pd.to_datetime(k[0],unit='ms',utc=True)
        if t>now or t != t.floor('D' if interval=='1d' else 'h'):
            raise DataIssue('Future or unaligned candle timestamp')
        if int(k[6])!=int((t+delta).timestamp()*1000)-1:
            raise DataIssue('Inconsistent candle close timestamp')
        if t+delta<=now:
            records.append(dict(zip(['timestamp','open','high','low','close','volume'],[t,*k[1:6]])))
    if not records: raise DataIssue('No closed candles')
    raw = pd.DataFrame(records)
    validated = hourly_frame(raw)
    if interval=='1d':
        validated = validated.loc[raw.timestamp].asfreq('D')
        validated.index += delta
        validated.index.name='as_of'
    return raw,validated


def compare(daily,hourly,tolerances):
    agg = daily_bars(hourly)
    common = daily.index.intersection(agg.index)
    fields = ['open','high','low','close','volume']
    rows=[]
    for t in common:
        d,h = daily.loc[t,fields],agg.loc[t,fields]
        valid = bool(d.notna().all() and h.notna().all())
        delta=(d-h).abs() if valid else None
        matched = valid and all(np.isclose(d[c],h[c],rtol=tolerances['relative_tolerance'],
            atol=tolerances['volume_absolute_tolerance'] if c=='volume' else tolerances['price_absolute_tolerance']) for c in fields)
        rows.append({'as_of':t.isoformat(),'complete':valid,'within_tolerance':bool(matched),
            'absolute_discrepancies':{c:float(delta[c]) for c in fields} if valid else None,
            'relative_discrepancies':{c:float(delta[c]/max(abs(d[c]),1e-12)) for c in fields} if valid else None})
    return {'overlap_days':len(common),'daily_only':[t.isoformat() for t in daily.index.difference(agg.index)],
            'hourly_only':[t.isoformat() for t in agg.index.difference(daily.index)],'days':rows,
            'all_overlapping_days_match':bool(rows) and all(r['within_tolerance'] for r in rows)}


def fetch(now,protocol):
    # Separate requests: hourly data never substitutes for the model's daily input.
    now=utc(now); asof=now.floor('D')
    daily_rows=request('1d',now)
    hourly_rows=request('1h',now,start=asof-pd.Timedelta(days=2),end=asof)
    _,daily=decode(daily_rows,'1d',now)
    hourly,_=decode(hourly_rows,'1h',now)
    quality=compare(daily.loc[asof-pd.Timedelta(days=1):asof],hourly,protocol['source_parity'])
    latest=[r for r in quality['days'] if r['as_of']==asof.isoformat()]
    quality['latest_source_compatible']=bool(latest and latest[0]['within_tolerance'])
    returns=np.log(hourly.set_index('timestamp').close.astype(float)).diff()
    day_returns=returns.loc[(returns.index>=asof-pd.Timedelta(days=1)) & (returns.index<asof)]
    quality['intraday_realized_volatility']=float(day_returns.std(ddof=1)) if len(day_returns)==24 and day_returns.notna().all() else None
    return daily,{'daily_response':daily_rows,'hourly_response':hourly_rows,'endpoint':ENDPOINT},quality
