import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment
from .config import LABELS
from .models import resets


def split(frame):
    if len(frame)<300 or not frame.index.is_monotonic_increasing or not frame.index.is_unique:
        raise ValueError('Need at least 300 chronological daily feature rows')
    a,b = int(len(frame)*.6),int(len(frame)*.8)
    return frame.iloc[:a],frame.iloc[a:b],frame.iloc[b:]


def walk_forward(frame):
    # Folds never include the final 20% holdout.
    n = len(frame)
    for a,b in ((.4,.5),(.5,.6),(.6,.7),(.7,.8)):
        yield frame.iloc[:int(n*a)],frame.iloc[int(n*a):int(n*b)]


def metrics(frame, labels, probabilities, states):
    ids = states.argmax(axis=1)
    breaks = resets(frame.index)
    counts = np.zeros((states.shape[1],states.shape[1]),dtype=int)
    for t in range(1,len(ids)):
        if not breaks[t]:
            counts[ids[t-1],ids[t]] += 1
    totals = counts.sum(axis=1,keepdims=True)
    matrix = np.divide(counts,totals,out=np.zeros_like(counts,dtype=float),where=totals>0)
    durations = {label:[] for label in LABELS}
    start = 0
    for t in range(1,len(labels)+1):
        if t == len(labels) or breaks[t] or labels[t] != labels[start]:
            durations[labels[start]].append(t-start)
            start = t
    consecutive = ~breaks[1:]
    consistency = float(np.mean((labels[1:]==labels[:-1])[consecutive])) if consecutive.any() else None
    return {'rows':len(frame),'start':str(frame.index[0]),'end':str(frame.index[-1]),
            'distribution':{k:float(np.mean(labels==k)) for k in LABELS},
            'transition_counts':counts.tolist(),'transition_matrix':matrix.tolist(),
            'state_persistence':float(np.trace(counts)/counts.sum()) if counts.sum() else None,
            'classification_consistency':consistency,'mean_confidence':float(probabilities.max(axis=1).mean()),
            'mean_entropy':float(-(probabilities*np.log(np.maximum(probabilities,1e-300))).sum(axis=1).mean()),
            'duration_days':{k:{'runs':len(v),'mean':float(np.mean(v)) if v else None,
                                'median':float(np.median(v)) if v else None,'observed_lengths':v}
                             for k,v in durations.items()},
            'detection_delay':None,'detection_delay_reason':'No externally labeled onset ground truth',
            'feature_distributions':{k:{c:{'mean':float(frame.loc[labels==k,c].mean()),
                                          'median':float(frame.loc[labels==k,c].median())} for c in frame}
                                     for k in LABELS if np.any(labels==k)}}


def stability(previous, current, frame):
    from .training import infer
    a = infer(previous,frame)[2].argmax(axis=1)
    b = infer(current,frame)[2].argmax(axis=1)
    n = previous['model']['states']
    table = np.zeros((n,n),dtype=int)
    np.add.at(table,(a,b),1)
    r,c = linear_sum_assignment(-table)
    return {'aligned_agreement':float(table[r,c].sum()/len(a)), 'anchor_rows':len(a),
            'note':'Fixed past anchor, permutation-matched state IDs; descriptive, not accuracy'}
