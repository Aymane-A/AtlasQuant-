import argparse,json,hashlib,subprocess
from pathlib import Path
import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits
from src.direction_selection.selection import manifest as previous_manifest
from .core import *
OLD=Path('direction_prediction_artifacts/selection_v2')
OUT=Path('direction_prediction_artifacts/policy_v2')
FAILED=Path('direction_prediction_artifacts/policy_v1')
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def verify_archive():
    # Compare every archived byte to the already published commit.
    names = {'SHA256SUMS.txt','bootstrap_results.json','candidate_metrics.csv','class_metrics.csv','confusion_matrices.json','dataset_manifest.json','predictions_oos.csv','preregistration.json','selected_candidate.json','selection_verdict.json','started.marker','summary.json'}
    if {p.name for p in OLD.iterdir()} != names:
        raise ValueError('Unexpected Phase 3 archive contents')
    for name in sorted(names):
        p = OLD / name
        remote = subprocess.check_output(['git','show',f'9abe5bc:ai-service/{p.as_posix()}'])
        if p.read_bytes() != remote:
            raise ValueError('Archived commit mismatch: '+name)

def manifest(data):
    verify_archive()
    m=previous_manifest(data); reg=OLD/'preregistration.json'
    if sha(reg)!='5f10981167333b802d2a56a01ea0e95c83768e9558062a81d5ef6133a808ed60' or json.loads(reg.read_text())!=m: raise ValueError('Phase 3 manifest mismatch')
    names=set()
    for line in (OLD/'SHA256SUMS.txt').read_text().splitlines():
        h,n=line.split(maxsplit=1); p=OLD/n.strip(); names.add(p.name)
        if sha(p)!=h: raise ValueError('Phase 3 artifact mismatch')
    if names!={'bootstrap_results.json','candidate_metrics.csv','class_metrics.csv','confusion_matrices.json','dataset_manifest.json','predictions_oos.csv','preregistration.json','selected_candidate.json','selection_verdict.json','started.marker','summary.json'}: raise ValueError('Incomplete archive')
    if sha(OLD/'selection_verdict.json')!='5378ed4973357619f3f95ee6256b4f498eda94080b6eedc14ac1cdaa27cd414b': raise ValueError('Verdict mismatch')
    paths=[*OLD.iterdir(),*Path('src/direction_policy').glob('*.py'),*Path('src/direction_policy').glob('*.md'),*Path('tests/direction_policy').glob('*.py')]
    m['files'].update({p.as_posix():sha(p) for p in paths if p.is_file()})
    reg1=FAILED/'preregistration.json'
    if sha(reg1)!='9cac918a1c199e70fdac112eaaae2a8b840c9da02fac7597bec0df2e339d6a30': raise ValueError('Original freeze mismatch')
    old=json.loads(reg1.read_text())
    if old['files']!=m['files']: raise ValueError('Original frozen source mismatch')
    if {p.name for p in FAILED.iterdir()}!={'preregistration.json','started.marker','failure_report.json'}: raise ValueError('Unexpected failed attempt contents')
    if (FAILED/'started.marker').read_bytes()!=b'Single execution; preserve failures': raise ValueError('Original marker mismatch')
    report=json.loads((FAILED/'failure_report.json').read_text())
    if report['status']!='EXECUTION_FAILED' or report['completed_outer_folds']!=0: raise ValueError('Failure report mismatch')
    for p in [*FAILED.iterdir(),*Path('src/direction_policy_recovery').glob('*.py'),*Path('src/direction_policy_recovery').glob('*.md'),*Path('tests/direction_policy_recovery').glob('*.py')]:
        if p.is_file(): m['files'][p.as_posix()]=sha(p)
    m['recovery']='technical retry; no completed outer folds; unchanged scientific criteria'
    return m
def write(name,obj): (OUT/name).write_text(json.dumps(obj,indent=2,allow_nan=False),encoding='utf8')
def interval(frame,k,reps=10000):
    # Resample paired weekly confusion counts within each outer fold.
    groups=[]
    for _,g in frame.groupby('fold'):
        week=g.index.floor('D')-pd.to_timedelta(g.index.day_of_week,unit='D'); blocks=[]
        for _,b in g.groupby(week):
            y=b.target.to_numpy()+1
            blocks.append([np.bincount(3*y+b[c].to_numpy(dtype=int)+1,minlength=9).reshape(3,3) for c in (k,'D0')])
        groups.append(np.array(blocks))
    rng=np.random.default_rng(42); total=np.zeros((reps,2,3,3))
    for g in groups:
        total+=g[rng.integers(len(g),size=(reps,len(g)))].sum(axis=1)
    t=total.sum(-1); p=total.sum(-2); n=t.sum(-1); correct=np.trace(total,axis1=-2,axis2=-1)
    den=np.sqrt((n*n-(t*t).sum(-1))*(n*n-(p*p).sum(-1)))
    m=np.divide(correct*n-(t*p).sum(-1),den,out=np.zeros_like(n),where=den>0)
    return np.quantile(m[:,0]-m[:,1],[.005,.995]).tolist()
def complete_family(frame,k):
    return k in frame and not frame[k].isna().any()

