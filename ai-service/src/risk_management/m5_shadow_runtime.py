"""M5 shadow only. No orders, no production endpoints. UTC throughout."""
import argparse, hashlib, json, math, os, time, urllib.request, urllib.parse, urllib.error
from pathlib import Path
from datetime import datetime, timezone, timedelta
import importlib.metadata as md
import numpy as np
import pandas as pd
from . import m5_phase2 as b, m5_statistical_protocol as s, m5_phase1 as f
BASE=Path(__file__).resolve().parent/'m5_shadow_config'
LEDGER=Path(os.environ.get('M5_LEDGER','risk_management_artifacts/m5_shadow'))
H=3600000
SOURCE_ENDPOINT="https://data-api.binance.vision"
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

def need(ok,msg):
    if not ok: raise RuntimeError(msg)
def digest(x): return hashlib.sha256(x).hexdigest()
def sha(p): return digest(p.read_bytes())
def read(p): return json.loads(p.read_text(encoding='utf-8'))
def now(): return pd.Timestamp.now(tz='UTC')
def encode(x): return json.dumps(x,sort_keys=True,indent=2,allow_nan=False).encode()
def append(root,kind,key,obj):
    need('/' not in key and '\\' not in key,'bad key')
    p=root/kind/(key+'.json'); p.parent.mkdir(parents=True,exist_ok=True)
    data=encode(obj)
    # Exclusive creation, never overwrite. Partial writes fail closed on next read.
    with p.open('xb') as out: out.write(data); out.flush(); os.fsync(out.fileno())
    return p

def get(path,params=None):
    url=SOURCE_ENDPOINT+path+'?'+urllib.parse.urlencode(params or {})
    need(os.environ.get("M5_DATA_ACCESS_APPROVED")=="true","provider access approval required")
    opener=urllib.request.build_opener(NoRedirect())
    for attempt in range(3):
        try:
            with opener.open(url,timeout=30) as r: return json.load(r)
        except urllib.error.HTTPError as exc:
            if exc.code not in (408, 429, 500, 502, 503, 504) or attempt==2: raise
            delay=2**attempt
            if exc.code==429:
                retry=exc.headers.get('Retry-After')
                if retry:
                    from email.utils import parsedate_to_datetime
                    try: delay=max(delay,int(retry))
                    except ValueError:
                        delay=max(delay,(parsedate_to_datetime(retry)-datetime.now(timezone.utc)).total_seconds())
                if delay>60: raise
            time.sleep(delay)
        except (OSError,ValueError):
            if attempt==2: raise
            time.sleep(2**attempt)

def fetch(start,end):
    # end exclusive; caller passes only closed hours. No gap filling.
    lo=int(start.timestamp()*1000); hi=int(end.timestamp()*1000); rows=[]
    while lo<hi:
        stop=min(hi,lo+1000*H)
        page=get('/api/v3/klines',dict(symbol='BTCUSDT',interval='1h',startTime=lo,endTime=stop-1,limit=1000))
        need(isinstance(page,list),'invalid response')
        for r in page:
            need(len(r)>=7 and lo<=r[0]<stop and r[0]%H==0,'off-grid/out-of-range response')
            rows.append([r[0],*map(float,r[1:6]),r[6]])
        lo=stop; time.sleep(.12)
    return pd.DataFrame(rows,columns=['open_time','open','high','low','close','volume','close_time'])

def frame(raw,start,end):
    raw=raw.copy(); need(not raw.open_time.duplicated().any(),'duplicate candles')
    idx=pd.to_datetime(raw.open_time,unit='ms',utc=True); need(idx.is_monotonic_increasing and (idx==idx.dt.floor('h')).all(),'invalid grid')
    need(((idx>=start)&(idx<end)).all(),'outside prefix')
    raw.index=idx; x=raw.reindex(pd.date_range(start,end,freq='h',inclusive='left'))
    v=x[['open','high','low','close','volume']]; x['eligible']=np.isfinite(v).all(axis=1)&(v>0).all(axis=1)&(x.high>=v[['open','close','low']].max(axis=1))&(x.low<=v[['open','close']].min(axis=1))&(x.close_time-x.open_time==H-1)
    return x

def calculate(x):
    daily=f.target(x).loc[lambda z:z.index.hour==0]; y=daily.to_numpy(float,copy=True); a=b.predict(y)
    return daily.index,y,a

def semester(t): return pd.Timestamp(year=t.year,month=1 if t.month<=6 else 7,day=1,tz='UTC')
def selection(x,cut):
    idx,y,a=calculate(x.loc[x.index<cut]); rank,n=s.select(a,y,idx,idx+pd.Timedelta(hours=25),cut)
    need(bool(rank),'no eligible selection'); return dict(semester=str(cut.date()),selected=rank[0][2],ranking=rank,common_pairs=n)
def verify():
    cfg=read(BASE/'LOCK.json'); need(sha(BASE/'POLICY.json')==cfg['policy_sha256'],'policy mismatch')
    for m in (b,s,f): need(sha(Path(m.__file__))==cfg['code'][m.__name__],'model code mismatch '+m.__name__)
    need(sha(Path(__file__))==cfg['runtime_sha256'],'runtime changed')
    for k,v in cfg['environment'].items(): need(md.version(k)==v,'environment mismatch '+k)
    need(sha(BASE/'INITIAL_SELECTION.json')==cfg['selection_sha256'],'selection changed'); return cfg

