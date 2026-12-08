import unittest
import pandas as pd
from anomaly_diagnostics_v1 import drift,rates
class Tests(unittest.TestCase):
    def test_identical(self):
        x=pd.Series(range(100)); self.assertAlmostEqual(drift(x,x)['psi'],0); self.assertEqual(drift(x,x)['ks'],0)
    def test_empty(self): self.assertEqual(drift(pd.Series([],dtype=float),pd.Series([1]))['status'],'insufficient_data')
    def test_rates(self):
        t=pd.DataFrame({c:['Normal','Extreme','Unscored'] for c in ['severity','robust_severity','iforest_severity']}); self.assertEqual(rates(t)['severity']['alert_rate'],.5)
if __name__=='__main__': unittest.main()
