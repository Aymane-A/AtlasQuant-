import argparse, hashlib, json, sys, subprocess
from pathlib import Path
from importlib.metadata import version
import numpy as np
import pandas as pd
from sklearn.metrics import matthews_corrcoef, precision_recall_fscore_support
from threadpoolctl import threadpool_limits
from src.direction_prediction.config import DATA_SHA256
from src.direction_prediction.data import hourly_frame
from src.direction_prediction.features import build_features
from src.direction_prediction.labels import build_labels
from src.direction_prediction.metrics import evaluate
from src.direction_prediction.baselines import predict_baselines
from .candidates import predict

START=pd.Timestamp('2025-07-01',tz='UTC'); END=pd.Timestamp('2026-01-01',tz='UTC')
OLD=Path('direction_prediction_artifacts/walk_forward_v1')

def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def manifest(data):
    old=json.loads((OLD/'preregistration.json').read_text())
    if sha(data)!=DATA_SHA256 or old['data_sha256']!=DATA_SHA256: raise ValueError('Data mismatch')
    for name,h in old['files'].items():
        if sha(Path(name))!=h: raise ValueError('V1 mismatch: '+name)
    versions={k:version(k) for k in old['versions']}
    if versions!=old['versions'] or sys.version!=old['python']: raise ValueError('Environment mismatch')
    freeze=subprocess.check_output([sys.executable,'-m','pip','freeze'],text=True).splitlines()
    if sorted(freeze)!=sorted(Path('requirements-direction-lock.txt').read_text().splitlines()): raise ValueError('Lock mismatch')
    if json.loads((OLD/'gate1_verdict.json').read_text())['verdict']!='PASS': raise ValueError('Gate 1 not passed')
    files=[*Path('src/direction_selection').glob('*.py'),*Path('src/direction_selection').glob('*.md'),*Path('tests/direction_selection').glob('*.py'),*map(Path,old['files']),OLD/'preregistration.json',OLD/'gate1_verdict.json',OLD/'SHA256SUMS.txt']
    for line in (OLD/'SHA256SUMS.txt').read_text().splitlines():
        h,n=line.split(maxsplit=1); p=OLD/n.strip()
        if sha(p)!=h: raise ValueError('Artifact mismatch: '+n)
        files.append(p)
    return {'data_sha256':sha(data),'files':{p.as_posix():sha(p) for p in sorted(set(files))},'versions':versions,'python':sys.version}

def split(index):
    return index+pd.Timedelta(hours=28)<START, (index>=START)&(index+pd.Timedelta(hours=4)<END)

def prepare(raw):
    raw=raw[pd.to_datetime(raw.open_time,unit='ms',utc=True)<END]
    x=hourly_frame(raw); f=build_features(x); y=build_labels(x)
    tr,te=split(x.index); ok=f.notna().all(axis=1)&y.target.notna()
    return f,y,tr&ok,te&ok

def intervals(frame,k,reps=2000):
    rng=np.random.default_rng(42); weeks=frame.index.as_unit('ns').asi8//(168*3600*10**9)
    groups=[np.flatnonzero(weeks==w) for w in np.unique(weeks)]
    y=frame.target.to_numpy(); a=frame[k].to_numpy(); b=frame.C1.to_numpy()
    vals=[]
    for _ in range(reps):
        ix=np.concatenate([groups[j] for j in rng.integers(len(groups),size=len(groups))])
        vals.append(matthews_corrcoef(y[ix],a[ix])-matthews_corrcoef(y[ix],b[ix]))
    return np.quantile(vals,[.00625,.99375]).tolist()

def gate_checks(m,c,rec,ci,baselines):
    if set(baselines)!= {'B0','B1','B2','B3'}: raise ValueError('Missing baseline')
    return {k:bool(v) for k,v in {
        'mcc_gain':m['mcc']-c['mcc']>=.02,
        'macro_f1_gain':m['macro_f1']-c['macro_f1']>=.03,
        'bearish_recall':rec[0]>=.20,
        'neutral_recall':rec[1]>=.65,
        'bullish_recall':rec[2]>=.20,
        'bonferroni_ci':ci[0]>0,
        **{f'mcc_vs_{k}':m['mcc']>v['mcc'] for k,v in baselines.items()}
    }.items()}

