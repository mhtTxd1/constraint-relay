"""Post-hoc diagnostic of which full source turns reached a standard handoff.

Run with python -IB evaluation/blind08/source_turns.py [--transfer] [--current].
Never grade readers here. Selection and answering are different outcomes.
"""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from config_tasks import PREVIOUS, load, read, run


def annotations(folder, cases, name):
    tags = "efgh" if folder.name == "transfer" else "abcd"
    labels = {}
    for tag in tags:
        group = read(folder / "evidence" / f"{name}-{tag}.json")
        if set(group) != {c["id"] for c in cases if c["id"].startswith(tag)}:
            raise ValueError(f"Unexpected task list for {name}-{tag}")
        labels.update(group)
    refs = {}
    for c in cases:
        task = c["id"]
        if labels[task].keys() != c["expected"].keys():
            raise ValueError(f"Unexpected keys for {task}")
        for field, ids in labels[task].items():
            if (not isinstance(ids, list) or ids != sorted(set(ids))
                    or not all(type(n) is int and 1 <= n <= len(c["messages"]) for n in ids)):
                raise ValueError(f"Invalid turns for {task} {field}")
            if ids:
                refs[task, field] = set(ids)
    return refs


def complete_sources(packet, messages):
    """Multiple quote rows can form a turn. Drop any partial or rewritten one."""
    parts = defaultdict(list)
    for line in packet.split("\n"):
        if not line.startswith("{"):
            continue
        row = json.loads(line)
        n = row["turn"]
        if type(n) != int or n < 1 or n > len(messages):
            raise ValueError("Invalid citation")
        parts[n].append(row["quote"])
    return {n for n, quotes in parts.items() if "".join(quotes) == messages[n-1]}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--transfer", action="store_true")
    ap.add_argument("--current", action="store_true", help="Verify the working code yields identical default packets")
    args = ap.parse_args()
    folder = ROOT / ("transfer" if args.transfer else "long")
    cases = load(folder, True)
    sources = {k: annotations(folder, cases, k) for k in ("ref", "prior")}
    if any(turns & sources["prior"].get(key, set()) for key, turns in sources["ref"].items()):
        raise ValueError("A turn cannot give both a current and a superseded choice for one key")
    before, after = [(ROOT / stage / "candidate.txt").read_text("ascii").strip()
                     for stage in ("repeat", "transfer")]
    packets = run(after, cases, False, True)
    arms = {k: {task: v[k] for task, v in packets.items()}
            for k in ("recent3600", "ends3600", "default3600")}
    for arm, rev in (("previous3600", PREVIOUS), ("frozen3600", before)):
        arms[arm] = {task: v["previous3600"] for task, v in run(rev, cases, True, True).items()}
    if args.current:
        current = run("current", cases, False, True)
        if any(current[k]["default3600"] != v for k, v in arms["default3600"].items()):
            raise ValueError("Current default differs from the frozen selection")
        print("Current default reproduced all 24 packets")
    for role, refs in sources.items():
        print(role, "fields with source turns", len(refs))
        hits = {}
        for arm, texts in arms.items():
            selected = {c["id"]: complete_sources(texts[c["id"]], c["messages"]) for c in cases}
            hits[arm] = {key for key, turns in refs.items() if turns & selected[key[0]]}
        new = hits["default3600"]
        for arm, found in hits.items():
            print(arm, len(found), "newly present", len(new - found), "newly absent", len(found - new))


if __name__ == "__main__":
    main()
