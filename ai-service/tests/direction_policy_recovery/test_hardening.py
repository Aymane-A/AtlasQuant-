import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.metrics import matthews_corrcoef
from src.direction_policy_recovery import core
from src.direction_policy_recovery import __main__ as run

class Hardening(unittest.TestCase):
    def test_reserved_data(self):
        idx=pd.date_range(core.END-pd.Timedelta(hours=400),periods=450,freq='h')
        c=100+np.sin(np.arange(len(idx))/5)
        raw=pd.DataFrame(dict(open_time=idx.as_unit('ms').asi8,open=c,high=c+1,low=c-1,close=c,volume=10.))
        x,y=core.prepare(raw)
        self.assertGreater(len(x),0)
        raw.loc[idx>=core.END,['open','high','low','close']]*=100
        a,b=core.prepare(raw)
        pd.testing.assert_frame_equal(x,a); pd.testing.assert_frame_equal(y,b)
    def test_nested_leakage(self):
        for a in pd.date_range('2023-01-01',periods=5,freq='6MS',tz='UTC'):
            idx=pd.date_range(pd.Timestamp('2020-01-01',tz='UTC'),a+pd.Timedelta(days=2),freq='h',tz='UTC')
            for l,r in core.inner_bounds(a):
                tr,te=core.masks(idx,l,r)
                self.assertTrue((idx[tr]+pd.Timedelta(hours=28)<l).all())
                self.assertTrue((idx[te]+pd.Timedelta(hours=4)<r).all())
                self.assertLessEqual(r,a); self.assertFalse((tr&te).any())
    def test_manifest_mismatch(self):
        with TemporaryDirectory() as d, patch.object(run,'OUT',Path(d)), patch.object(run,'manifest',return_value={'changed':1}), patch.object(run,'experiment') as exp, patch('sys.argv',['policy','run','--data','dummy']):
            (Path(d)/'preregistration.json').write_text('{}')
            with self.assertRaises(ValueError): run.main()
            exp.assert_not_called(); self.assertFalse((Path(d)/'started.marker').exists())
    def test_no_rerun(self):
        with TemporaryDirectory() as d, patch.object(run,'OUT',Path(d)), patch.object(run,'manifest',return_value={}), patch.object(run,'experiment') as exp, patch('sys.argv',['policy','run','--data','dummy']):
            (Path(d)/'preregistration.json').write_text('{}'); marker=Path(d)/'started.marker'; marker.write_text('original')
            with self.assertRaises(ValueError): run.main()
            exp.assert_not_called(); self.assertEqual(marker.read_text(),'original')
    def test_incomplete_family(self):
        f=pd.DataFrame({'D1':[1,np.nan],'D2':[0,1]})
        self.assertFalse(run.complete_family(f,'D1')); self.assertFalse(run.complete_family(f,'D3')); self.assertTrue(run.complete_family(f,'D2'))
    def test_bootstrap_reference(self):
        f=pd.DataFrame({'fold':1,'target':[-1,0,1]*4,'D0':[0]*12,'D1':[-1,0,1]*4},index=pd.date_range('2023-01-02',periods=12,freq='h',tz='UTC'))
        delta=matthews_corrcoef(f.target,f.D1)-matthews_corrcoef(f.target,f.D0)
        np.testing.assert_allclose(run.interval(f,'D1',100),[delta,delta])
    def test_synthetic_integration(self):
        # Exercise full selection/output orchestration with deterministic mocked split predictions.
        idx=pd.date_range('2020-01-01','2025-07-01',freq='D',tz='UTC'); x=pd.DataFrame({'x':0},index=idx)
        def predict(x,y,tr,te,requests):
            t=pd.Series(np.resize([-1,0,1],te.sum()),index=x.index[te]); q=np.tile([.2,.6,.2],(len(t),1)); neutral=np.zeros(len(t),dtype=int)
            out={k:(neutral,None) for k in ('B0','B1','B2','B3')}
            for k in requests: out[k]=(neutral,q)
            return t,out
        with TemporaryDirectory() as d, patch.object(run,'OUT',Path(d)), patch.object(run,'prepare',return_value=(x,None)), patch.object(run.pd,'read_csv',return_value=None), patch.object(run,'predict_split',side_effect=predict):
            run.experiment(Path('synthetic')); import json
            v=json.loads((Path(d)/'gate2b_verdict.json').read_text()); self.assertEqual(v['verdict'],'NO_WINNER'); self.assertIsNone(v['selected'])
            self.assertTrue(all(g=={'all_folds_selected':False} for g in v['gate_checks'].values()))
