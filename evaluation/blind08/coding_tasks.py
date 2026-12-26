"""Rebuild the coding sheets and score archived outputs. Does not execute solutions."""
import argparse
from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import random
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

SCRIPT = Path(__file__).resolve()
FOLDER = SCRIPT.parent / "coding"
sys.path.insert(0, str(SCRIPT.parent))
from config_tasks import recent
from replay import package_snapshot, size

REVISION = "5e688add63251dfe9b1ed260915e979eb23063c3"
ARMS = ("summary", "recent", "relay", "cue")
LONG_ARMS = ("summary", "recent", "relay", "compact")
CUE = "\nCheck the summary against later user corrections. Keep limits that still apply."
KINDS = ("complete", "omission", "stale", "stale")


def read(p):
    return json.loads(p.read_bytes())


def save(p, content):
    with p.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(content, f, ensure_ascii=False, indent=2)
        f.write("\n")


def digest(value):
    return sha256(value.encode("utf-8")).hexdigest()


def cases(folder=FOLDER):
    long = folder != FOLDER
    tasks = {}
    for key in ("ghjk" if long else "def"):
        rows = read(folder / (key + ".json"))
        if len(rows) != (3 if long else 4):
            raise ValueError("Check task count")
        for i, record in enumerate(rows):
            name = key + str(i+1)
            if (record["id"] != name or record["summary_kind"] != KINDS[i]
                    or (record["budget"] != 3600 if long else not 1700 <= record["budget"] <= 3000)
                    or not all(isinstance(t, str) and t for t in record["messages"])
                    or any(not {"input", "expected", "covers"} <= row.keys() for row in record["checks"])):
                raise ValueError(f"Check task {name}")
            tasks[name] = record
    return tasks


def worker(long=False):
    sys.path.insert(0, str(Path.cwd()))
    from constraint_relay import adaptive
    from constraint_relay.engine import Ledger
    from constraint_relay.projection import canonical
    packets = {}
    with TemporaryDirectory() as temp, closing(Ledger(Path(temp) / "state")) as db:
        for name, task in cases(FOLDER / "long" if long else FOLDER).items():
            key = (Path(temp) / name, "codex", name)
            cap = task["budget"]
            for n, msg in enumerate(task["messages"], 1):
                db.record(*key, msg, event_id=str(n), turn_id=str(n))
            pack = db.pack(*key, budget=cap, event="compact", include_turn_only=False)
            suffix = recent(task["messages"], cap)
            if not size(pack.text) == pack.byte_count <= cap or size(suffix) > cap:
                raise ValueError("Packet exceeded the byte limit")
            packets[name] = dict(summary="", recent=suffix, relay=pack.text)
            if long:
                other = (Path(temp) / "compact" / name, "codex", name)
                adaptive.update(db, *other, "quotes", value="compact")
                for n, msg in enumerate(task["messages"], 1):
                    db.record(*other, msg, event_id=str(n), turn_id=str(n))
                alt = db.pack(*other, budget=cap, event="compact", include_turn_only=False)
                if not size(alt.text) == alt.byte_count <= size(pack.text) or canonical(alt.text) != pack.text:
                    raise ValueError("Mismatched compact handoff")
                packets[name]["compact"] = alt.text
            else:
                packets[name]["cue"] = pack.text+CUE
    return packets


def build(long=False):
    tasks = cases(FOLDER / "long" if long else FOLDER)
    arms = LONG_ARMS if long else ARMS
    with package_snapshot(REVISION) as directory:
        args = [sys.executable, "-IBS", "-X", "utf8", str(SCRIPT), "--worker"]
        if long:
            args.append("--long")
        packets = json.loads(subprocess.check_output(args, cwd=directory))
    order = list(tasks)
    random.Random(262613 if long else 262612).shuffle(order)
    manifest, sheets = {}, {}
    for r in range(8):
        entries, items = [], []
        display = list(enumerate(order))
        random.Random((262710 if long else 262700)+r).shuffle(display)
        for i, (p, name) in enumerate(display, 1):
            task = tasks[name]
            arm = arms[(p+r) % 4]
            text = packets[name][arm]
            item = dict(item=i, starter=task["starter"], summary=task["summary"])
            if text:
                item["excerpts"] = text
            items.append(item)
            fingerprint = digest(json.dumps(item, ensure_ascii=False, sort_keys=True))
            entries.append(dict(item=i, task=name, arm=arm, bytes=size(text), sha256=fingerprint))
        manifest[str(r+1)], sheets[str(r+1)] = entries, items
    return dict(revision=REVISION, workers=manifest), sheets


