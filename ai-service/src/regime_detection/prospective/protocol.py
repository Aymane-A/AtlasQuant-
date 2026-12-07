import hashlib
import importlib.metadata
import json
from pathlib import Path
import numpy as np
import pandas as pd
from ..config import OUTPUT, RAW, CORE, Config
from ..data import load
from ..features import build
from ..training import infer
from .storage import read, publish, digest

MODEL = OUTPUT/'historical_v2/selected_model.json'
VERSION = '129529e9b41acd8a'
SOURCE = Path(__file__).resolve().parents[1]
PACKAGES = ('numpy','pandas','scipy','scikit-learn','requests','threadpoolctl')


def utc(value):
    t = pd.Timestamp(value)
    if t.tzinfo is None:
        raise ValueError('Explicit timezone required')
    return t.tz_convert('UTC')


def sha(file):
    return hashlib.sha256(Path(file).read_bytes()).hexdigest()


def model():
    if MODEL.parent.name != 'historical_v2' or (MODEL.parent/'INVALID.md').exists():
        raise ValueError('Only validated historical_v2 is permitted')
    a = read(MODEL)
    content = {k:v for k,v in a.items() if k!='version'}
    version = hashlib.sha256(json.dumps(content,sort_keys=True).encode()).hexdigest()[:16]
    if a['version']!=VERSION or version!=VERSION:
        raise ValueError('Frozen model version/hash mismatch')
    if (a['columns']!=list(CORE) or a['config']!=Config().dict() or a['cadence']!='1D'
        or a['schema']!=1 or a['model']['kind']!='hmm' or a['model']['states']!=5
        or not a['model']['converged']):
        raise ValueError('Frozen model feature/configuration/convergence mismatch')
    s = read(MODEL.parent/'summary.json')
    if s['selected']!='core_hmm_5' or a!=read(MODEL.parent/'core_hmm_5/test/model.json'):
        raise ValueError('Historical selection/artifact mismatch')
    return a


def reproduce():
    a = model()
    expected = pd.read_csv(MODEL.parent/'core_hmm_5/test/timeline.csv',index_col=0)
    expected.index = pd.to_datetime(expected.index,utc=True)
    f = build(load(RAW)).loc[expected.index]
    labels,p,states,_ = infer(a,f,continuation=True)
    np.testing.assert_allclose(p,expected[['p_'+k for k in
        ('Bull Market','Bear Market','Sideways Market','High Volatility Market','Unknown')]],rtol=1e-10,atol=1e-12)
    np.testing.assert_allclose(states,expected[['p_state_'+str(i) for i in range(5)]],rtol=1e-10,atol=1e-12)
    if not np.array_equal(labels,expected.regime) or not np.array_equal(states.argmax(axis=1),expected.state):
        raise ValueError('Historical decisions do not reproduce')
    return {'rows':len(f),'regimes_match':True,'states_match':True,
            'max_probability_error':float(np.max(np.abs(p-expected.filter(like='p_').iloc[:,:5].to_numpy()))),
            'model_sha256':sha(MODEL),'dataset_sha256':sha(RAW)}


def initialize(root,now):
    root = Path(root)
    if (root/'config/protocol.json').exists():
        return verify(root)
    evidence = reproduce()
    frozen = {str(p.relative_to(SOURCE)):sha(p) for p in SOURCE.rglob('*.py') if '__pycache__' not in p.parts}
    a = model()
    protocol = {'schema':1,'registered_at':utc(now).isoformat(),
        'first_day':(utc(now).floor('D')+pd.Timedelta(days=1)).date().isoformat(),
        'target_valid_days':30,'slot_minutes_utc':10,'deadline_minutes_utc':120,'retry_seconds':300,
        'model_version':VERSION,'model_sha256':sha(MODEL),'source_hashes':frozen,
        'runtime_versions':{p:importlib.metadata.version(p) for p in PACKAGES},
        'feature_configuration_hash':digest({'columns':a['columns'],'config':a['config'],
            'transform':a['transform'],'features_source_sha256':sha(SOURCE/'features.py')}),
        'source_parity':{'relative_tolerance':1e-7,'price_absolute_tolerance':1e-7,'volume_absolute_tolerance':1e-5},
        'warning_rules':{'confidence_jump':.25,'switch_fraction_7d':.5,'persistent_days':7,
                         'unknown_fraction':.25,'minimum_warning_days':7},
        'completion':'30 distinct valid scheduled days; preserve gaps; no backfill',
        'data_source':'Binance public daily OHLCV; hourly OHLCV used only for parity and diagnostics',
        'historical_reproduction':evidence}
    protocol['protocol_hash'] = digest(protocol)
    publish(root/'config/protocol.json',protocol)
    return protocol


def verify(root):
    p = read(Path(root)/'config/protocol.json')
    if digest({k:v for k,v in p.items() if k!='protocol_hash'})!=p['protocol_hash']:
        raise ValueError('Protocol integrity mismatch')
    if sha(MODEL)!=p['model_sha256'] or model()['version']!=p['model_version']:
        raise ValueError('Model integrity mismatch')
    for name,expected in p['source_hashes'].items():
        if sha(SOURCE/name)!=expected:
            raise ValueError('Frozen inference/monitor source changed: '+name)
    if p['runtime_versions']!={name:importlib.metadata.version(name) for name in PACKAGES}:
        raise ValueError('Runtime dependencies changed')
    return p
