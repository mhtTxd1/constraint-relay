"""Create anonymous configuration exercises or audit their exact answers.

    python -IB evaluation/blind08/config_tasks.py --out .cache/config-tasks
    python -IB evaluation/blind08/config_tasks.py
"""
import argparse
from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import random
import subprocess
import sys
from tempfile import TemporaryDirectory

SCRIPT = Path(__file__).resolve()
sys.path.insert(0, str(SCRIPT.parent))
from replay import PREVIOUS, dump, package_snapshot, size

HERE = SCRIPT.parent / "config"
ARMS = ("summary", "recent3600", "previous3600", "default3600",
        "recent1600", "previous1600", "default1600", "compact1600")
KINDS = ("control", "omission", "stale")


def unique(fields):
    obj = dict(fields)
    if len(fields) != len(obj):
        raise ValueError("Duplicate key")
    return obj


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def load():
    cases = []
    protocol = (HERE / "protocol.md").read_text("utf8")
    for stem in ("apply-x", "apply-y"):
        path = HERE / (stem + ".json")
        digest = sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        if not any(s.startswith("| " + path.name + " |") and digest in s for s in protocol.splitlines()):
            raise ValueError("Unexpected digest for " + path.name)
        items = read(path)
        if len(items) != 12 or Counter(c["kind"] for c in items) != {k: 4 for k in KINDS}:
            raise ValueError("Unexpected mix of summaries")
        for c in items:
            if not (isinstance(c["messages"], list) and c["messages"] and c["last"] and c["summary"]
                    and len(c["initial"]) == 5 and c["initial"].keys() == c["expected"].keys()
                    and all(type(v) in (int, str, bool) for k in ("initial", "expected") for v in c[k].values())):
                raise ValueError("Invalid task " + c["id"])
            cases.append(c)
    if len({c["id"] for c in cases}) != len(cases):
        raise ValueError("Duplicate task")
    return cases


def recent(messages, budget):
    from constraint_relay.brief import HEADER
    from constraint_relay.engine import safe_json
    remaining = budget - size(HEADER)
    suffix = []
    for turn in range(len(messages), 0, -1):
        row = "\n" + safe_json(dict(turn=turn, quote=messages[turn-1]))
        remaining -= size(row)
        if remaining < 0:
            break
        suffix.append(row)
    return HEADER + "".join(reversed(suffix)) if suffix else ""


def packets(cases, old):
    sys.path.insert(0, str(Path.cwd()))
    from constraint_relay import adaptive
    from constraint_relay.engine import Ledger
    by_id = {}
    with TemporaryDirectory() as tmp, closing(Ledger(Path(tmp) / "db")) as db:
        db.db.execute("PRAGMA synchronous=NORMAL")
        for c in cases:
            row = by_id[c["id"]] = {}
            for arm in ARMS:
                if old != arm.startswith("previous"):
                    continue
                if arm == "summary":
                    row[arm] = ""
                    continue
                budget = int(arm[-4:])
                if arm.startswith("recent"):
                    row[arm] = recent(c["messages"], budget)
                    continue
                key = Path(tmp) / arm, "codex", c["id"]
                if arm.startswith("compact"):
                    adaptive.update(db, *key, "assist", value="host")
                    adaptive.update(db, *key, "quotes", value="compact")
                for n, msg in enumerate(c["messages"], 1):
                    db.record(*key, msg, str(n))
                pack = db.pack(*key, budget=budget, event="compact", include_turn_only=False)
                if size(pack.text) != pack.byte_count or pack.byte_count > budget + 512 * arm.startswith("compact"):
                    raise ValueError("Packet over budget")
                row[arm] = pack.text
    return by_id


def run(rev, cases, old):
    with package_snapshot(rev) as folder:
        cmd = [sys.executable, "-IBS", "-X", "utf8", str(SCRIPT), "--previous" if old else "--candidate"]
        data = [dict(id=c["id"], messages=c["messages"]) for c in cases]
        return json.loads(subprocess.check_output(cmd, cwd=folder, input=json.dumps(data).encode()))


def fingerprint(value):
    data = json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode()
    return sha256(data).hexdigest()


