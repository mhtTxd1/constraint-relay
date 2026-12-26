"""Offline compact refill experiments. No real sessions or user settings.

Use python -IB evaluation/blind08/refill.py from a full Git checkout.
See refill/protocol.md and refill/references.md for the decision rules.
"""
from collections import Counter, defaultdict
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
import json
import re
import subprocess
import sys

SCRIPT = Path(__file__).resolve()
DEST = SCRIPT.parent / "refill"
sys.path.insert(0, str(SCRIPT.parent))
from coding_tasks import FOLDER, REVISION, read, save
from pressure import cases as pressure_cases
from replay import package_snapshot, size
from source_turns import complete_sources

# Only look for an explicit statement that the same handling also applies.
# Do not try to decide which object, version, or rule the speaker meant.
EXTEND = re.compile(
    r"\b(?:same (?:deal|goes|applies|thing|rule|behavior|treatment|logic|approach|choice|handling|"
    r"principle|policy|pattern|idea|method|for|with|if|when)|ditto|likewise|"
    r"(?:that|this|it) (?:also )?(?:applies|goes for)|(?:this|that|the same) (?:rule|logic|way) too|"
    r"(?:do|use|apply|keep|treat) (?:the )?same)\b|"
    r"同理|同样(?:的|也|适用|处理|做|用|按|，)|照(?:这个|那个|刚才|上一|前面)|"
    r"(?:也|都)(?:跟着|按这个|照此|这么|这样|一样|沿用|适用|照办|如此|用这|按刚才)|"
    r"按(?:上面|刚才|前一|上条|同样)|一视同仁", re.I)
DISTANT = re.compile(
    r"\b(?:earlier|original|first|yesterday|last week|several|turn [0-9]+|before that|"
    r"going back|back to)\b|最初|之前|刚才的.{1,8}方案|第一|回到|昨天|第\s*[0-9]+\s*轮", re.I)


def parts(wire):
    lines = wire.split("\n")
    notices = [line for line in lines if not line.startswith(("{", "Partial"))]
    return notices, [line for line in lines if line.startswith("{")]


def ids(rows):
    return {json.loads(line)["turn"] for line in rows}


def protected(view):
    c = view.pack.coverage
    return (c.get("withheld") or c["memory"]["deferred"] or c["turn_only_replayed"]
            or c["turn_only_invalidation_sent"] or any(r["turn_only"] for r in view.rows))


def project_exact(text):
    from constraint_relay.projection import canonical, project
    wire = project(text)
    if canonical(wire) != text or size(wire) > size(text):
        raise ValueError("Lossy projection")
    return wire


def accepts(original, proposal):
    before, existing = parts(original)
    after, incoming = parts(proposal)
    return (before == after and Counter(existing) <= Counter(incoming)
            and ids(existing) < ids(incoming) and size(project_exact(proposal)) <= size(original))


def reference(view, sources):
    """Spend savings on one eligible predecessor, using only the existing rows."""
    from constraint_relay.assist import _eligible, _RISK
    from constraint_relay.adaptive import _AUTHORITY
    from constraint_relay.evidence_filter import risky
    from constraint_relay.brief import entry, _notice
    from constraint_relay.engine import safe_json
    original = view.pack.text
    header, rows = parts(original)
    groups = defaultdict(list)
    for r in view.rows:
        if r["state"] == "active":
            groups[r["seq"]].append(r)
    included = ids(rows)
    missing = groups.keys() - included
    for n in sorted(included, reverse=True):
        if n - 1 not in missing:
            continue
        current, prior = groups[n], groups[n - 1]
        if not (_eligible(current, sources) and _eligible(prior, sources)):
            continue
        later, earlier = (sources[g[0]["source_id"]]["body"].strip() for g in (current, prior))
        if (not EXTEND.search(later[:120]) or DISTANT.search(later) or EXTEND.search(earlier[:120])
                or any("?" in s or "？" in s or _AUTHORITY.search(s) or _RISK.search(s) or risky(s)
                       for s in (later, earlier))):
            continue
        extra = [safe_json(entry(r, compact=True)) for r in prior]
        combined = sorted(rows + extra, key=lambda line: json.loads(line)["turn"])
        first = header[0] + _notice(sorted(missing - {n-1}))
        packet = "\n".join([first, *header[1:], *combined])
        if accepts(original, packet):
            return project_exact(packet)
    return project_exact(original)


def plan(db, key, cap, paired):
    view = db.preview(*key, budget=cap)
    original = view.pack.text
    compact = project_exact(original)
    if not size(original) == view.pack.byte_count <= cap:
        raise ValueError("Unexpected size")
    result = dict(compact=compact)
    result.update(dict(pair=compact) if paired else dict(refill=compact, rules=compact))
    savings = size(original) - size(compact)
    if savings and view.pack.coverage["status"] == "partial" and not protected(view):
        if paired:
            sources, _ = db._history(db.session(*key), False, None)
            result["pair"] = reference(view, {s["id"]: s for s in sources})
        else:
            alt = db.preview(*key, budget=cap + savings)
            candidate = alt.pack.text
            if not protected(alt) and accepts(original, candidate):
                result["refill"] = project_exact(candidate)
                rows = parts(candidate)[1]
                rules = {j["turn"] for j in map(json.loads, rows) if j.get("kind") == "rule"}
                if ids(rows) - ids(parts(original)[1]) <= rules:
                    result["rules"] = result["refill"]
    return size(original), result


