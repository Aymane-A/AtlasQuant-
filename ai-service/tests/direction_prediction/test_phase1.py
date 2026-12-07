import unittest
import numpy as np
import pandas as pd
from src.direction_prediction.data import hourly_frame
from src.direction_prediction.features import build_features
from src.direction_prediction.labels import build_labels

class Tests(unittest.TestCase):
    def setUp(self):
        t=pd.date_range('2024-01-01',periods=400,freq='h',tz='UTC')
        p=100*np.exp(np.arange(400)*.001)
        self.raw=pd.DataFrame(dict(open_time=t.astype('datetime64[ms, UTC]').asi8,open=p,high=p*1.01,low=p*.99,close=p,volume=10.))
        self.x=hourly_frame(self.raw)
    def test_causal_features(self):
        a=build_features(self.x); b=build_features(self.x.iloc[:250]); pd.testing.assert_frame_equal(a.iloc[:250],b)
    def test_causal_threshold(self):
        a=build_labels(self.x); b=build_labels(self.x.iloc[:250]); pd.testing.assert_series_equal(a.threshold.iloc[:250],b.threshold)
    def test_future_label(self):
        y=build_labels(self.x); self.assertEqual(y.target.iloc[200],1); self.assertTrue(y.target.iloc[-4:].isna().all())
    def test_gap(self):
        x=hourly_frame(self.raw.drop(index=200)); self.assertTrue(pd.isna(x.close.iloc[200])); self.assertTrue(build_labels(x).target.iloc[196:201].isna().all()); self.assertTrue(pd.isna(build_features(x).ret_4.iloc[202]))
    def test_duplicate(self):
        with self.assertRaises(ValueError): hourly_frame(pd.concat([self.raw,self.raw.iloc[-1:]]))
