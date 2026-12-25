"""Independent questions about omitted details, replayed through the Codex handler.

Run python -B evaluation/explicit_questions.py in a full checkout. No model.
This isolates retrieval after a preparation. See codex_native_lookback.py for
an end-to-end probe with a real host and a scripted loopback provider.
"""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

SCRIPT = Path(__file__).resolve()


def replay(cases, *, assisted=False, allow_prepared=False):
    from constraint_relay.engine import Ledger
    from constraint_relay.hooks import handle
    outcomes = []
    with TemporaryDirectory() as tmp, closing(Ledger(Path(tmp) / "state")) as db:
        db.db.execute("PRAGMA synchronous=OFF")
        if assisted:
            from constraint_relay.adaptive import update
            update(db, tmp, "codex", None, "assist", value="host")
        prepared = []
        for i, case in enumerate(cases, 1):
            key = tmp, "codex", f"example-{i}"
            fact = case["fact"]
            db.record(*key, fact)
            for k in range(12):
                db.record(*key, f"Never edit the archived experiment folder sample_{k} from the previous sprint.")
            pack = db.pack(*key, budget=900, event="compact", include_turn_only=False)
            included = any(n == 1 for n, a, b in pack.coverage["spans"])
            if included:
                prepared.append(i)
            if not pack.text or (included and not (assisted or allow_prepared)):
                raise ValueError(f"Fixture {i} has no omission to recover")
            for line in case["later"]:
                db.record(*key, line)
            payload = dict(cwd=tmp, session_id=key[2], prompt=case["ask"], turn_id=f"q-{i}")
            output = handle("codex", "UserPromptSubmit", payload, db.home, budget=900)
            if not output:
                outcomes.append("miss" if case["want"] else "silent")
                continue
            text = output["hookSpecificOutput"]["additionalContext"]
            exact = (len(text.encode()) <= 900 and len(text.splitlines()) == 2
                     and json.loads(text.splitlines()[1]) == {"turn": 1, "quote": fact})
            outcomes.append(("hit" if exact else "wrong") if case["want"] else "unwanted")
    if assisted or allow_prepared:
        return dict(cases=outcomes, already_in_compact=prepared)
    return outcomes


def run(target, raw):
    from context_holdout import snapshot
    worker = """
import json, sys, runpy
sys.path.insert(0, sys.argv[2])
main = runpy.run_path(sys.argv[1])['replay']
print(json.dumps(main(json.load(sys.stdin.buffer), assisted=sys.argv[3]=="assisted")))
"""
    with TemporaryDirectory() as tmp:
        snapshot("current" if target == "assisted" else target, Path(tmp))
        return json.loads(subprocess.check_output(
            [sys.executable, "-IBS", "-X", "utf8", "-c", worker, str(SCRIPT), tmp, target],
            cwd=tmp, input=raw))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=["zh", "en", "both", "transfer", "confirmation", "all"], default="both")
    parser.add_argument("--target", choices=["current", "lookback0", "both", "assisted"], default="both")
    args = parser.parse_args()
    report = {}
    suites = {"both": ("zh", "en"), "all": ("zh", "en", "transfer", "confirmation")}
    for lang in suites.get(args.suite, (args.suite,)):
        raw = (SCRIPT.parent / f"fixtures/questions_{lang}.json").read_bytes().replace(b"\r\n", b"\n")
        cases = json.loads(raw)
        count = {"transfer": 20, "confirmation": 24}.get(lang, 16)
        if len(cases) != 2 * count or sum(c["want"] is True for c in cases) != count:
            raise ValueError(f"Expected {count} recall and {count} abstention cases")
        if not all(set(c) == {"fact", "later", "ask", "want"} and type(c["want"]) is bool
                   and isinstance(c["later"], list) and c["ask"].strip() and c["fact"].strip()
                   for c in cases):
            raise ValueError("Unexpected case schema")
        row = report[lang] = dict(sha256=hashlib.sha256(raw).hexdigest())
        for target in (("lookback0", "current") if args.target == "both" else (args.target,)):
            output = run(target, raw)
            results = output["cases"] if target == "assisted" else output
            row[target] = {k: results.count(k) for k in ("hit", "miss", "wrong", "unwanted", "silent")}
            row[target]["cases"] = results
            if target == "assisted":
                row[target]["already_in_compact"] = output["already_in_compact"]
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    sys.path.insert(0, str(SCRIPT.parent))
    main()