def split_solutions(path):
    body = path.read_text(encoding="utf-8-sig")
    parts = re.split(r"(?m)^# item ([0-9]+)[ \t]*\n", body)
    if parts[0].strip() or parts[1::2] != [str(i) for i in range(1, 13)]:
        raise ValueError(f"Check item markers in {path}")
    return {int(i): code for i, code in zip(parts[1::2], parts[2::2], strict=True)}


def matches(a, b):
    if type(a) is not type(b):
        return False
    if type(a) is list:
        return len(a) == len(b) and all(matches(v, w) for v, w in zip(a, b))
    if type(a) is dict:
        return a.keys() == b.keys() and all(matches(a[k], b[k]) for k in a)
    return a == b


def grade(manifest, outcomes, long=False):
    folder = FOLDER / "long" if long else FOLDER
    arms = LONG_ARMS if long else ARMS
    tasks = cases(folder)
    totals = {arm: Counter() for arm in arms}
    if set(outcomes) != set(manifest["workers"]):
        raise ValueError("Unexpected set of writers")
    details = {}
    for worker, entries in manifest["workers"].items():
        rep = (int(worker)-1)//4+1
        source = split_solutions(folder / "solutions" / f"{worker}.txt")
        if set(outcomes[worker]) != {str(k) for k in source}:
            raise ValueError("Unexpected set of answers")
        for entry in entries:
            i, name, arm = entry["item"], entry["task"], entry["arm"]
            item = outcomes[worker][str(i)]
            if digest(source[i]) != item["sha256"]:
                raise ValueError(f"Changed answer {worker}/{i}")
            checks = tasks[name]["checks"]
            failed = [n for n, (r, check) in enumerate(zip(item["outputs"], checks, strict=True), 1)
                      if "value" not in r or not matches(r["value"], check["expected"])]
            ok = int(not failed)
            totals[arm].update(solved=ok, tested=1, checks=len(checks), passed_checks=len(checks)-len(failed),
                               bytes=entry["bytes"])
            totals[arm][f"rep_{rep}"] += ok
            totals[arm][tasks[name]["summary_kind"]] += ok
            row = details.setdefault(f"{name}-{rep}", {})
            if arm in row:
                raise ValueError("Duplicate condition")
            row[arm] = dict(worker=worker, item=i, failed=failed, passed=ok)
    if len(details) != 24 or any(set(d) != set(arms) for d in details.values()):
        raise ValueError("Incomplete pairing")
    pairs = {}
    for a, b in (("relay", "summary"), ("relay", "recent"), (arms[-1], "relay")):
        delta = {k: d[a]["passed"] - d[b]["passed"] for k, d in details.items()}
        pairs[f"{a}_vs_{b}"] = {
            label: sorted(k for k, v in delta.items() if v == sign)
            for label, sign in (("gain", 1), ("loss", -1))}
    return dict(totals=totals, paired=pairs, trials=dict(sorted(details.items())))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--long", action="store_true", help="Use the 3,600-byte follow-up")
    opts = parser.add_mutually_exclusive_group()
    opts.add_argument("--sheets", type=Path, help="Write anonymous sheets to a new folder")
    opts.add_argument("--save", type=Path, help="Write scores to a new file")
    args = parser.parse_args()
    folder = FOLDER / "long" if args.long else FOLDER
    manifest, sheets = build(args.long)
    if args.sheets:
        args.sheets.mkdir(parents=True)
        save(args.sheets / "manifest.json", manifest)
        for name, data in sheets.items():
            save(args.sheets / (name + ".json"), data)
        return
    if manifest != read(folder / "manifest.json"):
        raise ValueError("Different historical context")
    results = grade(manifest, read(folder / "outputs.json"), args.long)
    if args.save:
        save(args.save, results)
    elif results != read(folder / "scores.json"):
        raise ValueError("Archived grades differ")
    print(json.dumps(results["totals"], indent=2))
    print(json.dumps(results["paired"], indent=2))


if __name__ == "__main__":
    if sys.argv[1:] in (["--worker"], ["--worker", "--long"]):
        print(json.dumps(worker("--long" in sys.argv[1:])))
    else:
        main()
