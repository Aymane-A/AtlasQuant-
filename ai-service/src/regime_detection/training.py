import hashlib
import json
import numpy as np
from .features import Transform
from .models import GaussianModel, resets
from .labeling import label_states, classify


def train(frame, columns, states, kind, config):
    transform = Transform().fit(frame[list(columns)].to_numpy(), config.clip_quantile)
    x = transform.apply(frame[list(columns)].to_numpy())
    model = GaussianModel(states,kind,config.seed,config.variance_floor).fit(
        x,resets(frame.index),config.iterations,config.tolerance)
    probabilities, _, _ = model.forward(x,resets(frame.index))
    artifact = {'schema':1,'cadence':'1D','columns':list(columns),'config':config.dict(),
                'trained_from':str(frame.index[0]),'trained_through':str(frame.index[-1]),
                'training_rows':len(frame),'transform':transform.dict(),'model':model.dict(),
                'profiles':label_states(frame,probabilities,config.min_state_days),
                'terminal_probability':probabilities[-1].tolist()}
    artifact['version'] = hashlib.sha256(json.dumps(artifact,sort_keys=True).encode()).hexdigest()[:16]
    return artifact


def infer(artifact, frame, continuation=False):
    if artifact.get('schema') != 1 or frame.empty:
        raise ValueError('Invalid artifact or empty feature frame')
    model = GaussianModel.restore(artifact['model'])
    transform = Transform.restore(artifact['transform'])
    x = transform.apply(frame[artifact['columns']].to_numpy())
    reset = resets(frame.index)
    prior = None
    if continuation:
        import pandas as pd
        if frame.index[0] <= pd.Timestamp(artifact['trained_through']):
            raise ValueError('Inference overlaps training')
        if frame.index[0]-pd.Timestamp(artifact['trained_through']) == pd.Timedelta(days=1):
            reset[0] = False
            prior = np.asarray(artifact['terminal_probability'])
    states, ll, _ = model.forward(x,reset,prior)
    labels,p = classify(states,artifact['profiles'],artifact['config']['confidence'])
    return labels,p,states,ll
