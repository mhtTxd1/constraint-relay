from __future__ import annotations
import argparse
import json
from pathlib import Path

from .engine import Ledger, storage_home
from .hooks import hook_main
from .installer import apply, plan


def main():
    parser=argparse.ArgumentParser(description='Constraint Relay: source-backed constraint recovery for coding-agent sessions')
    parser.add_argument('--home',type=Path,default=None)
    sub=parser.add_subparsers(dest='cmd',required=True)
    hook=sub.add_parser('hook');hook.add_argument('--agent',choices=('codex','claude'),required=True);hook.add_argument('--event',required=True);hook.add_argument('--budget',type=int,default=3600);hook.add_argument('--managed-hook')
    for name in ('recall','status','forget','pack'):
        p=sub.add_parser(name);p.add_argument('--project',required=True);p.add_argument('--agent',choices=('codex','claude'),required=True);p.add_argument('--session',required=True)
        if name=='recall':p.add_argument('--query',default='');p.add_argument('--limit',type=int,default=12000)
        if name=='pack':p.add_argument('--budget',type=int,default=3600)
    for name in ('install','uninstall'):
        p=sub.add_parser(name);p.add_argument('--project',type=Path,default=Path.cwd());p.add_argument('--agent',choices=('codex','claude'),required=True);p.add_argument('--budget',type=int,default=3600);p.add_argument('--dry-run',action='store_true')
    args=parser.parse_args()
    if args.cmd=='hook':return hook_main(args.agent,args.event,args.home,args.budget)
    home=args.home or storage_home()
    if args.cmd in ('install','uninstall'):
        if not 900<=args.budget<=32768:parser.error('budget must be 900..32768 bytes')
        if args.dry_run:
            target,data,changed=plan(args.project,args.agent,home,args.budget,args.cmd=='uninstall');output={'config':str(target.resolve()),'changed':changed,'proposed':data,'applied':False}
        else:output=apply(args.project,args.agent,home,args.budget,args.cmd=='uninstall')
    else:
        ledger=Ledger(home)
        try:
            if args.cmd=='recall':output=ledger.recall(args.project,args.agent,args.session,args.query,args.limit)
            elif args.cmd=='status':output=ledger.status(args.project,args.agent,args.session)
            elif args.cmd=='forget':output=ledger.forget(args.project,args.agent,args.session)
            else:
                pack=ledger.pack(args.project,args.agent,args.session,args.budget);output={'text':pack.text,'coverage':pack.coverage,'bytes':pack.byte_count}
        finally:ledger.close()
    print(json.dumps(output,ensure_ascii=False,indent=2));return 0
