import argparse
import json
from pathlib import Path
from ..config import OUTPUT
from .protocol import initialize, verify
from .runner import once, monitor, clock, historical_source_check, replay
from .reports import refresh
from .storage import lock


def main():
    parser=argparse.ArgumentParser(description='Frozen 30-valid-day prospective regime observation')
    parser.add_argument('mode',choices=['init','once','commission','monitor','status','source-check','replay'])
    parser.add_argument('--root',type=Path,default=OUTPUT/'prospective_30d')
    parser.add_argument('--record',type=Path)
    args=parser.parse_args()
    if args.mode=='init':
        with lock(args.root): result=initialize(args.root,clock())
    elif args.mode in ('once','commission'):
        result=once(args.root,commissioning=args.mode=='commission')
    elif args.mode=='monitor':
        monitor(args.root); return
    elif args.mode=='source-check':
        result=historical_source_check(args.root,clock())
    elif args.mode=='replay':
        if args.record is None: parser.error('--record is required for replay')
        result=replay(args.root,args.record)
    else:
        with lock(args.root): result=refresh(args.root,verify(args.root),clock())
    print(json.dumps(result,indent=2))
    if isinstance(result,dict) and str(result.get('status','')).endswith('_error'):
        raise SystemExit(1)


if __name__=='__main__': main()
