"""Rebuild isolated v0.7 / candidate packets. See protocol.md. No models or downloads.

    python -B evaluation/blind08/replay.py --tokens off
    python -B evaluation/blind08/replay.py --tokens local --out .cache/reading
    python -B evaluation/blind08/replay.py --current
"""
import argparse
from collections import Counter, defaultdict
from contextlib import closing, contextmanager
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import random
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PREVIOUS = "a69cf0e51e7e614aedc3601cf11b9367562dbf6f"
ARMS = ("previous_host", "off", "host", "room", "compact", "matched")
SETS = ("field-context", "field-questions", "quiet-questions", "single-blind")
CONTINUATION = ("continuation-context", "continuation-pairs", "continuation-quiet", "continuation-one")


def load_sets(repeat=False):
    folder = HERE / "repeat" if repeat else HERE
    protocol = (folder / "protocol.md").read_text(encoding="utf8")
    sets = {}
    for name, stem in zip(SETS, CONTINUATION if repeat else SETS, strict=True):
        filename = stem + ".json"
        raw = (folder / filename).read_bytes().replace(b"\r\n", b"\n")
        digest = sha256(raw).hexdigest()
        if not any(line.startswith("| " + filename + " |") and digest in line
                   for line in protocol.splitlines()):
            raise ValueError("Unexpected fixture digest: " + filename)
        sets[name] = json.loads(raw)
    return sets


def size(text):
    return len(text.encode("utf8"))


def inputs(case, db, root, name, budget, compact):
    """Capture, compact, add intervening turns, then run the actual prompt hook."""
    from constraint_relay.hooks import handle
    key = root, "codex", name
    for i, msg in enumerate(case["messages"], 1):
        db.record(*key, msg, str(i))
    pack = db.pack(*key, budget, "compact", include_turn_only=False)
    for msg in case.get("later", ()):
        db.record(*key, msg)
    payload = dict(cwd=str(root), session_id=name, prompt=case["question"])
    output = handle("codex", "UserPromptSubmit", payload, db.home, budget)
    follow = output.get("hookSpecificOutput", {}).get("additionalContext", "")
    packet = pack.text
    if compact:
        from constraint_relay.projection import canonical
        packet = canonical(packet)
    sources = {i: t for i, t in enumerate(case["messages"], 1)}
    pieces = defaultdict(str)
    for line in packet.split("\n"):
        if line.startswith("{"):
            row = json.loads(line)
            turn, quote = row["turn"], row["quote"]
            if quote not in sources[turn]:
                raise ValueError("Foreign quote in packet")
            pieces[turn] += quote
    full = {n for n, text in pieces.items() if text.strip() == sources[n].strip()}
    extra = set()
    for line in follow.split("\n"):
        if line.startswith("{"):
            row = json.loads(line)
            n = row["turn"]
            if row["quote"] != sources.get(n):
                raise ValueError("Foreign or partial quote in a supplement")
            extra.add(n)
    detail = pack.coverage.get("assist", {})
    # The direct, single-detail path is independent of the host-review budget.
    payload = pack.text + ("\n" + follow if follow else "")
    return dict(handoff=pack.text, followup=follow,
                handoff_bytes=pack.byte_count, followup_bytes=size(follow),
                bytes=pack.byte_count + size(follow), review_bytes=detail.get("added_bytes", 0),
                before=sorted(full), extra=sorted(extra),
                raw_digest=sha256(packet.encode()).hexdigest(),
                sha256=sha256(payload.encode()).hexdigest())


def packets(cases, mode, budget):
    from constraint_relay import adaptive
    from constraint_relay.engine import Ledger
    with TemporaryDirectory() as temp:
        root = Path(temp)
        with closing(Ledger(root / "state")) as db:
            db.db.execute("PRAGMA synchronous=NORMAL")
            if mode in ("host", "compact"):
                adaptive.update(db, root, "codex", None, "assist", value="host")
            if mode == "compact":
                adaptive.update(db, root, "codex", None, "quotes", value="compact")
            return [inputs(case, db, root, f"trial-{i}", budget, mode == "compact")
                    for i, case in enumerate(cases)]


