import argparse
from pathlib import Path
from .config import RAW, OUTPUT


def main():
    parser = argparse.ArgumentParser(description='Isolated market-regime research')
    sub = parser.add_subparsers(dest='command',required=True)
    exp = sub.add_parser('experiment')
    exp.add_argument('--data',type=Path,default=RAW)
    exp.add_argument('--run',required=True,help='New directory name under regime_detection_artifacts')
    shadow = sub.add_parser('shadow')
    shadow.add_argument('--model',type=Path,required=True)
    shadow.add_argument('--run',required=True)
    shadow.add_argument('--loop',action='store_true')
    shadow.add_argument('--interval',type=int,default=3600)
    args = parser.parse_args()
    if args.command == 'experiment':
        from .experiment import run
        print(run(args.data,OUTPUT/args.run))
    elif args.command == 'shadow':
        from .shadow import once, monitor
        if args.loop:
            monitor(args.model,OUTPUT/args.run,args.interval)
        else:
            result = once(args.model,OUTPUT/args.run)
            print(result)
            if result['status'] == 'error':
                raise SystemExit(1)


if __name__ == '__main__':
    main()
