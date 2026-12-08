import unittest
import numpy as np
from evaluate_scientific import metrics
from inter_rater_agreement import kappa
from baselines import classical_scores
import pandas as pd
class PilotTests(unittest.TestCase):
    def test_metrics(self): self.assertEqual(metrics([1,0,1,0],[1,1,0,0])['f1'],.5)
    def test_kappa(self): self.assertEqual(kappa([0,1,-1],[0,1,-1]),1)
    def test_causal(self):
        x=pd.DataFrame({'a':np.arange(800,dtype=float)}); a=classical_scores(x); x.iloc[799]=100000; b=classical_scores(x); pd.testing.assert_series_equal(a.iloc[:-1],b.iloc[:-1])
