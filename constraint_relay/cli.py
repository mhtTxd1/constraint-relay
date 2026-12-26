from __future__ import annotations

import argparse
import sqlite3
import sys
from contextlib import closing
from functools import partial
import json
from pathlib import Path

from .engine import Ledger, DEFAULT_BUDGET, redact, storage_home
from .hooks import hook_main
from .hosts import HOSTS, PACKAGED, PROJECT_CONFIGS
from .path_inputs import validate_storage


def _path(value):
    # Path("") and an explicit "." otherwise become indistinguishable.
    if not value.strip():
        raise argparse.ArgumentTypeError("path cannot be empty")
    if "\0" in value:
        raise argparse.ArgumentTypeError("path cannot contain a null character")
    return Path(value)


def _previous_binding(binding):
    # A recognized old command can still have untrusted text in its path.
    item = binding.summary()
    path = item["home"]
    if not path.isprintable() or redact(path) != path:
        item["home"] = "[REDACTED]"
    return item


def _install(args, home, explicit_budget):
    from .installer import Binding, apply, review
    params = args.project, args.agent, home, args.budget, args.cmd == "uninstall"
    changes = review(*params)
    previous = changes.previous
    required = []
    if args.cmd == "install" and previous:
        # Never discover a writable state location from a project's commands.
        if args.home is None and any(old.home != home.resolve() for old in previous):
            required.append("--home")
        if not explicit_budget and any(old.budget != args.budget for old in previous):
            required.append("--budget")
    if args.dry_run:
        return dict(config=str(changes.resolved_target), changed=changes.changed,
                    proposed=changes.proposed, hook_counts=changes.hook_counts,
                    applied=False, required_options=required,
                    previous=[_previous_binding(item) for item in sorted(previous, key=repr)],
                    requested=Binding(home.resolve(), args.budget).summary() if args.cmd == "install" else None)
    if required:
        raise ValueError("Saved hook settings differ. Review install --dry-run. "
                         "Choose " + " and ".join(required) +
                         " explicitly (--home before install, --budget after). Nothing changed.")
    return apply(*params, expected=previous)


