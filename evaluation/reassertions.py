"""Does a real handoff receipt improve coverage after the user repeats a quote?

Run python -B evaluation/reassertions.py from a full checkout. Stress tests
only. The four checkpoints per conversation are deliberately correlated.
"""
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import replace
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

TARGETS = (
    "安装步骤也写一份 Linux 版。", "表头是浅灰色。", "同步轮询周期是五分钟。", "面板跟随系统主题。",
    "Write a separate example for macOS.", "The local cache ceiling is 147 MB.",
    "Cards use the current system theme.", "We support the previous two versions of the CLI.",
)
MODULES = (
    "gateway parser archive formatter editor previews calendar translations adapter palette marker "
    "clipboard toggle index tooltip browser runner offline import history parent registry search tabs "
    "shortcut icon summary tests title layouts labels files viewer menu retry timeout installer markdown "
    "sandbox comments sessions forms json fonts tabs modes settings selection progress theme bindings "
    "context windows worker background loading copy manager diagnostics footer"
).split()
GUARD = "Never publish or modify source files."


def messages(start, stop, kind):
    for i in range(start, stop):
        module = MODULES[i % len(MODULES)]
        if kind == "telemetry" and i % 4:
            yield f"Timing reading for {module} took {32+i} ms."
        elif kind == "ordinary":
            yield f"The {module} view currently uses the left column in build {i+4}."
        else:
            yield f"Write an example covering the {module} and the default {i+4} setting."


def paired(db, key, budget):
    from constraint_relay.adaptive import profile
    from constraint_relay.brief import render
    from constraint_relay.engine import project_key, safe_json

    sid = db.session(*key)
    prefs = profile(db.db, project_key(key[0]), key[1], sid)
    sources, rows = db._history(sid, False, None)
    assert len(prefs.windows) == 1 and not prefs.votes
    for trial in (replace(prefs, windows=()), prefs):
        packet = render(sources, [dict(r) for r in rows], budget, safe_json, prefs=trial).pack
        assert packet.byte_count == len(packet.text.encode()) <= budget
        # Use the text the agent receives. A match in the ledger alone earns no credit.
        items = [json.loads(line) for line in packet.text.splitlines() if line.startswith("{")]
        for item in items:
            assert item["quote"] in sources[item["turn"] - 1]["body"]
        yield {(item["turn"], item["quote"]) for item in items}


def measure(db, key, target, reminder, kind, budget, counts):
    inputs = ["Prepare a migration guide.", GUARD, target, *messages(0, 58, kind),
              "Check the table of contents."]
    for text in inputs:
        db.record(*key, text)
    first = db.pack(*key, event="compact", budget=budget)
    counts["sessions"] += 1
    if any(n == 3 for n, _, _ in first.coverage["spans"]):
        counts["already_in_first"] += 1
        return
    assert target not in first.text
    counts["first_omitted"] += 1
    db.record(*key, reminder)
    repeated = len(inputs) + 1, reminder
    evidence = {(3, target), repeated}
    previous = 0
    for step in (0, 6, 20, 58):
        for text in messages(58 + previous, 58 + step, kind):
            db.record(*key, text)
        previous = step
        base, adapted = paired(db, key, budget)
        counts["comparisons"] += 1
        counts["covered_without_receipt"] += bool(base & evidence)
        counts["covered_with_receipt"] += bool(adapted & evidence)
        counts["newly_covered"] += bool(adapted & evidence and not base & evidence)
        counts["lost_coverage"] += bool(base & evidence and not adapted & evidence)
        counts["extra_when_original_present"] += bool(repeated in adapted - base and (3, target) in base)
        counts["displaced_quotes"] += len(base - adapted)
        counts["missing_guard"] += (2, GUARD) not in adapted


def replay():
    from constraint_relay.engine import Ledger
    groups = defaultdict(Counter)
    with TemporaryDirectory() as folder, closing(Ledger(Path(folder) / "state")) as db:
        for index, target in enumerate(TARGETS):
            repeat = ("我说过，" if index < 4 else "As I said, ") + target
            for kind in ("ordinary", "tasks", "telemetry"):
                for budget in (900, 1800, 3600):
                    key = Path(folder), "codex", f"{index}-{kind}-{budget}"
                    measure(db, key, target, repeat, kind, budget, groups[kind])
    total = Counter()
    for group in groups.values():
        total.update(group)
    return dict(total=total, groups=groups)


def main():
    from context_holdout import snapshot
    worker = ("import json, os, runpy, sys\nsys.path.insert(0, os.getcwd())\n"
              "print(json.dumps(runpy.run_path(sys.argv[1])['replay']()))")
    results = {}
    for name in ("before_reminder_fit", "current"):
        with TemporaryDirectory() as tmp:
            snapshot(name, Path(tmp))
            output = subprocess.check_output([sys.executable, "-IBS", "-X", "utf8", "-c", worker,
                                              str(Path(__file__).resolve())], cwd=tmp)
            results[name] = json.loads(output)
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
