import argparse,csv,datetime as dt,hashlib,json,math,zipfile
from pathlib import Path
UTC=dt.timezone.utc; H=dt.timedelta(hours=1)
def ts(s):
 t=dt.datetime.fromisoformat(s.replace('Z','+00:00'))
 if t.tzinfo is None: raise ValueError('timezone required')
 return t.astimezone(UTC)
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def manifest(root):
 a=root/'ai-service'; paths=list((a/'src/anomaly_detection').glob('*.py'))+list((a/'anomaly_ops').rglob('*'))+[a/'data/raw/BTCUSDT_1h_raw.csv',root/'.github/workflows/anomaly-shadow.yml']; return {p.relative_to(root).as_posix():sha(p) for p in sorted(paths) if p.is_file() and '__pycache__' not in p.parts}
def save(p,x):
 with p.open('x',encoding='utf8') as f: json.dump(x,f,indent=2,allow_nan=False)
def severity(x,e,q): return 'Extreme' if x>=q else 'Elevated' if x>=e else 'Normal'
def inspect(rows,start,end,now,meta):
 stop=min(end,now.replace(minute=0,second=0,microsecond=0)); expected=max(0,int((stop-start)/H)); seen={}; errors=[]; lags=[]
 for r in rows:
  t=ts(r['timestamp'])
  if not start<=t<stop: continue
  if t in seen: errors.append('duplicate '+str(t)); continue
  seen[t]=False
  try:
   lag=(ts(r['recorded_at'])-t-H).total_seconds()/60
   a=float(r['robust_score']); b=float(r['iforest_score']); ra=severity(a,meta['robust_thresholds']['elevated'],meta['robust_thresholds']['extreme']); rb=severity(b,meta['iforest_thresholds']['elevated'],meta['iforest_thresholds']['extreme']); rank=['Normal','Elevated','Extreme']
   ok=(t.minute==t.second==t.microsecond==0 and 0<=lag<=120 and ts(r['recorded_at'])<=now and r['status']=='ok' and r['in_sample'] is False and ts(r['trained_through'])==ts(meta['trained_through']) and math.isfinite(a) and math.isfinite(b) and r['robust_severity']==ra and r['iforest_severity']==rb and r['severity']==max((ra,rb),key=rank.index))
   if not ok: raise ValueError('invalid report')
   seen[t]=True; lags.append(lag)
  except (KeyError,ValueError,TypeError) as e: errors.append(str(t)+': '+str(e))
 n=sum(seen.values()); p95=sorted(lags)[math.ceil(.95*n)-1] if n else None
 return dict(expected=expected,valid=n,coverage=n/expected if expected else None,p95_minutes=p95,errors=errors,missing=[str(start+i*H) for i in range(expected) if not seen.get(start+i*H)],complete=now>=end+2*H)
def main():
 p=argparse.ArgumentParser(); p.add_argument('action',choices=['freeze','status']); p.add_argument('--root',type=Path,default=Path('.')); p.add_argument('--reports',type=Path); p.add_argument('--accept-protocol',action='store_true'); a=p.parse_args(); root=a.root.resolve(); out=root/'ai-service/anomaly_detection_artifacts/prospective_v1'; now=dt.datetime.now(UTC); meta=json.loads((root/'ai-service/anomaly_ops/detector/detector.json').read_text()); m=manifest(root)
 if a.action=='freeze':
  if not a.accept_protocol: p.error('Read PROTOCOL.md and explicitly accept first')
  if m.get('ai-service/anomaly_ops/detector/iforest.pkl')!='10b728272b3fda16e4c94ac3ad8a9c15ee21ff54ba36a44ca0493fd18d6cf08f' or m.get('ai-service/data/raw/BTCUSDT_1h_raw.csv')!='97a5632c4c436077ab4d5e41f898fc55447bb6a832d680b51443953aa0e70991': raise ValueError('artifact mismatch')
  start=now.replace(hour=0,minute=0,second=0,microsecond=0)+dt.timedelta(days=1); out.mkdir(parents=True,exist_ok=False); save(out/'preregistration.json',dict(frozen_at=str(now),start=str(start),end=str(start+dt.timedelta(days=60)),manifest=m,protocol_sha256=sha(Path(__file__).with_name('PROTOCOL.md')),script_sha256=sha(Path(__file__)))); print(out); return
 if not a.reports: p.error('--reports required')
 reg=json.loads((out/'preregistration.json').read_text()); start,end=ts(reg['start']),ts(reg['end']);
 with zipfile.ZipFile(a.reports) as z: rows=[json.loads(z.read(n)) for n in z.namelist() if n.endswith('.json')]
 result=inspect(rows,start,end,now,meta); result['local_integrity']=m==reg['manifest'] and sha(Path(__file__))==reg['script_sha256'] and sha(Path(__file__).with_name('PROTOCOL.md'))==reg['protocol_sha256']; result['gate2']='PENDING' if not result['complete'] else ('PASS' if result['coverage']>=.98 and not result['errors'] and result['p95_minutes'] is not None and result['p95_minutes']<=60 else 'FAIL'); result['gate1']='PENDING_RUNTIME_PROVENANCE' if result['local_integrity'] else 'FAIL'; result['gate3']='PENDING_REPLAY'; result['gate4']='PENDING_INDEPENDENT_LABELS'; result['overall']='NOT_VALIDATED'; save(out/('status_'+now.strftime('%Y%m%dT%H%M%S%fZ')+'.json'),result); print(json.dumps({k:v for k,v in result.items() if k!='missing'},indent=2))
if __name__=='__main__': main()
