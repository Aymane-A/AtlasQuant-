import hashlib
import platform
import numpy as np
import pandas as pd
import scipy
import sklearn
from threadpoolctl import threadpool_limits
from .config import Config, CORE, FULL, LABELS, safe_path
from .data import load
from .features import build
from .training import train, infer
from .evaluation import split, walk_forward, metrics, stability
from .reporting import write_json, write_csv
from .models import cusum


def evaluate(artifact, train_frame, test, path):
    labels,p,states,ll = infer(artifact,test,continuation=True)
    m = metrics(test,labels,p,states)
    m['log_density_per_day'] = ll/len(test)
    m['converged'] = artifact['model']['converged']
    timeline = test.copy()
    timeline['regime'] = labels
    timeline['state'] = states.argmax(axis=1)
    for i,label in enumerate(LABELS):
        timeline['p_'+label] = p[:,i]
    for i in range(states.shape[1]):
        timeline['p_state_'+str(i)] = states[:,i]
    write_csv(path/'timeline.csv',timeline)
    write_json(path/'metrics.json',m)
    write_json(path/'model.json',artifact)
    write_json(path/'distribution.json',m['distribution'])
    write_json(path/'transitions.json',{'counts':m['transition_counts'],'probabilities':m['transition_matrix']})
    write_json(path/'durations.json',m['duration_days'])
    write_json(path/'feature_distributions.json',m['feature_distributions'])
    alarms = cusum(test['return'],train_frame['return'].mean(),train_frame['return'].std())
    write_csv(path/'cusum.csv',pd.DataFrame({'alarm':alarms},index=test.index))
    m['cusum_alarms'] = int(alarms.sum())
    return m


@threadpool_limits.wrap(limits=1)
def run(data, output, config=Config()):
    output = safe_path(output)
    output.mkdir(parents=True,exist_ok=False)
    bars = load(data)
    frame = build(bars)
    tr,val,test = split(frame)
    write_json(output/'configuration.json',config.dict())
    write_json(output/'metadata.json',{'dataset':str(data),'sha256':hashlib.sha256(data.read_bytes()).hexdigest(),
        'daily_grid':len(bars),'complete_days':int(bars.notna().all(axis=1).sum()),'feature_days':len(frame),
        'dropped_feature_days':len(bars)-len(frame),'python':platform.python_version(),
        'numpy':np.__version__,'pandas':pd.__version__,'scipy':scipy.__version__,'sklearn':sklearn.__version__,
        'split':{k:[str(f.index[0]),str(f.index[-1]),len(f)] for k,f in [('train',tr),('validation',val),('test',test)]},
        'inference':'causal filtered; never smoothed','selection':'HMM validation density within core features only; report other candidates without cross-dimensional density ranking'})
    results = {}
    for name,cols in [('core',CORE),('full',FULL)]:
        for kind in ('hmm','kmeans'):
            for k in (2,3,4,5):
                key = f'{name}_{kind}_{k}'
                print('Evaluating',key,flush=True)
                artifact = train(tr,cols,k,kind,config)
                validation = evaluate(artifact,tr,val,output/key/'validation')
                folds,previous = [],None
                for i,(ft,fe) in enumerate(walk_forward(frame)):
                    fitted = train(ft,cols,k,kind,config)
                    m = evaluate(fitted,ft,fe,output/key/f'fold_{i+1}')
                    if previous:
                        m['stability'] = stability(previous,fitted,tr.iloc[:100])
                    folds.append(m)
                    previous = fitted
                results[key] = {'validation':validation,'folds':folds}
    eligible = [k for k in results if k.startswith('core_hmm') and results[k]['validation']['converged']]
    if not eligible:
        write_json(output/'summary.json',{'candidates':results,'selected':None,'blocker':'No converged core HMM'})
        return output
    selected = max(eligible,key=lambda k:results[k]['validation']['log_density_per_day'])
    # Freeze selection before opening final test for evaluation. No final refit/tuning.
    write_json(output/'selection.json',{'selected':selected,'criterion':'validation density; no market-accuracy claim'})
    for key in results:
        name,kind,k = key.split('_')
        fitted = train(pd.concat([tr,val]),CORE if name=='core' else FULL,int(k),kind,config)
        results[key]['test'] = evaluate(fitted,pd.concat([tr,val]),test,output/key/'test')
        if key == selected:
            write_json(output/'selected_model.json',fitted)
    write_json(output/'summary.json',{'selected':selected,'candidates':results,
        'status':'experimental; no labeled regime accuracy or trading benefit established'})
    return output