def monitor(root,start):
    end=now().floor('D'); first=pd.Timestamp(start,tz='UTC'); days=pd.date_range(first,end,freq='D'); days=[d for d in days if d+pd.Timedelta(hours=2)<now()]
    available=0; losses=[]; late=0; invalid=0; missing=[]
    for d in days:
        key=str(d.date()); p=root/'forecasts'/(key+'.json')
        if not p.exists(): missing.append(key); continue
        r=read(p); nominal=d+pd.Timedelta(hours=1); issued=pd.Timestamp(r['issued']); q,e=r['var'],r['es']
        if not nominal<=issued<=nominal+pd.Timedelta(hours=1): late+=1; continue
        if not (math.isfinite(q) and math.isfinite(e) and q<=e<=1): invalid+=1; continue
        available+=1; sp=root/'settlements'/(key+'.json')
        if sp.exists():
            z=read(sp); need(z['forecast_sha256']==sha(p),'settlement linkage mismatch')
            if z['loss'] is not None: losses.append((z['loss'],q,e))
    metrics={}
    if losses:
        y,q,e=np.array(losses).T; pin,joint=b.scores(y,np.column_stack([q,e])); metrics=dict(pairs=len(y),pinball=float(pin.mean()),joint=float(joint.mean()),exceedance=float((y>q).mean()),es_residual=float((e-q-np.maximum(y-q,0)/.05).mean()))
    return dict(scheduled=len(days),available=available,availability=available/len(days) if len(days) else None,late=late,invalid=invalid,missing=missing,descriptive=metrics,production_authorized=False)

def run(cfg,start,mode="once"):
    t=now(); day=t.floor('D'); nominal=day+pd.Timedelta(hours=1); key=str(day.date()); first=pd.Timestamp(start,tz='UTC'); need(day>=first,'before authorized start')
    # Settle existing forecasts, never create historical forecasts.
    for p in sorted((LEDGER/'forecasts').glob('*.json')) if mode=='settle' else []:
        r=read(p); maturity=pd.Timestamp(r['maturity']); sp=LEDGER/'settlements'/p.name
        if t<maturity or sp.exists(): continue
        anchor=pd.Timestamp(r['nominal'])-pd.Timedelta(hours=1); raw=fetch(anchor,maturity); x=frame(raw,anchor,maturity); loss=f.target(x).iloc[0]
        if not np.isfinite(loss): continue # retry missing settlement on later run
        append(LEDGER,'settlements',p.stem,dict(source_endpoint=SOURCE_ENDPOINT,run_id=os.environ.get('GITHUB_RUN_ID'),code_sha=os.environ.get('GITHUB_SHA'),loss=float(loss),settled=str(now()),forecast_sha256=sha(p),input_sha256=digest(raw.to_csv(index=False).encode())))
    if mode=="settle": return
    if not nominal<=now()<=nominal+pd.Timedelta(hours=1): return
    if (LEDGER/'forecasts'/(key+'.json')).exists(): return
    # Use approved historical snapshot through its end; append fresh API data only.
    raw=pd.read_csv(BASE/'HISTORY.csv',float_precision='round_trip'); need(sha(BASE/'HISTORY.csv')==cfg['history_sha256'],'history mismatch')
    boundary=pd.Timestamp(cfg['history_end']); need(boundary<=nominal,'history exceeds nominal')
    raw=pd.concat([raw,fetch(boundary,nominal)],ignore_index=True); x=frame(raw,pd.Timestamp('2020-01-01',tz='UTC'),nominal)
    cut=semester(day); sk=str(cut.date()); sp=LEDGER/'selections'/(sk+'.json')
    if sp.exists(): sel=read(sp)
    else:
        initial=read(BASE/'INITIAL_SELECTION.json')
        if initial['semester']==sk: sel=dict(initial,recorded=str(now()),mode='historical_reconstruction')
        else:
            sel=dict(selection(x,cut),recorded=str(now()),mode='live_selection' if day==cut else 'delayed_prefix_reconstruction')
        need(now()<=nominal+pd.Timedelta(hours=1),'selection late'); append(LEDGER,'selections',sk,sel)
    idx,y,a=calculate(x); need(idx[-1]==day and list(a)==read(BASE/'POLICY.json')['grid'],'grid mismatch'); q,e=map(float,a[sel['selected']][-1]); need(math.isfinite(q) and math.isfinite(e) and q<=e<=1,'forecast unavailable')
    issued=now(); need(nominal<=issued<=nominal+pd.Timedelta(hours=1),'late issuance')
    append(LEDGER,'forecasts',key,dict(nominal=str(nominal),issued=str(issued),maturity=str(nominal+pd.Timedelta(days=1)),var=q,es=e,config=sel['selected'],selection_cutoff=sk,selection_sha256=sha(sp),input_sha256=digest(raw.to_csv(index=False).encode()),policy_sha256=cfg['policy_sha256'],runtime_sha256=cfg['runtime_sha256'],missing_reason=None,source_endpoint=SOURCE_ENDPOINT,run_id=os.environ.get('GITHUB_RUN_ID'),code_sha=os.environ.get('GITHUB_SHA')))

def main():
    p=argparse.ArgumentParser(); p.add_argument('mode',choices=['status','once','settle']); a=p.parse_args(); cfg=verify(); start=os.environ.get('M5_START_DATE','')
    need(bool(start),'M5_START_DATE required'); need(os.environ.get('M5_SHADOW_APPROVED')==cfg['runtime_sha256'],'separate runtime approval required')
    if a.mode in ('once','settle'):
        need(os.environ.get('M5_LIVE_ENABLED')=='true','disabled'); run(cfg,start,a.mode)
    print(json.dumps(monitor(LEDGER,start),indent=2))
if __name__=='__main__': main()
