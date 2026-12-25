"""Create anonymous configuration exercises or audit their exact answers.

    python -IB evaluation/blind08/config_tasks.py --out .cache/config-tasks
    python -IB evaluation/blind08/config_tasks.py
    python -IB evaluation/blind08/config_tasks.py --long
    python -IB evaluation/blind08/config_tasks.py --transfer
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
LONG_ARMS = ("summary", "recent3600", "ends3600", "previous3600", "default3600", "compact3600")
TRANSFER_ARMS = ("recent3600", "ends3600", "previous3600", "frozen3600", "default3600", "compact3600")
KINDS = ("control", "omission", "stale")


def unique(fields):
    obj = dict(fields)
    if len(fields) != len(obj):
        raise ValueError("Duplicate key")
    return obj


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def load(folder, long=False):
    cases = []
    protocol = (folder / "protocol.md").read_text("utf8")
    authors = "efgh" if folder.name == "transfer" else "abcd"
    stems = ["slow-" + letter for letter in authors] if long else ("apply-x", "apply-y")
    per_kind = 2 if long else 4
    for stem in stems:
        path = folder / (stem + ".json")
        digest = sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        if not any(s.startswith("| " + path.name + " |") and digest in s for s in protocol.splitlines()):
            raise ValueError("Unexpected digest for " + path.name)
        items = read(path)
        if Counter(c["kind"] for c in items) != {k: per_kind for k in KINDS}:
            raise ValueError("Unexpected mix of summaries")
        for c in items:
            if not (isinstance(c["messages"], list) and c["messages"] and c["last"] and c["summary"]
                    and len(c["initial"]) == 5 and c["initial"].keys() == c["expected"].keys()
                    and all(type(v) in (int, str, bool) for k in ("initial", "expected") for v in c[k].values())):
                raise ValueError("Invalid task " + c["id"])
            if long and not (36 <= len(c["messages"]) <= 52 and
                              4200 <= sum(map(size, c["messages"])) <= 7800):
                raise ValueError("Unexpected history size in " + c["id"])
            cases.append(c)
    if len({c["id"] for c in cases}) != len(cases):
        raise ValueError("Duplicate task")
    return cases


def recent(messages, budget, *, ends=False):
    from constraint_relay.brief import HEADER
    from constraint_relay.engine import safe_json
    remaining = budget - size(HEADER)
    prefix, suffix = [], []
    if ends:
        limit = remaining // 3
        for turn, msg in enumerate(messages, 1):
            row = "\n" + safe_json(dict(turn=turn, quote=msg))
            if size(row) > limit:
                break
            prefix.append(row)
            remaining -= size(row)
            limit -= size(row)
    for turn in range(len(messages), len(prefix), -1):
        row = "\n" + safe_json(dict(turn=turn, quote=messages[turn-1]))
        remaining -= size(row)
        if remaining < 0:
            break
        suffix.append(row)
    return HEADER + "".join(prefix + suffix[::-1]) if prefix or suffix else ""


def packets(cases, old, arms=ARMS):
    sys.path.insert(0, str(Path.cwd()))
    from constraint_relay import adaptive
    from constraint_relay.engine import Ledger
    by_id = {}
    with TemporaryDirectory() as tmp, closing(Ledger(Path(tmp) / "db")) as db:
        db.db.execute("PRAGMA synchronous=NORMAL")
        for c in cases:
            row = by_id[c["id"]] = {}
            for arm in arms:
                if old != arm.startswith("previous"):
                    continue
                if arm == "summary":
                    row[arm] = ""
                    continue
                budget = int(arm[-4:])
                if arm.startswith(("recent", "ends")):
                    row[arm] = recent(c["messages"], budget, ends=arm.startswith("ends"))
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


def run(rev, cases, old, long):
    with package_snapshot(rev) as folder:
        cmd = [sys.executable, "-IBS", "-X", "utf8", str(SCRIPT), "--previous" if old else "--candidate"]
        if long:
            cmd.append("--long")
        data = [dict(id=c["id"], messages=c["messages"]) for c in cases]
        return json.loads(subprocess.check_output(cmd, cwd=folder, input=json.dumps(data).encode()))


def fingerprint(value):
    data = json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode()
    return sha256(data).hexdigest()


def batches(rev, cases, arms, frozen):
    long = arms != ARMS
    old, new = run(PREVIOUS, cases, True, long), run(rev, cases, False, long)
    if frozen:
        initial = run(frozen, cases, True, long)
        for key, values in initial.items():
            new[key]["frozen3600"] = values["previous3600"]
    ordered = cases.copy()
    order_seed, reader_seed = (9026, 9126) if frozen else (8651, 8711) if long else (8432, 8532)
    random.Random(order_seed).shuffle(ordered)
    key, sheets = {}, {}
    for reader in range(len(arms)):
        order = list(enumerate(ordered))
        random.Random(reader_seed + reader).shuffle(order)
        name = str(reader + 1)
        sheet, records = [], []
        for n, (pos, case) in enumerate(order, 1):
            arm, trial = arms[(pos + reader) % len(arms)], case["id"]
            source = (old if arm.startswith("previous") else new)[trial][arm]
            item = dict(item=n, initial=case["initial"], summary=case["summary"],
                        evidence=source, last=case["last"])
            sheet.append(item)
            records.append(dict(item=n, id=trial, arm=arm, bytes=size(source), sha256=fingerprint(item)))
        sheets[name], key[name] = sheet, records
    manifest = dict(revision=rev, previous=PREVIOUS, readers=key)
    if frozen:
        manifest["frozen"] = frozen
    return manifest, sheets


def exact(left, right):
    return type(left) is type(right) and left == right


def score(report, cases, answers, arms):
    by_id = {c["id"]: c for c in cases}
    table = {arm: {k: Counter() for k in ("all", *KINDS)} for arm in arms}
    points = {arm: {} for arm in arms}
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
    reference = "frozen3600" if "frozen3600" in arms else "summary"
    comparisons = [("default3600", reference)]
    if "recent3600" in arms:
        comparisons.extend([("default3600", "recent3600"), ("default3600", "previous3600")])
        if "ends3600" in arms:
            comparisons.extend([("default3600", "ends3600"), ("compact3600", "default3600")])
        else:
            comparisons.extend([("default1600", "recent1600"), ("default1600", "previous1600"),
                                ("compact1600", "default1600")])
    for main, other in comparisons:
        a, b = points[main], points[other]
        paired[main + "_vs_" + other] = dict(
            gained=[i for i in by_id if a[i] > b[i]], lost=[i for i in by_id if a[i] < b[i]])
    return dict(revision=report["revision"], totals=table, paired=paired, strict=points)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, help="New folder for rebuilt anonymous tasks and manifest")
    ap.add_argument("--save", type=Path, help="Recompute scores and save to a new file")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--long", action="store_true", help="Use the independent long histories")
    mode.add_argument("--transfer", action="store_true", help="Use unseen histories after the ranking change")
    ap.add_argument("--answers", type=Path)
    args = ap.parse_args()
    frozen = (HERE.parent / "repeat" / "candidate.txt").read_text("ascii").strip()
    if args.transfer:
        folder, arms = HERE.parent / "transfer", TRANSFER_ARMS
        rev = (folder / "candidate.txt").read_text("ascii").strip()
    else:
        folder, arms = (HERE.parent / "long", LONG_ARMS) if args.long else (HERE, ARMS)
        rev, frozen = frozen, None
    cases = load(folder, args.long or args.transfer)
    report, inputs = batches(rev, cases, arms, frozen)
    if args.out:
        args.out.mkdir(parents=True, exist_ok=False)
        for name, sheet in inputs.items():
            dump(args.out / f"reader-{name}.json", sheet)
        dump(args.out / "manifest.json", report)
        return
    if report != read(folder / "manifest.json"):
        raise ValueError("Archived configuration inputs have changed")
    scores = score(report, cases, args.answers or folder / "answers", arms)
    if args.save:
        dump(args.save, scores)
    elif scores != read(folder / "scores.json"):
        raise ValueError("Archived configuration scores have changed")
    for k, row in scores["totals"].items():
        print(k, dict(row["all"]), *(row[group]["strict"] for group in KINDS))
    for k, row in scores["paired"].items():
        print(k, len(row["gained"]), len(row["lost"]))


if __name__ == "__main__":
    if sys.argv[1:2] in (["--previous"], ["--candidate"]) and sys.argv[2:] in ([], ["--long"]):
        arms = LONG_ARMS if "--long" in sys.argv else ARMS
        print(json.dumps(packets(json.load(sys.stdin.buffer), sys.argv[1] == "--previous", arms)))
    else:
        main()
