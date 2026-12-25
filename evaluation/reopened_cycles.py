"""Exhaustively replay short, valid control sequences on one reopened goal.

    python -B -X utf8 evaluation/reopened_cycles.py

This is a deterministic developer regression check. The two languages and
the command variants are correlated. These are not independent user sessions
and this check does not measure model behavior or natural-language recall.
"""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from constraint_relay.continuity import reconcile
from constraint_relay.engine import clauses, package_scope, scope_contains


CASES = (
    ("Build a red selector.", "Cancel the red selector.", "Restore the original red selector.",
     "Cancel the red selector and add a map.", "add a map.",
     "Pause the red selector.", "Resume the red selector.", "The red selector is done.",
     "I built the red selector."),
    ("开发搜索建议。", "取消搜索建议。", "恢复原来的搜索建议。", "取消搜索建议，添加地图。", "添加地图。",
     "暂停搜索建议。", "继续搜索建议。", "搜索建议已完成。", "我把搜索建议做完了。"),
)
TRANSITIONS = {
    "active": {"cancel": "cancelled", "pause": "paused", "done": "closed", "personal": "closed"},
    "paused": {"cancel": "cancelled", "pause": "paused", "resume": "active"},
    "cancelled": {"restore": "active"},
    "closed": {},
}


def sequences(state="active", controls=(), depth=6):
    if not depth:
        return
    for event, new in (("continue", state), *TRANSITIONS[state].items()):
        path = (*controls, event)
        yield new, path
        yield from sequences(new, path, depth - 1)


def replay(messages):
    sources, rows = [], []
    for seq, text in enumerate(messages, 1):
        sources.append(dict(seq=seq, id=seq, body=text, turn_id=str(seq)))
        for start, stop, body, kind, slot, value, temporary in clauses(text):
            rows.append(dict(seq=seq, source_id=seq, start=start, stop=stop, body=body,
                             kind=kind, slot=slot, value=value, turn_only=temporary))
    return reconcile(sources, rows, False, None, package_scope, scope_contains)


def check(messages, state, sibling, last):
    rows = replay(messages)
    goal = rows[0]
    active = [r for r in rows if r["state"] == "active"]
    expected = []
    if state in ("active", "paused"):
        expected.append((1, messages[0]))
    if sibling:
        expected.append((2, sibling))
    expected.append((last, messages[last - 1]))
    actual = [(r["seq"], r["body"]) for r in active]
    assert expected == actual, (messages, state, expected, actual)
    assert goal.get("paused_by") == (last if state == "paused" else None), messages
    assert goal.get("cancelled_by") == (last if state == "cancelled" else None), messages
    assert goal.get("closed_by_user") == (last if state == "closed" else None), messages
    for r in rows:
        if "replaced_by" in r:
            assert r["seq"] < r["replaced_by"] <= len(messages), messages
        if r["state"] == "active":
            assert messages[r["seq"] - 1][r["start"]:r["stop"]] == r["body"], messages


def run():
    cases = 0
    for goal, cancel, restore, both, other, pause, resume, done, personal in CASES:
        commands = {"cancel": cancel, "restore": restore, "pause": pause, "resume": resume,
                    "done": done, "personal": personal, "continue": "Continue."}
        for withdrawal, sibling in ((cancel, None), (both, other)):
            for state, path in sequences():
                messages = (goal, withdrawal, restore, *(commands[k] for k in path))
                last = max([3] + [i for i, key in enumerate(path, 4) if key != "continue"])
                check(messages, state, sibling, last)
                cases += 1
    return {"synthetic_replays": cases, "languages": ["en", "zh"], "max_edits": 6}


if __name__ == "__main__":
    if not __debug__:
        sys.exit("Run with Python assertions enabled.")
    print(json.dumps(run()))
