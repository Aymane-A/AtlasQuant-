import unittest
import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits
from src.direction_policy_recovery import core
class RealFit(unittest.TestCase):
    def test_all_weights(self):
        rng=np.random.default_rng(42)
        y=pd.Series(np.repeat([-1,0,1],[120,240,140]))
        x=pd.DataFrame({'ret_4':y+rng.normal(size=len(y)), 'other':rng.normal(size=len(y))})
        with threadpool_limits(limits=1):
            for f in ('D0','D2','D4'):
                for a in ((0.,) if f=='D0' else core.ALPHAS):
                    with self.subTest(f=f,a=a):
                        q=core.fit(f,a,x,y,x.iloc[:30]); self.assertEqual(q.shape,(30,3)); np.testing.assert_allclose(q.sum(1),1)
    def test_real_nested_splits(self):
        idx=pd.date_range('2020-01-01','2025-07-01',freq='2D',tz='UTC'); rng=np.random.default_rng(43)
        t=np.resize([-1,0,0,1,0],len(idx)); x=pd.DataFrame({'ret_4':t+rng.normal(size=len(idx)), 'other':rng.normal(size=len(idx))},index=idx); y=pd.DataFrame({'target':t,'threshold':.5},index=idx)
        requests=[(f,c) for f in core.FAMILIES for c in core.configs(f)]
        with threadpool_limits(limits=1):
            a=pd.Timestamp('2023-01-01',tz='UTC')
            for l,r in [*core.inner_bounds(a),(a,a+pd.DateOffset(months=6))]:
                truth,p=core.predict_split(x,y,*core.masks(idx,l,r),requests); self.assertEqual(len(p),454); self.assertGreater(len(truth),0)
