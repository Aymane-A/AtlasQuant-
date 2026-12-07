import unittest,datetime as dt
from anomaly_validation import inspect,ts,severity,H
class Tests(unittest.TestCase):
 def test_threshold(self): self.assertEqual(severity(2,1,2),'Extreme')
 def test_missing(self):
  s=ts('2027-01-01T00:00:00Z'); r=inspect([],s,s+2*H,s+2*H,{}); self.assertEqual(r['expected'],2); self.assertEqual(r['coverage'],0)
 def test_valid_duplicate(self):
  s=ts('2027-01-01T00:00:00Z'); m={'trained_through':'2026-09-30T23:00:00Z','robust_thresholds':{'elevated':1,'extreme':2},'iforest_thresholds':{'elevated':1,'extreme':2}}; r=dict(timestamp=str(s),recorded_at=str(s+H+dt.timedelta(minutes=20)),trained_through=m['trained_through'],status='ok',in_sample=False,robust_score=0,iforest_score=1,robust_severity='Normal',iforest_severity='Elevated',severity='Elevated'); x=inspect([r,r],s,s+H,s+2*H,m); self.assertEqual(x['valid'],1); self.assertEqual(x['p95_minutes'],20); self.assertTrue(x['errors'])
if __name__=='__main__': unittest.main()
