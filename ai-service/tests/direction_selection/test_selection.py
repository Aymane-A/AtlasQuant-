import unittest
import tempfile
import json
from pathlib import Path
from unittest.mock import patch
from src.direction_selection import selection
import numpy as np
import pandas as pd
from src.direction_selection.candidates import decisions,predict
from src.direction_selection.selection import split,eligible,intervals,prepare
class Tests(unittest.TestCase):
    def test_split(self):
        ix=pd.to_datetime(['2025-06-29 19:00','2025-06-29 20:00','2025-07-01','2025-12-31 19:00','2025-12-31 20:00','2026-01-01'],utc=True,format='mixed'); a,b=split(ix)
        self.assertEqual(a.tolist(),[True,False,False,False,False,False]); self.assertEqual(b.tolist(),[False,False,True,True,False,False])
    def test_rule(self):
        self.assertEqual(decisions(np.array([[.3,.4,.3],[.2,.5,.3],[.2,.6,.2]])).tolist(),[-1,1,0])
    def test_gate(self):
        c={'mcc':.1,'macro_f1':.3}; m={'mcc':.13,'macro_f1':.34}
        b={k:{'mcc':.09} for k in ['B0','B1','B2','B3']}
        self.assertTrue(eligible(m,c,[.2,.65,.2],[.01,.05],b)); self.assertFalse(eligible(m,c,[.2,.65,.19],[.01,.05],b)); self.assertFalse(eligible(m,c,[.2,.65,.2],[0,.05],b))
        b['B2']['mcc']=.13
        self.assertFalse(eligible(m,c,[.2,.65,.2],[.01,.05],b))
        self.assertFalse(selection.gate_checks(m,c,[.2,.65,.2],[.01,.05],b)['mcc_vs_B2'])
    def test_manifest_mismatch(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d); (out/'preregistration.json').write_text(json.dumps({'files':{'a':'old'}}))
            with patch.object(selection,'manifest',return_value={'files':{'a':'new'}}), patch.object(selection,'prepare') as prep:
                with self.assertRaisesRegex(ValueError,'Frozen manifest mismatch'): selection.run(Path('unused'),out)
                prep.assert_not_called(); self.assertFalse((out/'started.marker').exists())
    def test_no_rerun(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d); (out/'preregistration.json').write_text('{}'); (out/'started.marker').write_text('preserve')
            with patch.object(selection,'manifest',return_value={}), patch.object(selection,'prepare') as prep:
                with self.assertRaisesRegex(ValueError,'not pristine'): selection.run(Path('unused'),out)
                prep.assert_not_called(); self.assertEqual((out/'started.marker').read_text(),'preserve')
    def test_candidates(self):
        from threadpoolctl import threadpool_limits
        rng=np.random.default_rng(42); x=pd.DataFrame(rng.normal(size=(330,3))); y=pd.Series(np.tile([-1,0,1],110))
        with threadpool_limits(limits=1): out=predict(x,y,x.iloc[:20])
        self.assertEqual(set(out),{'C1','C2','C3','C4','C5'})
        for p,q in out.values(): self.assertEqual(q.shape,(20,3)); np.testing.assert_allclose(q.sum(axis=1),1)
    def test_bootstrap(self):
        ix=pd.date_range('2025-07-01',periods=336,freq='h',tz='UTC'); y=np.tile([-1,0,1],112); f=pd.DataFrame({'target':y,'C1':0,'C2':y},index=ix)
        self.assertEqual(intervals(f,'C2',10),[1.,1.])
    def test_reserved(self):
        ix=pd.date_range('2025-12-20',periods=400,freq='h',tz='UTC'); p=100+np.arange(len(ix))*.01
        raw=pd.DataFrame({'open_time':ix.as_unit('ms').asi8,'open':p,'high':p+1,'low':p-1,'close':p,'volume':1.})
        f,y,tr,te=prepare(raw); self.assertTrue((f.index<pd.Timestamp('2026-01-01',tz='UTC')).all()); self.assertFalse(te.iloc[-4:].any())
