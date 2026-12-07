import argparse,json,hashlib,sys
from pathlib import Path
from importlib.metadata import version
from .config import DATA_SHA256

def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def manifest(data):
    files=list(Path(__file__).parent.glob('*.py'))+list(Path(__file__).parent.glob('*.md'))+list(Path('tests/direction_prediction').glob('*.py'))+[Path('requirements-direction-lock.txt')]
    return {'data_sha256':digest(data),'files':{str(p.resolve().relative_to(Path.cwd().resolve())).replace('\\','/'):digest(p) for p in sorted(files)},'versions':{k:version(k) for k in ('numpy','pandas','scipy','scikit-learn')},'python':sys.version}
def main():
    p=argparse.ArgumentParser();p.add_argument('--data',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--accept-protocol',action='store_true');a=p.parse_args()
    if not a.accept_protocol: raise SystemExit('Read and accept protocol first')
    m=manifest(a.data)
    if m['data_sha256']!=DATA_SHA256: raise SystemExit('Data hash mismatch')
    a.out.mkdir(parents=True,exist_ok=False)
    (a.out/'preregistration.json').write_text(json.dumps(m,indent=2),encoding='utf-8')
    print('Frozen:',a.out)
if __name__=='__main__':main()