def eligible(m,c,rec,ci,baselines):
    return all(gate_checks(m,c,rec,ci,baselines).values())

def write(out,name,obj):
    (out/name).write_text(json.dumps(obj,indent=2),encoding='utf-8')

def run(data,out):
    reg=json.loads((out/'preregistration.json').read_text())
    if reg!=manifest(data): raise ValueError('Frozen manifest mismatch')
    if {p.name for p in out.iterdir()}!={"preregistration.json"}: raise ValueError("Output directory not pristine")
    with (out/'started.marker').open('x') as f: f.write('Single execution; preserve failures')
    f,y,tr,te=prepare(pd.read_csv(data)); a=f.loc[tr]; z=f.loc[te]; t=y.target.loc[te].astype(int); train=y.target.loc[tr].astype(int)
    if set(train)!= {-1,0,1}: raise ValueError('Missing training class')
    if set(t)!= {-1,0,1}: raise ValueError('Missing selection class')
    frame=pd.DataFrame({'target':t},index=z.index); metrics={}; recalls={}; classes=[]; matrices={}
    with threadpool_limits(limits=1):
        preds=predict_baselines(a,train,z,y.threshold.loc[te]); preds.update(predict(a,train,z))
        for k,(p,q) in preds.items():
            frame[k]=p
            if q is not None:
                for j in range(3): frame[f'{k}_p{j}']=q[:,j]
            m=evaluate(t,p,q); matrices[k]=m.pop('confusion'); metrics[k]=m
            pr,re,f1,s=precision_recall_fscore_support(t,p,labels=[-1,0,1],zero_division=0); recalls[k]=re.tolist()
            for j,c in enumerate([-1,0,1]): classes.append(dict(model=k,label=c,precision=pr[j],recall=re[j],f1=f1[j],support=s[j]))
        ci={k:intervals(frame,k) for k in ['C2','C3','C4','C5']}
    baselines={k:metrics[k] for k in ['B0','B1','B2','B3']}
    details={k:gate_checks(metrics[k],metrics['C1'],recalls[k],ci[k],baselines) for k in ci}
    checks={k:all(v.values()) for k,v in details.items()}
    winners=sorted([k for k in checks if checks[k]],key=lambda k:(-metrics[k]['mcc'],-metrics[k]['macro_f1'],k))
    winner=winners[0] if winners else None
    result={'verdict':'WINNER' if winner else 'NO_WINNER','selected':winner,'eligible':checks,'gate_checks':details,'n':len(t),'training_n':len(train),'metrics':metrics,'recalls':recalls}
    pd.DataFrame.from_dict(metrics,orient='index').rename_axis('model').to_csv(out/'candidate_metrics.csv'); pd.DataFrame(classes).to_csv(out/'class_metrics.csv',index=False); frame.to_csv(out/'predictions_oos.csv')
    for name,obj in [('confusion_matrices',matrices),('bootstrap_results',ci),('selection_verdict',result),('summary',result),('selected_candidate',{'candidate':winner}),('dataset_manifest',reg)]: write(out,name+'.json',obj)
    (out/'SHA256SUMS.txt').write_text(''.join(f'{sha(p)}  {p.name}\n' for p in sorted(out.iterdir()) if p.is_file()),encoding='ascii')
    print(json.dumps(result,indent=2))

def main():
    p=argparse.ArgumentParser(); p.add_argument('command',choices=['freeze','run']); p.add_argument('--data',type=Path,required=True); p.add_argument('--out',type=Path,required=True); p.add_argument('--accept-protocol',action='store_true'); a=p.parse_args()
    if a.command=='freeze':
        if not a.accept_protocol: p.error('Accept protocol first')
        m=manifest(a.data); a.out.mkdir(parents=True,exist_ok=False); write(a.out,'preregistration.json',m)
    else: run(a.data,a.out)
if __name__=='__main__': main()
