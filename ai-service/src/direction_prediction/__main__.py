import argparse, hashlib, json
from pathlib import Path
from importlib.metadata import version
import pandas as pd
from .config import DATA_SHA256
from .data import hourly_frame
from .features import build_features
from .labels import build_labels

def main():
    p=argparse.ArgumentParser()
    p.add_argument('command',choices=['audit'])
    p.add_argument('--data',required=True,type=Path)
    p.add_argument('--out',required=True,type=Path)
    a=p.parse_args()
    digest=hashlib.sha256(a.data.read_bytes()).hexdigest()
    if digest!=DATA_SHA256: raise SystemExit('Dataset hash mismatch; audit stopped')
    raw=pd.read_csv(a.data); x=hourly_frame(raw)
    f=build_features(x); y=build_labels(x)
    # Only development period is summarized; no test metrics or training.
    dev=x.index < pd.Timestamp('2025-07-01',tz='UTC')
    dev &= x.index + pd.Timedelta(hours=4) < pd.Timestamp('2025-07-01',tz='UTC')
    eligible=dev & f.notna().all(axis=1) & y.target.notna()
    report={'status':'draft_data_audit_only','sha256':digest,'raw_rows':len(raw),'grid_rows':len(x),'missing_hours':len(x)-len(raw),'invalid_or_missing_rows':int(x.close.isna().sum()),'first':str(x.index[0]),'last':str(x.index[-1]),'development_eligible':int(eligible.sum()),'development_classes':{str(k):int(v) for k,v in y.target[eligible].value_counts().items()},'features':list(f.columns),'versions':{k:version(k) for k in ('numpy','pandas')}}
    a.out.mkdir(parents=True,exist_ok=False)
    (a.out/'audit.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2))
if __name__=='__main__': main()
