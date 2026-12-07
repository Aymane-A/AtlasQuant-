import itertools
import json
import sys
from pathlib import Path
import numpy as np
import pandas as pd
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'src'))
from regime_detection.config import Config, CORE, OUTPUT, safe_path
from regime_detection.data import daily_bars
from regime_detection.features import build, Transform
from regime_detection.models import GaussianModel, cusum, resets
from regime_detection.training import train, infer
from regime_detection.labeling import classify, label_states
from regime_detection.evaluation import split, walk_forward, metrics
from regime_detection.reporting import write_json

# ✅ Fichiers live de HAR-LAD (paper-log) qui grandissent légitimement : exclus du hash baseline.
# Tous les autres fichiers (modèles, code, données historiques, résultats gelés) restent protégés.
LIVE_GROWING = {'ai-service/data/live/candles.csv','ai-service/data/live/forecasts.csv',
                'ai-service/data/live/run_log.csv','ai-service/results/live_eval_latest.json'}


def candles(days=400):
    rng = np.random.default_rng(9)
    c = 100*np.exp(np.cumsum(rng.normal(.0001,.003,days*24)))
    return pd.DataFrame({'timestamp':pd.date_range('2020-01-01',periods=len(c),freq='h',tz='UTC'),
                         'open':c,'high':c*1.01,'low':c*.99,'close':c,'volume':rng.uniform(50,100,len(c))})


def test_features_and_future_invariance():
    raw = candles()
    bars = daily_bars(raw)
    f = build(bars)
    t = f.index[50]
    assert f.loc[t,'return'] == pytest.approx(np.log(bars.close.loc[t]/bars.close.shift().loc[t]))
    r = np.log(bars.close/bars.close.shift())
    assert f.loc[t,'volatility'] == pytest.approx(r.loc[:t].tail(7).std())
    pd.testing.assert_frame_equal(build(daily_bars(raw.iloc[:200*24])),f.loc[:bars.index[199]])


@pytest.mark.parametrize('problem',['duplicate','reverse','negative','geometry','infinite','unaligned'])
def test_invalid_data(problem):
    raw = candles(3)
    if problem == 'duplicate': raw.loc[1,'timestamp'] = raw.loc[0,'timestamp']
    if problem == 'reverse': raw = raw.iloc[::-1]
    if problem == 'negative': raw.loc[0,'close'] = -1
    if problem == 'geometry': raw.loc[0,'high'] = 1
    if problem == 'infinite': raw.loc[0,'close'] = np.inf
    if problem == 'unaligned': raw.loc[0,'timestamp'] += pd.Timedelta(minutes=1)
    with pytest.raises(ValueError): daily_bars(raw)


def test_gaps_missing_and_partial_days():
    raw = candles(80)
    raw.loc[25,'volume'] = 0
    raw.loc[60,'close'] = np.nan
    raw = raw.drop(100)
    bars = daily_bars(raw.iloc[:-1])
    assert bars.iloc[[1,2,4,-1]].isna().all(axis=None)
    assert build(bars).notna().all(axis=None)


def test_scaler_training_only():
    x = np.arange(100.).reshape(-1,1)
    t = Transform().fit(x)
    before = t.dict()
    assert np.isfinite(t.apply(np.array([[1e100]]))).all()
    assert before == t.dict()


def test_splits_and_walkforward():
    f = build(daily_bars(candles()))
    a,b,c = split(f)
    assert a.index[-1]<b.index[0] and b.index[-1]<c.index[0]
    for tr,te in walk_forward(f):
        assert tr.index[-1]<te.index[0] and te.index[-1]<c.index[0]


def test_hmm_forward_matches_enumeration_and_prefix():
    m = GaussianModel(2)
    m.mean = np.array([[-1.],[1.]])
    m.var = np.ones((2,1))
    m.start = np.array([.4,.6])
    m.trans = np.array([[.8,.2],[.1,.9]])
    x = np.array([[-.8],[.1],[1.2]])
    p,ll,_ = m.forward(x)
    weights = np.zeros(2)
    for seq in itertools.product(range(2),repeat=3):
        w = m.start[seq[0]]
        for t,k in enumerate(seq):
            w *= np.exp(m.emission(x)[t,k])
            if t: w *= m.trans[seq[t-1],k]
        weights[seq[-1]] += w
    np.testing.assert_allclose(p[-1],weights/weights.sum())
    assert ll == pytest.approx(np.log(weights.sum()))
    np.testing.assert_allclose(p[:2],m.forward(x[:2])[0])
    np.testing.assert_allclose(p.sum(axis=1),1)
    np.testing.assert_allclose(m.forward(x[2:],prior=p[1])[0],p[2:])


def test_training_persistence_labeling_metrics():
    f = build(daily_bars(candles()))
    a,b,_ = split(f)
    artifact = train(a,CORE,3,'hmm',Config(iterations=12))
    restored = json.loads(json.dumps(artifact))
    out = infer(artifact,b,True)
    np.testing.assert_allclose(out[2],infer(restored,b,True)[2])
    np.testing.assert_allclose(out[1].sum(axis=1),1)
    np.testing.assert_allclose(np.array(artifact['model']['trans']).sum(axis=1),1)
    result = metrics(b,*out[:3])
    assert np.array(result['transition_counts']).sum() == len(b)-1
    assert resets(b.index).sum() == 1
    assert resets(b.index.as_unit('us')).sum() == 1
    assert sum(result['distribution'].values()) == pytest.approx(1)
    assert result['detection_delay'] is None
    labels,p = classify(np.full((1,3),1/3),[{'state':i,'label':label} for i,label in enumerate(['Bull Market','Bear Market','Sideways Market'])])
    assert labels[0] == 'Unknown'
    assert all(p['label']=='Unknown' for p in label_states(a,np.ones((len(a),1)),minimum=10000))


