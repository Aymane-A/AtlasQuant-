import unittest
import numpy as np
import pandas as pd
from src.direction_policy_recovery.core import *
from src.direction_policy_recovery.__main__ import interval
class TestPolicy(unittest.TestCase):
    def test_grid(self): self.assertEqual([len(list(configs(f))) for f in FAMILIES],[1,49,4,196,4,196])
    def test_weights(self): self.assertEqual(weights(np.array([-1,0,0,1]),1),{-1:4/3,0:2/3,1:4/3})
    def test_decision(self): np.testing.assert_array_equal(decide(np.array([[.3,.4,.3],[.1,.8,.1],[.1,.5,.4]]),.3,.3),[-1,0,1])
    def test_invalid(self):
        with self.assertRaises(ValueError): decide(np.array([[.1,.1,.1]]),.3,.3)
    def test_split(self):
        a=pd.Timestamp('2023-01-01',tz='UTC'); idx=pd.date_range(a-pd.Timedelta(hours=30),periods=40,freq='h'); tr,te=masks(idx,a,a+pd.Timedelta(hours=8)); self.assertTrue((idx[tr]+pd.Timedelta(hours=28)<a).all()); self.assertEqual(te.sum(),4); self.assertEqual(len(inner_bounds(a)),3)
    def test_bootstrap(self):
        f=pd.DataFrame({'fold':1,'target':[-1,0,1]*10,'D0':[-1,0,1]*10,'D1':[-1,0,1]*10},index=pd.date_range('2023-01-01',periods=30,freq='D',tz='UTC')); self.assertEqual(interval(f,'D1',100),[0.,0.])
    def test_gates(self):
        s=stats(np.array([-1,0,1]*10),np.array([-1,0,1]*10)); self.assertTrue(all(checks(s,{'mcc':0,'macro_f1':0},{k:{'mcc':0} for k in ('B0','B1','B2','B3')}).values()))
if __name__=='__main__': unittest.main()