def main():
    # argparse validates metavars while registering options. Avoid importing
    # shutil for terminal width until help or an error needs rendering.
    registration_formatter = partial(argparse.HelpFormatter, width=78)
    parser = argparse.ArgumentParser(allow_abbrev=False, formatter_class=registration_formatter,
                                     description="Recover user goals after coding-agent compaction")
    parser.add_argument("--home", type=_path, default=None)
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("hook", "recall", "status", "forget", "pack", "page", "install", "uninstall",
                 "dashboard", "bundle", "doctor", "setup", "prepare", "preferences", "compare", "checkpoint", "mcp"):
        p = sub.add_parser(name, allow_abbrev=False, formatter_class=registration_formatter)
        scoped = name in ("recall", "status", "forget", "pack", "page", "compare", "checkpoint", "mcp")
        if name != "bundle":
            agents = PACKAGED if name == "prepare" else PROJECT_CONFIGS if name in ("install", "uninstall") else HOSTS
            p.add_argument("--agent", choices=agents, default=None if name == "prepare" else "codex",
                           required=name not in ("dashboard", "setup"))
        if name != "hook":
            p.add_argument("--project", type=_path, default=None if name == "setup" else Path.cwd(),
                           required=scoped or name == "preferences")
        if scoped:
            p.add_argument("--session", required=True)
        if name not in ("recall", "status", "forget", "preferences", "checkpoint"):
            p.add_argument("--budget", type=int, default=None)
        if name == "prepare":
            p.add_argument("--upgrade", action="store_true",
                           help="Back up and replace a recognized DeepSeek or Doubao package")
        if name == "hook":
            p.add_argument("--event", required=True)
            p.add_argument("--managed-hook")
            p.add_argument("--only-project")
        if name == "dashboard":
            p.add_argument("--demo", action="store_true", help="Temporary examples, separate from real data")
            p.add_argument("--port", type=int, default=0)
            p.add_argument("--no-open", action="store_true")
            p.add_argument("--manage-memory", action="store_true",
                           help="Allow explicit local handoff preferences. Does not enable editing prompts.")
        if name == "preferences":
            choices = p.add_mutually_exclusive_group()
            choices.add_argument("--mode", choices=("adaptive", "classic"))
            choices.add_argument("--assist", choices=("host", "off"),
                                 help="Set host assistance for this project and agent (off by default)")
            choices.add_argument("--quotes", choices=("standard", "compact"),
                                 help="Set the handoff quote format for this project and agent (standard by default)")
            choices.add_argument("--reset", action="store_true", help="Clear project and agent feedback only")
            choices.add_argument("--rate", choices=("more", "less", "undo"))
            p.add_argument("--session")
            p.add_argument("--turn", type=int)
        if name == "mcp":
            p.add_argument("--allow-checkpoints", action="store_true",
                           help="Also allow the connected agent to read and replace its progress note")
        if name == "checkpoint":
            options = p.add_mutually_exclusive_group()
            options.add_argument("--save", action="store_true",
                                 help="Read one JSON object with through and items from standard input")
            options.add_argument("--clear", action="store_true", help="Remove just this session's checkpoint")
        if name == "bundle":
            p.add_argument("--output", type=_path, required=True, help="New local marketplace folder")
        if name == "recall":
            p.add_argument("--query", default="")
            p.add_argument("--limit", type=int, default=12000)
            p.add_argument("--turn", type=int)
        if name == "page":
            p.add_argument("--cursor", type=int, default=0)
            p.add_argument("--revision")
        if name in ("install", "uninstall"):
            p.add_argument("--dry-run", action="store_true",
                           help="Preview Relay hooks, change counts and local paths without writing settings")
        p.formatter_class = argparse.HelpFormatter

    parser.formatter_class = argparse.HelpFormatter
    args = parser.parse_args()
    explicit_budget = getattr(args, "budget", None) is not None
    if hasattr(args, "budget") and not explicit_budget:
        args.budget = DEFAULT_BUDGET
    if args.cmd == "hook":
        return hook_main(args.agent, args.event, args.home, args.budget, args.only_project)
    if not 900 <= getattr(args, "budget", DEFAULT_BUDGET) <= 32768:
        parser.error("budget must be 900..32768 bytes")
    home = args.home or storage_home()
    if args.cmd == "setup":
        from .setup import run
        args.explicit_budget = explicit_budget
        return run(args, home)
    if args.cmd == "dashboard":
        from .dashboard import run
        return run(args, home)
    try:
        if args.cmd in ("install", "bundle"):
            validate_storage(home)
        if args.cmd == "mcp":
            from .mcp import serve
            return serve(args.project, home, args.agent, args.session, args.budget,
                         allow_checkpoints=args.allow_checkpoints)
        if args.cmd == "checkpoint":
            from . import checkpoint
            key = (args.project, home, args.agent, args.session)
            if args.save:
                raw = sys.stdin.buffer.read(16385)
                if len(raw) > 16384:
                    raise ValueError("Checkpoint too large")
                data = json.loads(raw.decode("utf-8-sig"))
                if not isinstance(data, dict) or set(data) != {"through", "items"}:
                    raise ValueError("Expected through and items")
                output = checkpoint.save(*key, data["through"], data["items"])
            else:
                output = (checkpoint.clear if args.clear else checkpoint.read)(*key)
        elif args.cmd == "compare":
            from .comparison import compare
            output = compare(args.project, home, args.agent, args.session, args.budget)
        elif args.cmd == "preferences":
            from .adaptive import update, validate_assist
            if args.rate and (not args.session or not args.turn):
                raise ValueError("Specify --session and --turn to rate an excerpt")
            if not args.rate and (args.session is not None or args.turn is not None):
                raise ValueError("--session and --turn require --rate")
            if args.assist:
                validate_assist(args.agent, args.assist)
            op = next((name for name in ("mode", "assist", "quotes", "rate", "reset") if getattr(args, name)), None)
            if op:
                with closing(Ledger(home)) as ledger:
                    output = update(ledger, args.project, args.agent, args.session, op,
                                    value=None if op == "reset" else getattr(args, op), turn=args.turn)
            else:
                with Ledger.inspect(home) as ledger:
                    output = ledger.preferences(args.project, args.agent).summary()
        elif args.cmd == "doctor":
            from .diagnostics import check
            output = check(args.project, home, args.agent, args.budget)
        elif args.cmd == "prepare":
            from .integrations import UNREVIEWED, _upgrade_path, prepare, previous_package
            snapshot = UNREVIEWED
            if args.upgrade:
                args.project, home = args.project.absolute(), home.absolute()
                if explicit_budget:
                    # Without a package review, enforce local-only paths before probing storage.
                    _upgrade_path(home)
                else:
                    snapshot = previous_package(args.project, home, args.agent)
                    args.budget = snapshot.budget if snapshot else DEFAULT_BUDGET
            validate_storage(home)
            output = prepare(args.project, home, args.agent, args.budget,
                             upgrade=args.upgrade, expected=snapshot)
            if args.upgrade:
                output["budget"] = args.budget
        elif args.cmd == "bundle":
            from .installer import bundle
            output = bundle(args.output, args.project, home, args.budget)
        elif args.cmd in ("install", "uninstall"):
            output = _install(args, home, explicit_budget)
        else:
            key = (args.project, args.agent, args.session)
            access = closing(Ledger(home)) if args.cmd == "forget" else Ledger.inspect(home)
            with access as ledger:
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
