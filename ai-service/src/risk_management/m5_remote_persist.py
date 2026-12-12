"""CI-only append-only Git ledger persistence. Never force push."""
import subprocess, sys, json, re
from pathlib import Path
from datetime import datetime, timezone, timedelta

def git(root,*args):
 return subprocess.check_output(['git','-C',str(root),*args],text=True).strip()
def validate(root):
 changes=git(root,'status','--porcelain=v1','--untracked-files=all').splitlines()
 paths=[]
 for line in changes:
  if not line.startswith('?? '): raise RuntimeError('Existing ledger changed: '+line)
  p=line[3:]
  if not re.fullmatch(r'(forecasts|settlements|selections)/\d{4}-\d{2}-\d{2}\.json',p): raise RuntimeError('Unexpected file '+p)
  obj=json.loads((root/p).read_text());
  if not isinstance(obj,dict): raise RuntimeError('Invalid record')
  paths.append(p)
 return paths

def main():
 import os
 if os.environ.get('GITHUB_ACTIONS')!='true' or os.environ.get('M5_SHADOW_APPROVED')!='7bd599077245623fd49425e0f14c20cefa92bbf21d4fb1226dd906fcc63bf2c4': raise RuntimeError('CI approval required')
 root=Path(sys.argv[1]); paths=validate(root)
 if not paths:return
 if git(root,'branch','--show-current')!='m5-shadow-log': raise RuntimeError('Wrong branch')
 git(root,'config','user.name','atlasquant-m5[bot]');git(root,'config','user.email','atlasquant-m5@users.noreply.github.com')
 git(root,'add','--',*paths);git(root,'commit','-m','M5 append-only shadow records');git(root,'push','origin','HEAD:refs/heads/m5-shadow-log')
if __name__=='__main__':main()
