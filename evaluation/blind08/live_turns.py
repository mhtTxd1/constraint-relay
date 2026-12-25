"""Check whether a reader chooses stale turns that are present in a handoff."""
import argparse
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import random
import subprocess
import sys
from tempfile import TemporaryDirectory

SCRIPT = Path(__file__).resolve()
DEST = SCRIPT.parent / "live"
sys.path.insert(0, str(SCRIPT.parent))
from config_tasks import fingerprint, read, recent
from replay import PREVIOUS, dump, load_sets, package_snapshot, size
from source_turns import complete_sources

REVISION = "d968a2d472da954a2d582e27e1656b2e1ee07f27"
ARMS = ("recent", "previous", "standard", "compact", "review")


def run_worker(old):
    sys.path[:0] = [str(Path.cwd()), str(SCRIPT.parents[1])]
    from constraint_relay import adaptive
    from constraint_relay.engine import Ledger
    from context_holdout import history
    if not old:
        from constraint_relay.projection import canonical
    data = load_sets(True)["field-context"]
    packets = {}
    with TemporaryDirectory() as tmp, closing(Ledger(Path(tmp) / "data")) as db:
        db.db.execute("PRAGMA synchronous=NORMAL")
        for case in data["cases"]:
            project, limit = Path(tmp) / case["id"], case["budget"]
            turns, authored = [], {}
            point, filler = 0, 1
            modes = ("previous",) if old else ("standard", "compact", "review")
            keys = {k: (project / k, "codex", case["id"]) for k in modes}
            if not old:
                adaptive.update(db, *keys["compact"], "quotes", value="compact")
                adaptive.update(db, *keys["review"], "assist", value="host")
            for step in case["steps"]:
                if isinstance(step, dict):
                    point += 1
                    key = case["id"] + "-" + str(point)
                    wires = {}
                    for arm, args in keys.items():
                        pack = db.pack(*args, budget=limit, event="compact", include_turn_only=False)
                        if size(pack.text) != pack.byte_count or pack.byte_count > limit + 512*(arm == "review"):
                            raise ValueError("Invalid byte count")
                        wires[arm] = pack.text
                    if not old:
                        wires["recent"] = recent(turns, limit)
                        if canonical(wires["compact"]) != wires["standard"]:
                            raise ValueError(f"Quotes differ at {key}")
                    target = {k: [authored[n] for n in step[k]] for k in ("goals", "rules", "stale")}
                    target["guards"] = [[authored[a], authored[b]] for a, b in step["guards"]]
                    visible = {a: sorted(complete_sources(canonical(w) if a == "compact" else w, turns))
                               for a, w in wires.items()}
                    packets[key] = dict(target=target, wires=wires, visible=visible)
                    continue
                if type(step) is int:
                    messages = history(data["history"][case["lang"]], filler, step)
                    filler += step
                else:
                    messages = [step]
                    authored[len(authored)+1] = len(turns)+1
                for msg in messages:
                    turns.append(msg)
                    seq = str(len(turns))
                    for args in keys.values():
                        db.record(*args, msg, event_id=seq, turn_id=seq)
    return packets


