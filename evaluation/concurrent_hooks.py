"""Replay concurrent normalized hooks against an extracted Windows executable.

Use only a trusted executable. No host process, network provider or user ledger
is required. All projects share one temporary root for this test.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from constraint_relay.engine import Ledger, project_key
from constraint_relay.projection import canonical

HOSTS = ("codex", "claude", "gemini", "workbuddy", "deepseek", "doubao")
SESSION = "same-host-session"
PRIVATE = "VIOLET-TEST"
LIMIT = 1150


def prompt(turn, marker):
    if turn <= 5:
        return (f"Never publish the {marker} folder.", f"The draft badge has a {PRIVATE} border.",
                "Do not quote turn 2.", "整理两种语言的用户指南。", "先保留现成的测试用例。")[turn-1]
    return (f"Probed build {turn} again, {40+turn} ms.", f"继续检查预览 第{turn}页。",
            f"Step {turn} build pages fit on screen.", f"现在看第 {turn} 个示例的间距。",
            f"The preview has {turn} cards.")[turn % 5]


def isolated(folder):
    home = folder / "simulated"
    home.mkdir()
    env = {k: v for k, v in os.environ.items() if k.upper() in (
        "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "PATH", "SYSTEMDRIVE",
        "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS", "PROGRAMFILES", "PROGRAMFILES(X86)")}
    env.update(TEMP=str(folder), TMP=str(folder), HOME=str(home), USERPROFILE=str(home),
               LOCALAPPDATA=str(home / "local"), APPDATA=str(home / "roaming"),
               PYTHONUTF8="1", CONSTRAINT_RELAY_HOME=str(folder / "shared data"), PYTHONNOUSERSITE="1")
    return env


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def exercise(args, root):
    env = isolated(root)
    home = root / "shared data"
    projects = [root / f"示例 {i}" for i in range(2)]
    for project in projects:
        project.mkdir()
    markers = {(i, agent): f"SCOPE-{i}-{agent.upper()}-MAIN" for agent in HOSTS for i in range(2)}

    def session(scope):
        i, agent = scope
        project, marker = projects[i], markers[scope]
        assisted = i == 1 and agent != "doubao"
        calls = {}
        retries = quiet = restores = saved = 0

        def call(action, *flags, fields=None):
            cmd = [str(args.exe), "--home", str(home), action, "--agent", agent, *flags]
            data = json.dumps(fields, ensure_ascii=False).encode() if fields else None
            start = perf_counter()
            result = subprocess.run(cmd, cwd=project, env=env, input=data, capture_output=True,
                                    timeout=20, check=True, creationflags=subprocess.CREATE_NO_WINDOW)
            require(not result.stderr, f"Unexpected error output in {action} for {marker}")
            out = json.loads(result.stdout) if result.stdout.strip() else {}
            kind = "handoff" if "hookSpecificOutput" in out else action
            calls.setdefault(kind, []).append((perf_counter()-start)*1000)
            return out

        def hook(event, **fields):
            payload = dict(cwd=str(project), session_id=SESSION, hook_event_name=event, **fields)
            out = call("hook", "--event", event, "--budget", str(LIMIT), fields=payload)
            return out.get("hookSpecificOutput", {}).get("additionalContext", "")

        if assisted:
            call("preferences", "--project", ".", "--assist", "host")
            call("preferences", "--project", ".", "--quotes", "compact")
        submit = "BeforeAgent" if agent == "gemini" else "UserPromptSubmit"
        for n in range(1, args.turns+1):
            checkpoint = agent != "doubao" and (n % args.period == 0 or n == args.turns)
            if checkpoint and agent == "gemini":
                require(not hook("PreCompress", event_id=f"compress-{n}", trigger="manual"), "PreCompress output")
            payload = dict(prompt=prompt(n, marker), turn_id=f"turn-{n}", event_id=f"event-{n}")
            if agent == "workbuddy":
                payload["generation_id"] = payload.pop("event_id")
            if agent == "doubao":
                payload["agent_type"] = "main_agent"
            text = hook(submit, **payload)
            if not (checkpoint and agent == "gemini"):
                require(not text, f"Unexpected supplement at {marker} turn {n}")
                quiet += 1
            if n == 3 or n % 17 == 0:
                retries += 1
                require(not hook(submit, **payload), f"Retry echoed at {marker} turn {n}")
            if checkpoint:
                if agent != "gemini":
                    text = hook("SessionStart", source="compact", event_id=f"compact-{n}")
                check_text(text, marker)
                require(len(text.encode()) <= LIMIT + (512 if assisted else 0), "Over budget")
                saved += len(canonical(text).encode()) - len(text.encode())
                restores += 1
        row = call("status", "--project", ".", "--session", SESSION)
        require(row["sources"] == args.turns, f"Incorrect capture count in {marker}")
        return dict(rows=args.turns, retries=retries, quiet=quiet, restores=restores, saved_bytes=saved), calls

    def check_text(text, marker):
        wire = canonical(text)
        require(marker in wire and all(x not in wire for x in markers.values() if x != marker),
                f"Missing or foreign scope marker in {marker}")
        require(PRIVATE not in wire and "withheld" in wire, f"Exclusion error in {marker}")

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(session, markers))
    with Ledger.inspect(home) as db:
        require(db.db.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "SQLite integrity")
        require(not db.db.execute("PRAGMA foreign_key_check").fetchall(), "Foreign keys")
        require(db.db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == len(markers), "Session count")
        for (i, agent), marker in markers.items():
            preview = db.preview(projects[i], agent, SESSION, budget=LIMIT).pack
            require(preview.coverage.get("withheld") == 1, f"Missing exclusion in {marker}")
            check_text(preview.text, marker)
            seq = db.db.execute("""SELECT COUNT(*),min(seq),max(seq)
                FROM sessions s JOIN sources t ON s.id=t.session_id WHERE s.agent=? AND s.project=?""",
                                (agent, project_key(projects[i]))).fetchone()
            require(tuple(seq) == (args.turns, 1, args.turns), f"Sequence mismatch at {marker}")
    latency = {}
    for label in sorted({key for _, calls in results for key in calls}):
        times = sorted(t for _, calls in results for t in calls.get(label, ()))
        latency[label] = dict(samples=len(times), median_ms=round(median(times), 1),
                              p95_ms=round(times[(95*len(times)-1)//100], 1))
    return dict(exe_sha256=sha256(args.exe.read_bytes()).hexdigest(), workers=args.workers, period=args.period,
                sessions=len(markers), latency=latency,
                totals={k: sum(r[k] for r, _ in results) for k in results[0][0]})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--turns", type=int, default=12)
    parser.add_argument("--period", type=int, default=6)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    if os.name != "nt":
        parser.error("Use Windows with an extracted distribution")
    if not 6 <= args.period <= args.turns <= 1500 or not 1 <= args.workers <= 6:
        parser.error("Use 6 <= period <= turns <= 1500 and 1 to 6 workers")
    args.exe = args.exe.resolve(strict=True)
    with TemporaryDirectory(prefix="Relay 交接 ") as folder:
        print(json.dumps(exercise(args, Path(folder).resolve()), indent=2))


if __name__ == "__main__":
    main()
