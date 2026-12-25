"""Alternate cold Codex runner processes, using synthetic data and temporary homes.

    python -B evaluation/paired_hooks.py --repeats 7

Each hook gets a fresh interpreter. Warm the OS file cache once in both arms.
Durability is relaxed for disposable data generation only, never for a hook.
"""
from argparse import ArgumentParser
import json
from pathlib import Path
import platform
import sqlite3
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from context_holdout import snapshot, V06

SEED = """
import sys
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
from constraint_relay.engine import Ledger
home=Path.cwd()/'state'
db=Ledger(home)
try:
    db.db.execute('PRAGMA synchronous=OFF')
    for n in range(int(sys.argv[1])):
        prompt=('Never push.',f'Fix the parser for module_{n}.',f'Add a test for handler {n}.',
                'Continue.',f'Check error handling in src/core_{n}.py.')[n%5]
        db.record(Path.cwd(),'codex','bench',prompt,str(n),str(n))
finally:
    db.close()
"""
PY = [sys.executable, "-I", "-B", "-X", "utf8"]


def measure(root, size, repeats):
    targets = ["v06", "current"]
    for name in targets:
        work = root / name
        work.mkdir(parents=True)
        snapshot(name, work)
        subprocess.run([*PY, "-c", SEED, str(size)], cwd=work, check=True, timeout=180)
    result = {}
    for event in ("SessionStart", "UserPromptSubmit"):
        values = {name: [] for name in targets}
        for n in range(repeats + 1):
            for name in (targets if n % 2 else reversed(targets)):
                work = root / name
                runner = work / "constraint_relay" / "runner.py"
                args = [*PY, str(runner), "--home", str(work / "state"), "hook",
                        "--agent", "codex", "--event", event]
                payload = dict(cwd=str(work), session_id="bench")
                if event == "SessionStart":
                    payload["source"] = "resume"
                else:
                    payload.update(turn_id=str(size + n), prompt=f"Inspect module_{size + n}.")
                message = json.dumps(payload).encode()
                start = perf_counter()
                child = subprocess.run(args, cwd=work, input=message, capture_output=True,
                                       check=True, timeout=30)
                elapsed = (perf_counter() - start) * 1000
                if child.stderr or (event == "UserPromptSubmit" and child.stdout):
                    raise RuntimeError("Unexpected hook output")
                if event == "SessionStart":
                    body = json.loads(child.stdout)["hookSpecificOutput"]["additionalContext"]
                    if "Never push." not in body or len(body.encode()) > 3600:
                        raise RuntimeError("Missing guard or over budget")
                if n:
                    values[name].append(round(elapsed, 2))
        result[event] = {k: dict(median_ms=round(median(v), 2), samples_ms=v) for k, v in values.items()}
    return result


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=7)
    args = parser.parse_args()
    if not 1 <= args.repeats <= 50:
        parser.error("Use 1..50 repeats")
    with TemporaryDirectory() as tmp:
        data = {n: measure(Path(tmp) / str(n), n, args.repeats) for n in (1000, 10000)}
    print(json.dumps(dict(os=platform.system(), python=platform.python_version(),
                          sqlite=sqlite3.sqlite_version, baseline=V06, samples=data), indent=2))