def context(data):
    import context_holdout as judge
    from constraint_relay.engine import Ledger
    result = {}
    for setting in ("authored", "3600"):
        totals, records = Counter(), {}
        with TemporaryDirectory() as folder:
            root = Path(folder)
            with closing(Ledger(root / "state")) as db:
                db.db.execute("PRAGMA synchronous=NORMAL")
                for case in data["cases"]:
                    if setting != "authored":
                        case = dict(case, budget=int(setting))
                    report = []
                    scores = judge.replay(db, root, case, data["history"][case["lang"]], report)
                    if case["id"] in records:
                        raise ValueError("Duplicate case id")
                    records[case["id"]] = report
                    totals.update(scores)
                    totals["sessions_passed"] += int(scores["passed"] == scores["handoffs"] > 0)
        result[setting] = dict(totals=totals, records=records)
    return result


def worker(old, repeat):
    # The subprocess runs isolated inside a Git archive of one package.
    sys.path[:0] = [str(Path.cwd()), str(HERE.parent)]
    from explicit_questions import replay
    data = load_sets(repeat)
    seen = data["field-questions"]
    single = {}
    variants, quiet = {}, {}
    for mode in ("off", "host"):
        result = replay(data["single-blind"], assisted=mode == "host", allow_prepared=repeat)
        cases = result["cases"] if isinstance(result, dict) else result
        single[mode] = dict(results=cases, totals=Counter(cases),
                            prepared=result.get("already_in_compact", []) if isinstance(result, dict) else [])
    for base in (900, 3600):
        for mode in ("off", "host"):
            quiet[mode + str(base)] = packets(data["quiet-questions"], mode, base)
            variants[mode + str(base)] = packets(seen, mode, base)
        if not old:
            variants["compact" + str(base)] = packets(seen, "compact", base)
    matched = None
    if not old:
        delta = sum(a["bytes"] - b["bytes"] for a, b in
                    zip(variants["host900"], variants["off900"], strict=True))
        matched = 900 + min(512, max(0, round(delta / len(seen))))
        variants["matched900"] = packets(seen, "off", matched)
        variants["room900"] = packets(seen, "off", 1412)
    return dict(single=single, context=context(data["field-context"]), quiet=quiet,
                questions=variants, matched_budget=matched)


@contextmanager
def package_snapshot(revision):
    with TemporaryDirectory(prefix="relay-replay-") as tmp:
        target = Path(tmp)
        package = target / "constraint_relay"
        package.mkdir()
        if revision == "current":
            for path in (ROOT / "constraint_relay").glob("*.py"):
                (package / path.name).write_bytes(path.read_bytes())
        else:
            if not re.fullmatch("[0-9a-f]{40}", revision):
                raise ValueError("Use a full commit ID")
            raw = subprocess.check_output(["git", "archive", "--format=zip", revision, "--", package.name],
                                          cwd=ROOT)
            with ZipFile(BytesIO(raw)) as files:
                if files.comment.decode() != revision:
                    raise ValueError("Unexpected archive revision")
                for name in files.namelist():
                    if re.fullmatch(r"constraint_relay/[a-zA-Z_0-9]+\.py", name):
                        (target / name).write_bytes(files.read(name))
        if not (package / "engine.py").is_file():
            raise ValueError("Incomplete package snapshot")
        yield tmp


def run(revision, old, repeat=False):
    with package_snapshot(revision) as tmp:
        command = [sys.executable, "-I", "-B", "-S", "-X", "utf8", str(Path(__file__).resolve()),
                   "--worker", "previous" if old else "candidate", "repeat" if repeat else "first"]
        return json.loads(subprocess.check_output(command, cwd=tmp))


def summarize(cases, packets, enc, *, quiet=False):
    counts, outcomes = Counter(), []
    for case, packet in zip(cases, packets, strict=True):
        before, extra = set(packet["before"]), set(packet["extra"])
        target = {ref["source"] for ref in case.get("rubric", [])}
        if not quiet and (len(case["rubric"]) != 2 or any(type(n) is not int or
                not 1 <= n <= len(case["messages"]) for n in target)):
            raise ValueError("Invalid source reference")
        body, follow = packet["handoff"], packet["followup"]
        if packet["handoff_bytes"] != size(body):
            raise ValueError("Incorrect receipt length")
        if enc:
            packet["tokens"] = sum(len(enc.encode_ordinary(text)) for text in (body, follow))
            counts["tokens"] += packet["tokens"]
        counts.update(cases=1, followups=int(bool(follow)), bytes=packet["bytes"],
                      handoff_bytes=size(body), followup_bytes=size(follow),
                      review_bytes=packet["review_bytes"])
        outcomes.append({k: v for k, v in packet.items() if k not in ("handoff", "followup")})
        if quiet:
            counts["unwanted"] += int(bool(follow))
            continue
        counts.update(required=len(target), initial=len(target & before),
                      both_initial=int(target <= before), recalled=len((extra - before) & target),
                      found=len(target & (before | extra)), both=int(target <= (before | extra)),
                      other=len(extra - target), only_other=int(bool(follow) and not extra & target))
    return dict(totals=counts, records=outcomes)


