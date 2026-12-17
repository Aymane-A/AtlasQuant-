import tempfile, unittest
from pathlib import Path
import numpy as np
import pandas as pd
from src.risk_management import m5_shadow_runtime as r
class Tests(unittest.TestCase):
    def test_runtime_lock(self):
        cfg = r.verify()
        self.assertIsInstance(cfg, dict)
    def test_ledger(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); r.append(p,'forecasts','2026-12-13',{'a':1})
            with self.assertRaises(FileExistsError): r.append(p,'forecasts','2026-12-13',{'a':2})
            self.assertEqual(r.read(p/'forecasts/2026-12-13.json'),{'a':1})
    def test_grid_and_target(self):
        t=pd.Timestamp('2026-01-01',tz='UTC'); end=t+pd.Timedelta(hours=25)
        a=np.arange(25)*r.H+int(t.timestamp()*1000)
        raw=pd.DataFrame(dict(open_time=a,close_time=a+r.H-1,open=100.,high=102.,low=98.,close=100.,volume=1.))
        raw.loc[24,'close']=99.
        x=r.frame(raw,t,end); self.assertAlmostEqual(r.f.target(x).iloc[0],.01)
        self.assertTrue(np.isnan(r.f.target(r.frame(raw.drop(index=12),t,end)).iloc[0]))
        with self.assertRaises(RuntimeError): r.frame(pd.concat([raw,raw]),t,end)
    def test_baselines(self): self.assertEqual(len(r.b.tests()),8)
    def test_semester(self): self.assertEqual(str(r.semester(pd.Timestamp('2026-12-13',tz='UTC')).date()),'2026-07-01')
if __name__=='__main__': unittest.main()
