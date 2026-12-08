import argparse
from pathlib import Path
import pandas as pd

def prepare(source, output):
    d=pd.read_csv(source)
    t=pd.to_datetime(d['open_time'],unit='ms',utc=True) if 'open_time' in d else pd.to_datetime(d['timestamp'],utc=True)
    if t.isna().any() or t.duplicated().any() or not t.is_monotonic_increasing or (t!=t.dt.floor('h')).any(): raise ValueError('Invalid timestamps')
    out=d[['open','high','low','close','volume']].apply(pd.to_numeric,errors='raise').copy()
    out.insert(0,'timestamp',t)
    with Path(output).open('x',encoding='utf-8') as f: out.to_csv(f,index=False)
if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('source'); p.add_argument('output'); a=p.parse_args(); prepare(a.source,a.output)
