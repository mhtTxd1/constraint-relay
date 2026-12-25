"""Run python -B evaluation/hook_latency.py [repetitions] [--repeat-stop]."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import platform
import sqlite3
from statistics import median
import subprocess
import sys
import tempfile
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from constraint_relay.engine import Ledger
from constraint_relay.hooks import handle


def measure(home, repeats, repeat_stop):
    key = (home, "codex", "bench")
    base = {"cwd": home, "session_id": key[2]}
    runner = [sys.executable, "-I", "-B", str(ROOT / "constraint_relay" / "runner.py"),
              "--home", home, "hook", "--agent", "codex", "--event"]
    turns = receipts = 0
    for size in (100, 1000, 10000):
        with closing(Ledger(home)) as ledger:
            for i in range(turns, size):
                rule = "Never push." if not i or repeat_stop else "Keep the API stable."
                text = (rule, f"Fix the parser for module_{i}.",
                        f"Add a test for handler {i}.", "Continue.",
                        f"Check error handling in src/core_{i}.py.")[i % 5]
                ledger.record(*key, text, str(i), str(i))
        turns = size
        for event in ("SessionStart", "UserPromptSubmit"):
            restore = event == "SessionStart"
            context = ""
            times = {}
            for mode in ("handle", "runner"):
                samples = []
                for _ in range(repeats):
                    payload = dict(base, source="resume") if restore else dict(
                        base, turn_id=str(turns), prompt=f"Inspect module_{turns}.")
                    start = perf_counter()
                    if mode == "handle":
                        result = handle("codex", event, payload, home)
                    else:
                        child = subprocess.run(runner + [event], cwd=home, check=True,
                                               input=json.dumps(payload).encode(), capture_output=True)
                        if child.stderr:
                            raise RuntimeError(child.stderr.decode(errors="replace"))
                        if not restore and child.stdout:
                            raise RuntimeError("Unexpected output on quiet submit")
                        result = json.loads(child.stdout or b"{}")
                    samples.append(1000 * (perf_counter() - start))
                    if restore:
                        text = result["hookSpecificOutput"]["additionalContext"]
                        assert "Never push." in text and (not context or context == text)
                        context = text
                        receipts += 1
                    else:
                        assert result == {}
                        turns += 1
                times[mode] = round(median(samples), 2)
            print(size, event, times, len(context.encode()), "context bytes", flush=True)
        with closing(Ledger(home)) as ledger:
            assert ledger.status(*key)["sources"] == turns
            assert ledger.db.execute("SELECT count(*) FROM deliveries").fetchone()[0] == receipts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repeats", type=int, nargs="?", default=5)
    parser.add_argument("--repeat-stop", action="store_true", help="Repeat a prohibition every fifth turn.")
    args = parser.parse_args()
    if not 1 <= args.repeats <= 50:
        parser.error("Use 1 to 50 repetitions.")
    print(platform.system(), platform.python_version(), sqlite3.sqlite_version, args, "median ms")
    with tempfile.TemporaryDirectory() as folder:
        measure(folder, args.repeats, args.repeat_stop)
