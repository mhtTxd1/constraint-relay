"""Replay complete user turns under different budgets, with no model calls."""
import argparse
from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

SCRIPT = Path(__file__).resolve()
DEST = SCRIPT.parent / "pressure"
sys.path.insert(0, str(SCRIPT.parent))
from replay import PREVIOUS, package_snapshot, size
from source_turns import complete_sources

CANDIDATE = "ae34542fcddfdfaa20c00df5bc5a29cbd2631f44"
CONDITIONS = (("authored", 0), ("1800", 1800), ("2400", 2400), ("default", 3600))


def cases():
    for label in "abc":
        samples = json.loads((DEST / (label + ".json")).read_bytes())
        if len(samples) != 10:
            raise ValueError("Missing scenarios")
        for i, x in enumerate(samples, 1):
            required = set(x["required"])
            retired = set(x["stale"])
            turns = set(range(1, len(x["messages"]) + 1))
            if (x["id"] != f"{label}{i:02d}" or not 900 <= x["budget"] <= 1700
                    or len(x["required"]) != len(required) or len(x["stale"]) != len(retired)
                    or not required or required & retired or not (required | retired) <= turns
                    or any(type(n) is not int for n in (*x["required"], *x["stale"]))
                    or any(not isinstance(m, str) or not m.strip() for m in x["messages"])
                    or any(a == b or a not in required or b not in required for a, b in x["guards"])):
                raise ValueError(f"Invalid labels for {label} {i}")
            yield x


def observe(pack, x, cap, review):
    text = pack.text
    if not size(text) == pack.byte_count <= cap + (512 if review else 0):
        raise ValueError("Unexpected packet size")
    full = complete_sources(text, x["messages"])
    shown = {json.loads(line)["turn"] for line in text.splitlines() if line.startswith("{")}
    missed = sorted(set(x["required"]) - full)
    stale = sorted(set(x["stale"]) & shown)
    gaps = [[a, b] for a, b in x["guards"] if a in shown and b not in full]
    return dict(missing=missed, stale=stale, gaps=gaps, bytes=size(text),
                sha256=sha256(text.encode()).hexdigest())


def worker():
    sys.path.insert(0, str(Path.cwd()))
    from constraint_relay import adaptive
    from constraint_relay.engine import Ledger

    result = {}
    with TemporaryDirectory() as tmp, closing(Ledger(Path(tmp) / "state")) as db:
        db.db.execute("PRAGMA synchronous=NORMAL")
        for name, budget in CONDITIONS:
            for review in (False, True):
                label = name + ("_review" if review else "")
                outcomes = result[label] = {}
                for x in cases():
                    key = (Path(tmp) / label, "codex", x["id"])
                    for t, msg in enumerate(x["messages"], 1):
                        db.record(*key, msg, event_id=str(t), turn_id=str(t))
                    if review:
                        adaptive.update(db, *key, "assist", value="host")
                    cap = budget or x["budget"]
                    pack = db.pack(*key, budget=cap, event="compact", include_turn_only=False)
                    outcomes[x["id"]] = observe(pack, x, cap, review)
    return result


def collect(revision):
    with package_snapshot(revision) as folder:
        cmd = [sys.executable, "-IBS", "-X", "utf8", str(SCRIPT), "--worker"]
        return json.loads(subprocess.check_output(cmd, cwd=folder))


def summarize(rows):
    totals = Counter()
    for x in cases():
        r = rows[x["id"]]
        totals.update(kept=len(x["required"]) - len(r["missing"]), stale=len(r["stale"]),
                      guard_gaps=len(r["gaps"]), bytes=r["bytes"],
                      passed=int(not (r["missing"] or r["stale"] or r["gaps"])))
    return dict(totals)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--current", action="store_true", help="Also compare the working checkout")
    parser.add_argument("--out", type=Path, help="Write per-case failures and packet hashes to a new JSON file")
    args = parser.parse_args()
    revisions = [PREVIOUS, CANDIDATE] + (["current"] if args.current else [])
    all_rows = {}
    previous = None
    for revision in revisions:
        results = all_rows[revision] = collect(revision)
        print(revision)
        for name, rows in results.items():
            changed = sum(r != previous[name][k] for k, r in rows.items()) if previous else None
            print(name, summarize(rows), "changed vs preceding version", changed)
        previous = results
    if args.out:
        with args.out.open("x", encoding="utf-8", newline="\n") as f:
            json.dump(all_rows, f, indent=2)
            f.write("\n")


if __name__ == "__main__":
    if sys.argv[1:] == ["--worker"]:
        print(json.dumps(worker()))
    else:
        main()
