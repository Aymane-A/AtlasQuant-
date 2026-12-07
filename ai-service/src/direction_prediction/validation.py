import argparse,json
from pathlib import Path
import pandas as pd
from threadpoolctl import threadpool_limits
from .preregister import manifest
from .data import hourly_frame
from .features import build_features
from .labels import build_labels
from .splits import folds
from .baselines import predict_baselines
from .models import candidate
from .metrics import evaluate
from .bootstrap import paired

def run(data,out):
    reg=json.loads((out/'preregistration.json').read_text(encoding='utf-8'))
    if reg!=manifest(data): raise ValueError('Frozen manifest mismatch')
    with (out/'started.marker').open('x') as f: f.write('Single execution; preserve failures')
    raw=pd.read_csv(data); raw=raw[pd.to_datetime(raw.open_time,unit='ms',utc=True)<pd.Timestamp('2025-07-01',tz='UTC')]
    x=hourly_frame(raw); features=build_features(x); labels=build_labels(x)
    ok=features.notna().all(axis=1)&labels.target.notna(); rows=[]; reports=[]; matrices={}
    with threadpool_limits(limits=1):
        for i,tr,te in folds(x.index):
            tr=tr&ok;te=te&ok; a=features.loc[tr]; b=features.loc[te]; y=labels.target.loc[tr].astype(int); t=labels.target.loc[te].astype(int)
            if set(y)!= {-1,0,1} or set(t)!= {-1,0,1}: raise ValueError('Missing class')
            preds=predict_baselines(a,y,b,labels.threshold.loc[te]); m=candidate().fit(a,y);preds['C1']=(m.predict(b),m.predict_proba(b))
            f=pd.DataFrame({'fold':i,'target':t},index=b.index)
            for k,(p,q) in preds.items():
                f[k]=p
                if q is not None:
                    for j in range(3): f[f'{k}_p{j}']=q[:,j]
                r=evaluate(t,p,q);matrices[f'{i}_{k}']=r.pop('confusion');reports.append({'fold':i,'model':k,'n':len(t),**r})
            rows.append(f)
        allrows=pd.concat(rows); pooled={}
        for k in ['B0','B1','B2','B3','C1']:
            cols=[f'{k}_p{j}' for j in range(3)];pooled[k]=evaluate(allrows.target,allrows[k],allrows[cols].to_numpy() if cols[0] in allrows else None)
        ci={k:paired(allrows,k) for k in ['B0','B1','B2','B3']}
    table=pd.DataFrame(reports); pivot=table.pivot(index='fold',columns='model',values='mcc'); wins=int((pivot.C1>pivot[['B0','B1','B2','B3']].max(axis=1)).sum()); c=pooled['C1']; b=pooled['B1']; delta=c['mcc']-max(pooled[k]['mcc'] for k in ci)
    checks={'mcc_delta':delta>=.02,'fold_wins':wins>=4,'ci':all(v[0]>0 for v in ci.values()),'log_loss':c['log_loss']<b['log_loss'],'brier':c['brier']<b['brier']}
    result={'verdict':'PASS' if all(checks.values()) else 'FAIL','checks':checks,'delta':delta,'wins':wins,'pooled':pooled,'n':len(allrows)}
    table.to_csv(out/'fold_metrics.csv',index=False);allrows.to_csv(out/'predictions_oos.csv')
    for name,obj in [('confusion_matrices',matrices),('bootstrap_results',ci),('gate1_verdict',result),('summary',result),('dataset_manifest',reg)]: (out/(name+'.json')).write_text(json.dumps(obj,indent=2),encoding='utf-8')
    print(json.dumps(result,indent=2))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--data',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();run(a.data,a.out)
