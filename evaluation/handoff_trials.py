"""Prepare counterbalanced, blind, short-answer trials. No model is invoked.

With --batch 1..4, print only that reader's evidence packets and questions.
Default output is the answer key and per-packet measurements. Run separately.
"""
import argparse
from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import random
import re
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from constraint_relay import adaptive
from constraint_relay.engine import Ledger
from constraint_relay.hooks import handle

DIGEST = "11660d92b24579f9ebe546f941ab794f4f952d64423b7b6830c2d2c02de3856e"
CHECK_DIGEST = "12c623252fdda2c28dbc0554e659c9dade1eee0ca770b2f343629bd88ba90c1c"
ARMS = ("offline", "host", "quotes_only", "offline_plus_512")


def deliver(trial, arm, budget):
    """Replay original messages, one compact, then the actual follow-up."""
    enabled = arm in ("host", "quotes_only")
    budget = min(32768, budget + 512) if arm == "offline_plus_512" else budget
    with TemporaryDirectory() as temp:
        project = Path(temp)
        home = project / "state"
        key = (project, "codex", "trial")
        with closing(Ledger(home)) as db:
            if enabled:
                adaptive.update(db, *key[:2], None, "assist", value="host")
            with db.db:
                for i, msg in enumerate(trial["messages"], 1):
                    db.record(*key, msg, str(i))
            pack = db.pack(*key, budget=budget, event="compact", include_turn_only=False)
        followup = handle("codex", "UserPromptSubmit", {
            "session_id": "trial", "cwd": str(project), "prompt": trial["question"],
        }, home, budget=budget).get("hookSpecificOutput", {}).get("additionalContext", "")
    packet = pack.text
    check = pack.coverage.get("assist", {}).get("check", [])
    if arm == "quotes_only":
        # The otherwise identical intervention without the optional check line.
        packet, changes = re.subn(r"\n\[Verify #\d+(?:,#\d+)* [^\n\]]+\]", "", packet)
        assert changes == int(bool(check))
    text = packet + ("\n" + followup if followup else "")
    return text, dict(handoff_bytes=len(packet.encode()), followup_bytes=len(followup.encode()),
                      check=check if arm == "host" else [], sha256=sha256(text.encode()).hexdigest())


def prepare(budget, batch=None, dataset="first", *, matched=False, encoder=None):
    path, digest = ((HERE / "reader_check.json", CHECK_DIGEST) if dataset == "check"
                    else (HERE / "handoff_trials.json", DIGEST))
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    if sha256(raw).hexdigest() != digest:
        raise ValueError("Trial set changed")
    trials = json.loads(raw)
    results, schedule = {}, list(range(len(trials)))
    random.Random(701).shuffle(schedule)
    if matched and (budget != 900 or batch not in (None, 1)):
        raise ValueError("Use batch 1 and the 900-byte stress test with --matched")
    for b in ((1,) if matched else range(1, 5)):
        if batch is not None and batch != b:
            continue
        order = schedule.copy()
        random.Random((714 if matched else 702) + b).shuffle(order)
        rows = []
        for i, trial_id in enumerate(order):
            trial = trials[trial_id]
            arm = ARMS[(schedule.index(trial_id) + b - 1) % 4]
            assert len(trial["rubric"]) == 2
            assert all(1 <= f["source"] <= len(trial["messages"]) for f in trial["rubric"])
            if matched:
                # Post hoc cost control. Round the mean incremental payload
                # of the host arm to the nearest byte, without using scores.
                arm = "offline_matched"
            base = budget + ({"first": 353, "check": 253}[dataset] if matched else 0)
            text, info = deliver(trial, arm, base)
            if encoder is not None:
                info["tokens"] = len(encoder.encode_ordinary(text))
            if batch is not None:
                rows.append(dict(item=i+1, evidence=text, question=trial["question"]))
            else:
                rows.append(dict(item=i+1, trial=trial["id"], arm=arm, **info))
        if batch is not None:
            return rows
        results[str(b)] = rows
    assert all(v == len(trials) for v in Counter(
        r["arm"] for rows in results.values() for r in rows).values())
    return dict(dataset_sha256=digest, base_budget=base, packets=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--budget", type=int, default=900)
    parser.add_argument("--batch", type=int, choices=range(1, 5))
    parser.add_argument("--dataset", choices=("first", "check"), default="first")
    parser.add_argument("--matched", action="store_true", help="Post hoc offline mean byte control")
    parser.add_argument("--tokens", action="store_true", help="Use the local cache described in assist_cost.py")
    options = parser.parse_args()
    enc = None
    if options.tokens:
        from assist_cost import tokenizer
        enc, _ = tokenizer("local")
    print(json.dumps(prepare(options.budget, options.batch, options.dataset,
                             matched=options.matched, encoder=enc), ensure_ascii=False, indent=2))
