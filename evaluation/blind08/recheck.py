"""Repeat 24 transfer responses, retaining the byte-identical control group."""
import argparse
from collections import Counter
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from config_tasks import TRANSFER_ARMS, batches, dump, fingerprint, load, read, score, size

SOURCE = ROOT / "transfer"
FOLDER = SOURCE / "recheck"
NEW, OLD = "default3600", "frozen3600"


def paired_sheets(cases):
    rev = (SOURCE / "candidate.txt").read_text("ascii").strip()
    old = (ROOT / "repeat" / "candidate.txt").read_text("ascii").strip()
    info, original = batches(rev, cases, TRANSFER_ARMS, old)
    if info != read(SOURCE / "manifest.json"):
        raise ValueError("Original task inputs have changed")
    evidence = {(r["id"], r["arm"]): item["evidence"] for name, sheet in original.items()
                for item, r in zip(sheet, info["readers"][name])}
    changed = [c["id"] for c in cases if evidence[c["id"], NEW] != evidence[c["id"], OLD]]
    sheets, readers = {}, {}
    for pair in range(3):
        order = cases.copy()
        random.Random(25481 + pair).shuffle(order)
        for role in range(2):
            items, records = [], []
            for n, c in enumerate(order):
                arm = (NEW, OLD)[(n + role) % 2]
                text = evidence[c["id"], arm]
                item = dict(item=n+1, initial=c["initial"], summary=c["summary"], evidence=text, last=c["last"])
                items.append(item)
                records.append(dict(item=n+1, id=c["id"], arm=arm, bytes=size(text), sha256=fingerprint(item)))
            name = str(2*pair + role + 1)
            sheets[name], readers[name] = items, records
    return dict(revision=rev, frozen=old, changed=changed, readers=readers), sheets


def summarize(info, cases):
    groups = {"changed": set(info["changed"]), "identical": {c["id"] for c in cases} - set(info["changed"])}
    totals = {arm: Counter() for arm in groups}
    results = []
    for pair in range(3):
        readers = {k: info["readers"][k] for k in (str(2*pair+1), str(2*pair+2))}
        report = score(dict(revision=info["revision"], readers=readers), cases, FOLDER / "answers", (NEW, OLD))
        points = report["strict"]
        stats = report["by_input"] = {}
        for kind, tasks in groups.items():
            row = Counter()
            for task in tasks:
                a, b = points[OLD][task], points[NEW][task]
                row.update(trials=1, before=a, after=b, gained=int(b>a), lost=int(b<a))
            totals[kind].update(row)
            stats[kind] = dict(row)
        results.append(report)
    return dict(totals=totals, pairs=results)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--out", type=Path, help="New directory for anonymous sheets")
    group.add_argument("--save", type=Path, help="Write a score report to a new file")
    args = ap.parse_args()
    cases = load(SOURCE, True)
    info, sheets = paired_sheets(cases)
    print("Changed handoffs", info["changed"])
    if args.out:
        args.out.mkdir(parents=True, exist_ok=False)
        dump(args.out / "manifest.json", info)
        for name, items in sheets.items():
            dump(args.out / f"reader-{name}.json", items)
        return
    if info != read(FOLDER / "manifest.json"):
        raise ValueError("Recheck inputs differ")
    results = summarize(info, cases)
    for pair in results["pairs"]:
        print(pair["by_input"])
    print(results["totals"])
    if args.save:
        if args.save.exists():
            raise FileExistsError(args.save)
        dump(args.save, results)
    elif results != read(FOLDER / "scores.json"):
        raise ValueError("Archived recheck scores differ")


if __name__ == "__main__":
    main()