def fresh_cases(paired):
    for tag in ("xyz" if paired else "mnp"):
        rows = read(DEST / (tag + ".json"))
        if len(rows) != 8:
            raise ValueError("Wrong case count")
        for i, x in enumerate(rows, 1):
            required, stale = set(x["required"]), set(x["stale"])
            turns = set(range(1, len(x["messages"])+1))
            guards = [[x["dependent"], x["parent"]]] if paired else x["guards"]
            if (x["id"] != f"{tag}{i:02d}" or not required or required & stale
                    or sorted(required) != x["required"] or sorted(stale) != x["stale"]
                    or not (required | stale) <= turns or any(type(t) is not int for t in required | stale)
                    or (paired and x["parent"] >= x["dependent"])
                    or any(not isinstance(s, str) or not s.strip() for s in x["messages"])
                    or any(a == b or a not in required or b not in required for a, b in guards)):
                raise ValueError(f"Unexpected labels for {tag}{i:02d}")
            yield dict(x, guards=guards)


def measure(x, base_bytes, packets):
    from constraint_relay.projection import canonical
    base = canonical(packets["compact"])
    if size(base) != base_bytes:
        raise ValueError("Unexpected baseline size")
    baseline = ids(parts(base)[1])
    result = {}
    for arm, wire in packets.items():
        text = canonical(wire)
        rows = parts(text)[1]
        if text != base and not accepts(base, text):
            raise ValueError("Unexpected change to original rows")
        complete = complete_sources(text, x["messages"])
        shown = ids(rows)
        if any(row["quote"] not in x["messages"][row["turn"]-1] for row in map(json.loads, rows)):
            raise ValueError("Mismatched source")
        missing = sorted(set(x["required"]) - complete)
        stale = sorted(set(x["stale"]) & shown)
        gaps = [[a, b] for a, b in x["guards"] if a in shown and b not in complete]
        result[arm] = dict(added=sorted(shown - baseline), missing=missing, stale=stale,
                           gaps=gaps, bytes=size(wire), sha256=sha256(wire.encode()).hexdigest())
        if "dependent" in x:
            result[arm].update(both={x["dependent"], x["parent"]} <= complete,
                               unrelated=sorted(shown - baseline - {x["parent"]}))
    return dict(standard_bytes=base_bytes, results=result)


def sets(known_only=False):
    yield "known", list(pressure_cases()), 0, False
    # j2 labels below describe just the reference, not every task requirement.
    demo = read(FOLDER / "long" / "j.json")[1]
    yield "j2", [dict(demo, parent=30, dependent=31, required=[30, 31],
                       stale=[], guards=[[31, 30]])], 3600, True
    if not known_only:
        for label, paired, budgets in (("fresh", False, (3600, 1800)), ("links", True, (1800, 3600))):
            for cap in budgets:
                yield f"{label}_{cap}", list(fresh_cases(paired)), cap, paired


def replay(known_only):
    sys.path.insert(0, str(Path.cwd()))
    from constraint_relay.engine import Ledger
    all_rows = {}
    with TemporaryDirectory() as tmp, closing(Ledger(Path(tmp) / "state")) as db:
        db.db.execute("PRAGMA synchronous=NORMAL")
        loaded = set()
        for label, cases, budget, paired in sets(known_only):
            rows = all_rows[label] = {}
            for x in cases:
                key = Path(tmp) / "project", "codex", x["id"]
                if key not in loaded:
                    for i, message in enumerate(x["messages"], 1):
                        db.record(*key, message, event_id=str(i), turn_id=str(i))
                    loaded.add(key)
                original, packets = plan(db, key, budget or x["budget"], paired)
                rows[x["id"]] = measure(x, original, packets)
        if db.db.execute("SELECT COUNT(*) FROM deliveries").fetchone()[0]:
            raise ValueError("Unexpected delivery")
    return all_rows


def summarize(cases, rows):
    totals = defaultdict(Counter)
    for x in cases:
        trial = rows[x["id"]]
        base = trial["results"]["compact"]
        for name, r in trial["results"].items():
            if set(r["missing"]) - set(base["missing"]):
                raise ValueError("Lost a previously included requirement")
            totals[name].update(kept=len(x["required"])-len(r["missing"]), stale=len(r["stale"]),
                                gaps=len(r["gaps"]), strict=int(not (r["missing"] or r["stale"] or r["gaps"])),
                                helped=int(len(r["missing"]) < len(base["missing"])),
                                changed=int(bool(r["added"])), bytes=r["bytes"])
            if "both" in r:
                totals[name].update(both=int(r["both"]), unrelated=len(r["unrelated"]))
    return {name: dict(r) for name, r in totals.items()}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    options = ap.add_mutually_exclusive_group()
    options.add_argument("--save", type=Path, help="Write results to a new file")
    options.add_argument("--known", action="store_true", help="Only replay the development examples")
    args = ap.parse_args()
    with package_snapshot(REVISION) as folder:
        cmd = [sys.executable, "-IBS", "-X", "utf8", str(SCRIPT), "--worker"]
        if args.known:
            cmd.append("--known")
        groups = json.loads(subprocess.check_output(cmd, cwd=folder))
    summary = {}
    for label, cases, _, _ in sets(args.known):
        summary[label] = summarize(cases, groups[label])
        for name, counts in summary[label].items():
            print(label, name, counts)
    data = dict(revision=REVISION, summary=summary, trials=groups)
    if args.save:
        save(args.save, data)
    elif not args.known and data != read(DEST / "scores.json"):
        raise ValueError("Archived results differ")


if __name__ == "__main__":
    if sys.argv[1:] in (["--worker"], ["--worker", "--known"]):
        print(json.dumps(replay("--known" in sys.argv)))
    else:
        main()