def batches(rev, cases):
    old, new = run(PREVIOUS, cases, True), run(rev, cases, False)
    ordered = cases.copy()
    random.Random(8432).shuffle(ordered)
    key, sheets = {}, {}
    for reader in range(len(ARMS)):
        order = list(enumerate(ordered))
        random.Random(8532 + reader).shuffle(order)
        name = str(reader + 1)
        sheet, records = [], []
        for n, (pos, case) in enumerate(order, 1):
            arm, trial = ARMS[(pos + reader) % len(ARMS)], case["id"]
            source = (old if arm.startswith("previous") else new)[trial][arm]
            item = dict(item=n, initial=case["initial"], summary=case["summary"],
                        evidence=source, last=case["last"])
            sheet.append(item)
            records.append(dict(item=n, id=trial, arm=arm, bytes=size(source), sha256=fingerprint(item)))
        sheets[name], key[name] = sheet, records
    return dict(revision=rev, previous=PREVIOUS, readers=key), sheets


def exact(left, right):
    return type(left) is type(right) and left == right


def score(report, cases, answers):
    by_id = {c["id"]: c for c in cases}
    table = {arm: {k: Counter() for k in ("all", *KINDS)} for arm in ARMS}
    points = {arm: {} for arm in ARMS}
    for name, entries in report["readers"].items():
        rows = read(answers / f"reader-{name}.json")
        if (len(rows) != len(cases) or any(not isinstance(r, list) or len(r) != 2 or type(r[0]) is not int
                                          or not isinstance(r[1], dict) for r in rows)
                or sorted(r[0] for r in rows) != list(range(1, len(cases) + 1))):
            raise ValueError(f"Bad answer sheet {name}")
        submitted = dict(rows)
        for entry in entries:
            trial, arm = entry["id"], entry["arm"]
            if trial in points[arm]:
                raise ValueError("Repeated condition")
            case, obj = by_id[trial], submitted[entry["item"]]
            wanted, initial = case["expected"], case["initial"]
            correct = {k for k, v in wanted.items() if exact(obj.get(k), v)}
            unchanged = {k for k, v in wanted.items() if exact(initial[k], v)}
            ok = int(correct == wanted.keys() and obj.keys() == wanted.keys())
            points[arm][trial] = ok
            for group in ("all", case["kind"]):
                table[arm][group].update(tasks=1, strict=ok, fields=len(wanted), correct=len(correct),
                                         preserved=len(unchanged), collateral=len(unchanged - correct),
                                         extra_keys=len(obj.keys() - wanted.keys()), bytes=entry["bytes"])
    if any(set(values) != by_id.keys() for values in points.values()):
        raise ValueError("Missing condition")
    paired = {}
    for main, other in (("default3600", "summary"), ("default3600", "recent3600"),
                        ("default3600", "previous3600"), ("default1600", "recent1600"),
                        ("default1600", "previous1600"), ("compact1600", "default1600")):
        a, b = points[main], points[other]
        paired[main + "_vs_" + other] = dict(
            gained=[i for i in by_id if a[i] > b[i]], lost=[i for i in by_id if a[i] < b[i]])
    return dict(revision=report["revision"], totals=table, paired=paired, strict=points)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, help="New folder for rebuilt anonymous tasks and manifest")
    ap.add_argument("--save", type=Path, help="Recompute scores and save to a new file")
    ap.add_argument("--answers", type=Path, default=HERE / "answers")
    args = ap.parse_args()
    rev = (HERE.parent / "repeat" / "candidate.txt").read_text("ascii").strip()
    cases = load()
    report, inputs = batches(rev, cases)
    if args.out:
        args.out.mkdir(parents=True, exist_ok=False)
        for name, sheet in inputs.items():
            dump(args.out / f"reader-{name}.json", sheet)
        dump(args.out / "manifest.json", report)
        return
    if report != read(HERE / "manifest.json"):
        raise ValueError("Archived configuration inputs have changed")
    scores = score(report, cases, args.answers)
    if args.save:
        dump(args.save, scores)
    elif scores != read(HERE / "scores.json"):
        raise ValueError("Archived configuration scores have changed")
    for k, row in scores["totals"].items():
        print(k, dict(row["all"]), *(row[group]["strict"] for group in KINDS))
    for k, row in scores["paired"].items():
        print(k, len(row["gained"]), len(row["lost"]))


if __name__ == "__main__":
    if sys.argv[1:] in (["--previous"], ["--candidate"]):
        print(json.dumps(packets(json.load(sys.stdin.buffer), sys.argv[1] == "--previous")))
    else:
        main()