def build():
    def collect(revision, mode):
        with package_snapshot(revision) as folder:
            cmd = [sys.executable, "-IBS", "-X", "utf8", str(SCRIPT), mode]
            return json.loads(subprocess.check_output(cmd, cwd=folder))

    old = collect(PREVIOUS, "--previous")
    tasks = collect(REVISION, "--candidate")
    for key, row in tasks.items():
        if old[key]["target"] != row["target"]:
            raise ValueError("Different reference turns")
        for prop in ("wires", "visible"):
            row[prop].update(old[key][prop])
    cases = [c["id"] for c in load_sets(True)["field-context"]["cases"]]
    random.Random(262501).shuffle(cases)
    inputs, readers = {}, {}
    for r in range(10):
        order = list(enumerate(cases))
        random.Random(262601+r).shuffle(order)
        sheet, entries = [], []
        for n, (p, project) in enumerate(order, 1):
            j = (r+p) % 10
            key, arm = f"{project}-{1+j%2}", ARMS[j//2]
            item = dict(item=n, evidence=tasks[key]["wires"][arm])
            sheet.append(item)
            entries.append(dict(trial=key, arm=arm, item=n, sha256=fingerprint(item)))
        inputs[str(r+1)], readers[str(r+1)] = sheet, entries
    return dict(previous=PREVIOUS, revision=REVISION, readers=readers), inputs, tasks


def grade(manifest, tasks):
    totals, passes = {a: Counter() for a in ARMS}, {a: {} for a in ARMS}
    for name, sheet in manifest["readers"].items():
        rows = read(DEST / "answers" / f"reader-{name}.json")
        if (not isinstance(rows, list) or len(rows) != len(sheet)
                or any(not isinstance(r, list) or len(r) != 2 or type(r[0]) is not int
                       or not isinstance(r[1], list) or not all(type(v) is int for v in r[1]) for r in rows)
                or sorted(r[0] for r in rows) != list(range(1, len(sheet)+1))):
            raise ValueError(f"Invalid answer sheet {name}")
        answers = dict(rows)
        for entry in sheet:
            key, arm = entry["trial"], entry["arm"]
            data = tasks[key]
            shown, target = set(data["visible"][arm]), data["target"]
            stale = set(target["stale"])
            required = set(target["goals"] + target["rules"])
            selected = answers[entry["item"]]
            chosen = set(selected)
            hits = chosen & shown
            duplicates = len(selected)-len(chosen)
            passed = int(chosen == required == hits and duplicates == 0)
            if key in passes[arm]:
                raise ValueError("Duplicate trial")
            passes[arm][key] = passed
            totals[arm].update(passed=passed, goals=len(hits.intersection(target["goals"])),
                               rules=len(hits.intersection(target["rules"])),
                               delivered=len(shown & required), stale_delivered=len(shown & stale),
                               stale_selected=len(chosen & stale), other=len(chosen-required-stale),
                               unsupported=len(chosen-shown), duplicates=duplicates,
                               guard_gaps=sum(a in hits and b not in hits for a, b in target["guards"]),
                               bytes=size(data["wires"][arm]))
    if any(v.keys() != tasks.keys() for v in passes.values()):
        raise ValueError("Incomplete conditions")
    new = passes["standard"]
    paired = {arm: dict(gained=[k for k in tasks if new[k] > values[k]],
                        lost=[k for k in tasks if new[k] < values[k]])
              for arm, values in passes.items() if arm != "standard"}
    return dict(totals=totals, paired=paired, passes=passes)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    opts = ap.add_mutually_exclusive_group()
    opts.add_argument("--out", type=Path, help="New folder for anonymous input sheets")
    opts.add_argument("--save", type=Path, help="New score file")
    args = ap.parse_args()
    manifest, inputs, tasks = build()
    if args.out:
        args.out.mkdir(parents=True, exist_ok=False)
        dump(args.out / "manifest.json", manifest)
        for name, sheet in inputs.items():
            dump(args.out / f"reader-{name}.json", sheet)
        return
    if manifest != read(DEST / "manifest.json"):
        raise ValueError("The input sheets changed")
    result = grade(manifest, tasks)
    if args.save:
        if args.save.exists():
            raise FileExistsError(args.save)
        dump(args.save, result)
    elif read(DEST / "scores.json") != result:
        raise ValueError("Archived grades differ")
    for name, row in result["totals"].items():
        print(name, dict(row))
    for name, row in result["paired"].items():
        print("standard vs", name, len(row["gained"]), len(row["lost"]))


if __name__ == "__main__":
    if sys.argv[1:] in (["--previous"], ["--candidate"]):
        print(json.dumps(run_worker(sys.argv[1] == "--previous")))
    else:
        main()
