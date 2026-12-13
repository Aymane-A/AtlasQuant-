import os, sys, json, re, math, hashlib, subprocess
from pathlib import Path
from datetime import datetime, timedelta, timezone
RUNTIME = "5ca9f113e21db437023d4dcd9b756a90e7e504cd21ca360da79044144d5b9f24"
POLICY = "e6d1d01e1bb0eb6efaad2532c09c54fca7a235cc35ae2de762dac8adc90027b6"
SOURCE = "https://data-api.binance.vision"
def need(ok,msg):
    if not ok: raise RuntimeError(msg)
def git(root,*args):
    return subprocess.check_output(['git','-C',str(root),*args],text=True,stderr=subprocess.STDOUT).strip()
def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):
    need(p.is_file() and not p.is_symlink(),'invalid record path')
    def pairs(items):
        result={}
        for k,v in items:
            need(k not in result,'duplicate JSON key'); result[k]=v
        return result
    def number(x):
        v=float(x); need(math.isfinite(v),'nonfinite JSON number'); return v
    return json.loads(p.read_text(encoding='utf-8'),object_pairs_hook=pairs,parse_float=number,parse_constant=number)
def ts(x):
    t=datetime.fromisoformat(x); need(t.utcoffset()==timedelta(0),'UTC required'); return t
def hexid(x,n): return isinstance(x,str) and re.fullmatch('[0-9a-f]{'+str(n)+'}',x) is not None
def finite(x): return type(x) in (int,float) and math.isfinite(x)
GRID = {f'{b}_{w}' for b in ('B0','B1') for w in (250,500,750)} | {f'B2_{l}' for l in (.94,.97,.99)} | {f'B4_{l}_{w}' for l in (.94,.97,.99) for w in (250,500,750)}
def validate_selection(r):
    rank=r['ranking']; n=r['common_pairs']
    need(type(n) is int and 150<=n<=180 and isinstance(rank,list) and 1<=len(rank)<=18,'invalid ranking coverage')
    need(all(isinstance(x,list) and len(x)==3 and finite(x[0]) and finite(x[1]) and x[2] in GRID for x in rank),'invalid ranking entry')
    need(len({x[2] for x in rank})==len(rank) and rank==sorted(rank) and r['selected']==rank[0][2],'invalid selection order')
def validate(root):
    paths=[]
    for line in git(root,'status','--porcelain=v1','--untracked-files=all').splitlines():
        need(line.startswith('?? '),'existing ledger changed')
        p=line[3:]; need(re.fullmatch(r'(forecasts|settlements|selections)/\d{4}-\d{2}-\d{2}\.json',p),'unexpected path')
        kind,key=p.split('/'); day=datetime.fromisoformat(key[:-5]).replace(tzinfo=timezone.utc); nominal=day+timedelta(hours=1)
        r=read(root/p); need(isinstance(r,dict),'invalid object')
        if kind=='selections':
            need(day.day==1 and day.month in (1,7) and r['semester']==key[:-5] and isinstance(r['selected'],str) and bool(r['selected']) and bool(r['ranking']) and r['common_pairs']>0,'invalid selection')
            ts(r['recorded']); validate_selection(r)
        else:
            need(r['source_endpoint']==SOURCE and hexid(r['input_sha256'],64) and hexid(r['code_sha'],40) and str(r['run_id']).isdigit(),'invalid provenance')
            need(r['code_sha']==os.environ.get('GITHUB_SHA') and str(r['run_id'])==os.environ.get('GITHUB_RUN_ID'),'run mismatch')
            if kind=='forecasts':
                need(ts(r['nominal'])==nominal and nominal<=ts(r['issued'])<=nominal+timedelta(hours=1) and ts(r['maturity'])==nominal+timedelta(days=1),'invalid timing')
                need(finite(r['var']) and finite(r['es']) and r['var']<=r['es']<=1,'invalid risk')
                need(r['runtime_sha256']==RUNTIME and r['policy_sha256']==POLICY and r['missing_reason'] is None,'invalid lock')
                cut=day.strftime('%Y-')+('01-01' if day.month<=6 else '07-01'); sp=root/'selections'/(cut+'.json')
                validate_selection(read(sp))
                need(r['selection_cutoff']==cut and r['selection_sha256']==digest(sp) and r['config']==read(sp)['selected'],'invalid selection linkage')
            else:
                fp=root/'forecasts'/key; f=read(fp)
                need(r['forecast_sha256']==digest(fp) and finite(r['loss']) and r['loss']<=1 and ts(r['settled'])>=ts(f['maturity']),'invalid settlement')
        paths.append(p)
    return paths
def persist(root, test_remote=None):
    root=Path(root).resolve()
    need(all(os.environ.get(k)=='true' for k in ('GITHUB_ACTIONS','M5_LIVE_ENABLED','M5_DATA_ACCESS_APPROVED')) and os.environ.get('M5_SHADOW_APPROVED')==RUNTIME,'approval required')
    branch='m5-shadow-log' if test_remote is None else 'm5-test-ledger'
    need(git(root,'branch','--show-current')==branch,'wrong branch')
    if test_remote is not None:
        remote=Path(test_remote).resolve(); need(remote.is_dir() and Path(git(root,'remote','get-url','origin')).resolve()==remote,'wrong isolated remote')
        need(git(remote,'rev-parse','--is-bare-repository')=='true','not bare')
    else:
        need(git(root,'remote','get-url','origin') in ('https://github.com/Aymane-A/AtlasQuant-','https://github.com/Aymane-A/AtlasQuant-.git'),'wrong official remote')
    fetch_urls=git(root,'remote','get-url','--all','origin').splitlines()
    push_urls=git(root,'remote','get-url','--push','--all','origin').splitlines()
    need(len(fetch_urls)==len(push_urls)==1 and fetch_urls==push_urls,'unexpected effective push URL')
    paths=validate(root)
    if not paths:return
    git(root,'-c','user.name=atlasquant-m5','-c','user.email=m5@example.invalid','add','--',*paths)
    git(root,'-c','user.name=atlasquant-m5','-c','user.email=m5@example.invalid','commit','-m','M5 append-only records')
    git(root,'push','origin','HEAD:refs/heads/'+branch)
if __name__=='__main__': persist(Path(sys.argv[1]))