def test_isolation_and_output_guard():
    with pytest.raises(ValueError): safe_path(OUTPUT.parent/'models'/'har_lad_v1.json')
    with pytest.raises(ValueError): safe_path(OUTPUT/'..'/'data'/'live'/'oops')
    source = Path(__file__).resolve().parents[2]/'src'/'regime_detection'
    for path in source.glob('*.py'):
        text = path.read_text()
        assert 'from app' not in text and 'import paper_log' not in text
    baseline = json.loads((OUTPUT/'audit/baseline.json').read_text())
    import hashlib
    root = OUTPUT.parents[1]
    for name,digest in baseline['sha256'].items():
        if name in LIVE_GROWING:
            continue  # ✅ voir LIVE_GROWING en haut du fichier
        assert hashlib.sha256((root/name).read_bytes()).hexdigest() == digest,name


def test_cusum_change():
    assert not cusum(np.zeros(10),0,1).any()
    assert cusum(np.full(10,10.),0,1).all()


def test_output_overwrite_and_escape(tmp_path):
    target = tmp_path/'artifact.json'
    write_json(target,{'value':1})
    with pytest.raises(FileExistsError): write_json(target,{'value':2})
    assert json.loads(target.read_text()) == {'value':1}
    with pytest.raises(ValueError): write_json(OUTPUT.parent/'results'/'forbidden.json',{})


def test_state_label_permutation():
    f = build(daily_bars(candles()))
    p = np.zeros((len(f),2))
    p[:,0] = f['return']>0
    p[:,1] = 1-p[:,0]
    a = label_states(f,p)
    b = label_states(f,p[:,::-1])
    assert [v['label'] for v in a] == [v['label'] for v in b][::-1]
    np.testing.assert_allclose(classify(p,a)[1],classify(p[:,::-1],b)[1])


def test_shadow_success_duplicate_failure_and_stale(tmp_path):
    from regime_detection.live import predict
    from regime_detection.shadow import once
    bars = daily_bars(candles())
    f = build(bars)
    artifact = train(f.iloc[:250],CORE,2,'kmeans',Config())
    model = tmp_path/'selected_model.json'
    write_json(model,artifact)
    write_json(tmp_path/'summary.json',{'selected':'candidate'})
    write_json(tmp_path/'candidate/test/model.json',artifact)
    now = bars.index[-1]+pd.Timedelta(hours=1)
    out = tmp_path/'shadow'
    assert once(model,out,now,lambda _:bars)['status']=='ok'
    assert once(model,out,now,lambda _:bars)['status']=='already_recorded'
    saved = list((out/'predictions').glob('*.json'))
    assert len(saved)==1
    result = json.loads(saved[0].read_text())
    assert sum(result['probabilities'].values()) == pytest.approx(1)
    assert result['model_version']==artifact['version']
    def fail(_): raise ConnectionError('offline')
    assert once(model,out,now,fail)['status']=='error'
    assert len(list((out/'predictions').glob('*.json')))==1
    with pytest.raises(ValueError,match='stale'): predict(artifact,bars.iloc[:-1],now)
    with pytest.raises(ValueError,match='replay'): predict(artifact,bars.iloc[-60:],now)
    # Changing a validated artifact must fail closed.
    artifact['version']='modified'
    model.write_text(json.dumps(artifact))
    assert once(model,out,now,lambda _:bars)['status']=='error'
    (tmp_path/'INVALID.md').write_text('Invalid experiment')
    assert 'invalidated' in once(model,out,now,lambda _:bars)['error']


def test_em_and_gap_reset():
    rng = np.random.default_rng(7)
    x = np.r_[rng.normal(-3,.5,(100,1)),rng.normal(3,.5,(100,1))]
    reset = np.r_[True,np.zeros(199,dtype=bool)]
    model = GaussianModel(2).fit(x,reset)
    assert model.history[-1]>=model.history[0]-1e-6
    reset[100] = True
    p = model.forward(x,reset)[0]
    np.testing.assert_allclose(p[100:],model.forward(x[100:])[0])


def test_live_fetch_excludes_open_daily_candle(monkeypatch):
    from regime_detection.live import fetch_daily
    now = pd.Timestamp('2026-11-13 12:00',tz='UTC')
    stamps = pd.date_range('2026-11-10',periods=4,freq='D',tz='UTC')
    rows = [[int(t.timestamp()*1000),'100','102','98','101','50'] for t in stamps]
    class Response:
        def raise_for_status(self): pass
        def json(self): return rows
    monkeypatch.setattr('regime_detection.live.requests.get',lambda *a,**k:Response())
    bars = fetch_daily(now)
    assert len(bars)==3 and bars.index[-1]==now.floor('D')
    assert bars.close.iloc[-1]==101