def batches(cases, variants):
    schedule = list(range(len(cases)))
    random.Random(8026).shuffle(schedule)
    answer_key, readers = {}, {}
    for reader in range(len(ARMS)):
        order = schedule.copy()
        random.Random(8126 + reader).shuffle(order)
        rows, anonymous = [], []
        for item, n in enumerate(order, 1):
            arm = ARMS[(schedule.index(n) + reader) % len(ARMS)]
            p = variants[arm][n]
            evidence = p["handoff"] + ("\n" + p["followup"] if p["followup"] else "")
            anonymous.append(dict(item=item, question=cases[n]["question"], evidence=evidence))
            rows.append(dict(item=item, trial=cases[n]["id"], arm=arm, sha256=p["sha256"]))
        readers[str(reader+1)] = anonymous
        answer_key[str(reader+1)] = rows
    return answer_key, readers


def compare(previous, now, enc, repeat=False):
    from context_holdout import delta
    sets = load_sets(repeat)
    data = sets["field-questions"]
    arms = {"previous_host": previous["questions"]["host900"]}
    arms.update({arm: now["questions"][arm + "900"] for arm in ARMS[1:]})
    changed = {}
    for base in ("900", "3600"):
        n = 0
        for first, second in zip(now["questions"]["host"+base], now["questions"]["compact"+base], strict=True):
            for name in ("raw_digest", "before", "extra", "review_bytes", "followup"):
                if first[name] != second[name]:
                    raise ValueError("Compact transport mismatch: " + name)
            n += first["sha256"] != second["sha256"]
        changed[base] = n
    for result in (previous, now):
        for name, packets in result["questions"].items():
            result["questions"][name] = summarize(data, packets, enc)
        for name, packets in result["quiet"].items():
            result["quiet"][name] = summarize(sets["quiet-questions"], packets, enc, quiet=True)
    def checkpoints(result, setting):
        return [point for session in result["context"][setting]["records"].values() for point in session]
    paired = {s: delta(checkpoints(previous, s), checkpoints(now, s)) for s in now["context"]}
    key, readers = batches(data, arms)
    return dict(previous=previous, candidate=now, context_delta=paired, changed=changed, readers=key), readers


def dump(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8", newline="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--current", action="store_true", help="Test working Python source against the reference")
    parser.add_argument("--repeat", action="store_true", help="Use the independent follow-up fixtures and revision")
    parser.add_argument("--out", type=Path, help="A new directory for the report, hashes and anonymous reader inputs")
    parser.add_argument("--tokens", choices=("off", "local", "auto"), default="off")
    args = parser.parse_args()
    folder = HERE / "repeat" if args.repeat else HERE
    revision = "current" if args.current else (folder / "candidate.txt").read_text("ascii").strip()
    previous, now = run(PREVIOUS, True, args.repeat), run(revision, False, args.repeat)
    sys.path.insert(0, str(HERE.parent))
    from assist_cost import tokenizer
    enc, info = tokenizer(args.tokens)
    report, inputs = compare(previous, now, enc, args.repeat)
    report.update(reference=PREVIOUS, revision=revision, tokenizer=info)
    if args.repeat:
        report["repeat"] = True
    for label in ("previous", "candidate"):
        for suite in ("context", "single", "quiet", "questions"):
            for arm, row in report[label][suite].items():
                print(label, suite, arm, json.dumps(row["totals"]))
    print("Matched budget", report["candidate"]["matched_budget"])
    print("Paired context checks", report["context_delta"])
    print("Projected", report["changed"])
    if args.out:
        args.out.mkdir(parents=True, exist_ok=False)
        dump(args.out / "report.json", report)
        for index, batch in inputs.items():
            dump(args.out / ("reader-" + index + ".json"), batch)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        print(json.dumps(worker(sys.argv[2] == "previous", sys.argv[3:] == ["repeat"]), ensure_ascii=False))
    else:
        main()
