import unittest
import numpy as np
import pandas as pd
from src.direction_prediction.splits import folds
from src.direction_prediction.metrics import evaluate
from src.direction_prediction.bootstrap import paired
class Phase2(unittest.TestCase):
    def test_splits(self):
        ix=pd.date_range('2020-01-01','2025-07-01',freq='h',tz='UTC'); fs=list(folds(ix));self.assertEqual(len(fs),5)
        for _,tr,te in fs:self.assertLess(ix[tr][-1]+pd.Timedelta(hours=28),ix[te][0])
    def test_metrics(self):
        y=np.array([-1,0,1]);r=evaluate(y,y,np.eye(3));self.assertEqual(r['mcc'],1);self.assertEqual(r['brier'],0)
    def test_bootstrap(self):
        y=np.tile([-1,0,1],200);f=pd.DataFrame({'target':y,'C1':y,'B0':0,'fold':1},index=pd.date_range('2023-01-01',periods=len(y),freq='h',tz='UTC'));self.assertEqual(paired(f,'B0',10),[1.,1.])
