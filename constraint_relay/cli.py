from __future__ import annotations

import argparse
import sqlite3
import sys
from contextlib import closing
import json
from pathlib import Path

from .engine import Ledger, DEFAULT_BUDGET, storage_home
from .hooks import hook_main
from .hosts import HOSTS, PACKAGED, PROJECT_CONFIGS
from .installer import apply, plan, bundle


def main():
    parser = argparse.ArgumentParser(description="Recover user goals after coding-agent compaction")
    parser.add_argument("--home", type=Path, default=None)
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("hook", "recall", "status", "forget", "pack", "page", "install", "uninstall",
                 "dashboard", "bundle", "doctor", "setup", "prepare"):
        p = sub.add_parser(name)
        scoped = name in ("recall", "status", "forget", "pack", "page")
        if name != "bundle":
            agents = PACKAGED if name == "prepare" else PROJECT_CONFIGS if name in ("install", "uninstall") else HOSTS
            p.add_argument("--agent", choices=agents, default=None if name == "prepare" else "codex",
                           required=name not in ("dashboard", "setup"))
        if name != "hook":
            p.add_argument("--project", type=Path, default=None if name == "setup" else Path.cwd(), required=scoped)
        if scoped:
            p.add_argument("--session", required=True)
        if name not in ("recall", "status", "forget"):
            p.add_argument("--budget", type=int, default=DEFAULT_BUDGET)
        if name == "hook":
            p.add_argument("--event", required=True)
            p.add_argument("--managed-hook")
            p.add_argument("--only-project")
        if name == "dashboard":
            p.add_argument("--demo", action="store_true", help="Temporary examples, separate from real data")
            p.add_argument("--port", type=int, default=0)
            p.add_argument("--no-open", action="store_true")
        if name == "bundle":
            p.add_argument("--output", type=Path, required=True, help="New local marketplace folder")
        if name == "recall":
            p.add_argument("--query", default="")
            p.add_argument("--limit", type=int, default=12000)
            p.add_argument("--turn", type=int)
        if name == "page":
            p.add_argument("--cursor", type=int, default=0)
            p.add_argument("--revision")
        if name in ("install", "uninstall"):
            p.add_argument("--dry-run", action="store_true")

    args = parser.parse_args()
    if args.cmd == "hook":
        return hook_main(args.agent, args.event, args.home, args.budget, args.only_project)
    if not 900 <= getattr(args, "budget", DEFAULT_BUDGET) <= 32768:
        parser.error("budget must be 900..32768 bytes")
    home = args.home or storage_home()
    if args.cmd == "setup":
        from .setup import run
        return run(args, home)
    if args.cmd == "dashboard":
        from .dashboard import run
        return run(args, home)
    try:
        if args.cmd == "doctor":
            from .diagnostics import check
            output = check(args.project, home, args.agent, args.budget)
        elif args.cmd == "prepare":
            from .integrations import prepare
            output = prepare(args.project, home, args.agent, args.budget)
        elif args.cmd == "bundle":
            output = bundle(args.output, args.project, home, args.budget)
        elif args.cmd in ("install", "uninstall"):
            params = (args.project, args.agent, home, args.budget, args.cmd == "uninstall")
            if args.dry_run:
                target, data, changed = plan(*params)
                output = dict(config=str(target.resolve()), changed=changed, proposed=data, applied=False)
            else:
                output = apply(*params)
        else:
            key = (args.project, args.agent, args.session)
            with closing(Ledger(home)) as ledger:
                if args.cmd == "recall":
                    output = ledger.recall(*key, args.query, args.limit, args.turn)
                elif args.cmd == "status":
                    output = ledger.status(*key)
                elif args.cmd == "forget":
                    output = ledger.forget(*key)
                elif args.cmd == "page":
                    output = ledger.page(*key, args.cursor, args.revision, args.budget)
                else:
                    pack = ledger.preview(*key, args.budget).pack
                    output = dict(text=pack.text, coverage=pack.coverage, bytes=pack.byte_count)
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.error(str(exc))
    # Windows' redirected stdout can use a legacy code page. The structured
    # CLI output has the same UTF-8 contract as the installed hook.
    document = json.dumps(output, ensure_ascii=False, indent=2) + "\n"
    if hasattr(sys.stdout, "buffer"):
        sys.stdout.buffer.write(document.encode("utf-8"))
    else:
        sys.stdout.write(document)
    return 0
