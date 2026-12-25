"""Prepare anonymous grading sheets or audit archived short answers.

Readers return [[item, answer], ...]. Each grader returns [[item, marks], ...].
Per fact C = correct and cites the specified turn, A = correct but no correct
citation, W = wrong, conflicting or unsupported assertion, ? = no answer.
"""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import random
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from replay import ARMS, dump, load_sets


def numbered(path, n):
    rows = json.loads(path.read_bytes())
    if not isinstance(rows, list) or len(rows) != n:
        raise ValueError(path.name + ": wrong count")
    out = {}
    for row in rows:
        if (not isinstance(row, list) or len(row) != 2 or type(row[0]) is not int
                or row[0] in out or not 1 <= row[0] <= n or not isinstance(row[1], str)
                or not row[1].strip()):
            raise ValueError(path.name + ": bad or duplicated record")
        out[row[0]] = row[1]
    return out


def assemble(report, answers):
    cases = load_sets(report.get("repeat", False))["field-questions"]
    by_id = {case["id"]: case for case in cases}
    if len(by_id) != len(cases) or len(report["readers"]) != len(ARMS):
        raise ValueError("Incomplete question set")
    rows, seen = [], set()
    for batch, packets in report["readers"].items():
        if len(packets) != len(cases) or {p["trial"] for p in packets} != set(by_id):
            raise ValueError("Incomplete batch")
        returned = numbered(answers / ("reader-" + batch + ".json"), len(packets))
        for i, p in enumerate(packets, 1):
            case = by_id[p["trial"]]
            pair = p["trial"], p["arm"]
            if p["item"] != i or p["arm"] not in ARMS or pair in seen:
                raise ValueError("Unexpected or duplicate assignment")
            seen.add(pair)
            rows.append(dict(reader=batch, **p, question=case["question"], answer=returned[i],
                             rubric=case["rubric"]))
    random.Random(8226).shuffle(rows)
    return rows


def anonymize(rows):
    return [dict(item=i, question=row["question"], answer=row["answer"], rubric=row["rubric"])
            for i, row in enumerate(rows, 1)]


def grade(report, rows, first, second):
    totals = {arm: Counter() for arm in ARMS}
    scored = {arm: {} for arm in ARMS}
    facts, differences = 0, []
    for n, r in enumerate(rows, 1):
        a, b = first[n], second[n]
        if not all(re.fullmatch(r"[CAW?]{2}", v) for v in (a, b)):
            raise ValueError("Bad grade " + str(n))
        t = totals[r["arm"]]
        t["questions"] += 1
        citations = set(map(int, re.findall(r"#([0-9]+)", r["answer"])))
        points = 0
        for i, (u, v) in enumerate(zip(a, b, strict=True)):
            source = r["rubric"][i]["source"]
            if "C" in (u, v) and source not in citations:
                raise ValueError(f"Check citation in anonymous item {n} fact {i+1}")
            facts += 1
            points += u == v == "C"
            if u != v:
                differences.append([n, i+1, u, v])
            t.update(strict=int(u == v == "C"), correct_including_uncited=int(u in "CA" and v in "CA"),
                     wrong_both=int(u == v == "W"), wrong_either=int("W" in (u, v)),
                     silent_both=int(u == v == "?"), disagreements=int(u != v))
        t["both"] += int(points == 2)
        scored[r["arm"]][r["trial"]] = points
    pairs = {}
    for control in ARMS:
        if control == "host":
            continue
        before, after = scored[control], scored["host"]
        pairs["host_vs_" + control] = dict(
            more=sum(after[t] > before[t] for t in after),
            fewer=sum(after[t] < before[t] for t in after),
            gained_both=sum(after[t] == 2 > before[t] for t in after),
            lost_both=sum(before[t] == 2 > after[t] for t in after))
    content = json.dumps(anonymize(rows), ensure_ascii=False, separators=(",", ":")).encode()
    return dict(revision=report["revision"], sheet_sha256=sha256(content).hexdigest(), totals=totals,
                paired=pairs, graded_facts=facts, disagreements=differences)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeat", action="store_true", help="Audit the independent follow-up")
    parser.add_argument("--answers", type=Path)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--sheet", type=Path, help="Write only anonymous grading inputs")
    parser.add_argument("--save", type=Path, help="Save the recomputed score")
    args = parser.parse_args()
    folder = HERE / "repeat" if args.repeat else HERE
    answers = args.answers or folder / "readings"
    report = json.loads((args.report or folder / "report.json").read_bytes())
    if bool(report.get("repeat")) != args.repeat:
        raise ValueError("Run with --repeat only for the second set")
    rows = assemble(report, answers)
    if args.sheet:
        dump(args.sheet, anonymize(rows))
        return
    values = grade(report, rows, *(numbered(answers / f"grader-{i}.json", len(rows)) for i in (1, 2)))
    if args.save:
        dump(args.save, values)
    elif values != json.loads((folder / "scores.json").read_bytes()):
        raise ValueError("Archived scores changed")
    print(json.dumps(values, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