def experiment(data):
    x,y=prepare(pd.read_csv(data)); requests=[(f,c) for f in FAMILIES for c in configs(f)]; ref=('D0',(0.,None,None)); frames=[]; searches=[]; selected={}; foldrows=[]
    bounds=pd.date_range('2023-01-01',periods=6,freq='6MS',tz='UTC')
    for i,(a,b) in enumerate(zip(bounds[:-1],bounds[1:]),1):
        chunks=[predict_split(x,y,*masks(x.index,l,r),requests) for l,r in inner_bounds(a)]
        truth=pd.concat([t for t,_ in chunks]); pool=lambda k:np.concatenate([p[k][0] for _,p in chunks]); base={k:stats(truth,pool(k))[0] for k in ('B0','B1','B2','B3')}; reference=stats(truth,pool(ref))[0]; chosen=[ref]; selected[str(i)]={}
        for f in FAMILIES[1:]:
            eligible=[]
            for c in configs(f):
                s=stats(truth,pool((f,c))); gates=checks(s,reference,base); m=s[0]; searches.append(dict(fold=i,family=f,alpha=c[0],bear=c[1],bull=c[2],mcc=m['mcc'],macro_f1=m['macro_f1'],balanced_accuracy=m['balanced_accuracy'],n=len(truth),recall_bearish=s[2][0],recall_neutral=s[2][1],recall_bullish=s[2][2],precision_bearish=s[1][0],precision_bullish=s[1][2],eligible=all(gates.values()),**gates))
                if all(gates.values()): eligible.append((-m['mcc'],-m['macro_f1'],c))
            c=min(eligible)[2] if eligible else None; selected[str(i)][f]=c
            if c is not None: chosen.append((f,c))
        t,p=predict_split(x,y,*masks(x.index,a,b),chosen); frame=pd.DataFrame({'target':t,'fold':i});
        for k,(pred,q) in p.items():
            name=k if isinstance(k,str) else k[0]; frame[name]=pred
            if q is not None:
                for j in range(3): frame[f'{name}_p{j}']=q[:,j]
            foldrows.append(dict(fold=i,model=name,**{k:v for k,v in stats(t,pred,q)[0].items() if k!='confusion'}))
        frames.append(frame); print('Completed outer fold',i,flush=True)
    frame=pd.concat(frames); metrics={}; classes=[]; matrices={}; summaries={}; ci={}; gates={}
    for k in ('B0','B1','B2','B3',*FAMILIES):
        if not complete_family(frame,k): continue
        cols=[f'{k}_p{j}' for j in range(3)]; q=frame[cols].to_numpy() if all(c in frame for c in cols) else None
        s=stats(frame.target,frame[k].astype(int),q); summaries[k]=s; metrics[k]=dict(s[0]); matrices[k]=metrics[k].pop('confusion')
        for j,c in enumerate(CLASSES): classes.append(dict(model=k,label=int(c),precision=s[1][j],recall=s[2][j],f1=s[3][j],support=s[4][j]))
    fm=pd.DataFrame(foldrows).pivot(index='fold',columns='model',values='mcc')
    for k in FAMILIES[1:]:
        if k not in summaries: gates[k]={'all_folds_selected':False}; continue
        ci[k]=interval(frame,k); gates[k]=checks(summaries[k],metrics['D0'],metrics); gates[k].update(bonferroni_ci=ci[k][0]>0,fold_wins=bool((fm[k]>fm.D0).sum()>=4))
    winners=sorted([k for k in gates if all(gates[k].values())],key=lambda k:(-metrics[k]['mcc'],-metrics[k]['macro_f1'],k))
    for name,rows in [('inner_search_results',searches),('outer_fold_metrics',foldrows),('class_metrics',classes)]: pd.DataFrame(rows).to_csv(OUT/(name+'.csv'),index=False)
    pd.DataFrame.from_dict(metrics,orient='index').to_csv(OUT/'pooled_metrics.csv'); frame.to_csv(OUT/'predictions_oos.csv')
    for name,obj in [('selected_parameters',selected),('confusion_matrices',matrices),('bootstrap_results',ci),('gate2b_verdict',{'verdict':'DEVELOPMENT_PASS' if winners else 'NO_WINNER','selected':winners[0] if winners else None,'gate_checks':gates,'n':len(frame)})]: write(name+'.json',obj)
def main():
    p=argparse.ArgumentParser(); p.add_argument('command',choices=['freeze','run']); p.add_argument('--data',type=Path,required=True); p.add_argument('--out',type=Path,default=OUT); p.add_argument('--accept-protocol',action='store_true'); a=p.parse_args()
    if a.out.resolve()!=OUT.resolve(): p.error('Fixed output path required')
    m=manifest(a.data)
    if a.command=='freeze':
        if not a.accept_protocol: p.error('Accept protocol first')
        OUT.mkdir(parents=True,exist_ok=False); write('preregistration.json',m); return
    if json.loads((OUT/'preregistration.json').read_text())!=m or {p.name for p in OUT.iterdir()}!={'preregistration.json'}: raise ValueError('Frozen manifest mismatch or non-pristine output')
    with (OUT/'started.marker').open('x') as f: f.write('Single execution; preserve failures')
    with threadpool_limits(limits=1): experiment(a.data)
    (OUT/'SHA256SUMS.txt').write_text(''.join(f'{sha(p)}  {p.name}\n' for p in sorted(OUT.iterdir()) if p.is_file()),encoding='ascii')
    print((OUT/'gate2b_verdict.json').read_text())
if __name__=='__main__': main()
