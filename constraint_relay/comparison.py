"""Paired, read-only estimates on one user's current conversation.

The historical deliveries stay untouched. Do not assign a quality score to
fewer bytes, and do not claim the host or the model read a prepared quote.
"""
from dataclasses import replace
from pathlib import Path

from .adaptive import ChangedMemory, _handoff_windows, profile, session_stamp
from .brief import render
from .storage import existing_ledger
from .engine import Ledger, project_key, safe_json


def compare(project, home, agent, session, budget, *, stamp=None):
    """Try both modes against the same immutable source snapshot."""
    path = (Path(home) / "ledger.sqlite3").resolve()
    if type(budget) is not int or not 900 <= budget <= 32768 or not path.is_file():
        raise ValueError("Choose an existing conversation and a valid budget")
    with existing_ledger(path) as db:
        ledger = Ledger.reader(db)
        sid = ledger.session(project, agent, session)
        if sid is None:
            raise ValueError("Unknown session")
        prefs = profile(db, project_key(project), agent)
        if stamp is not None and stamp != session_stamp(db, prefs.stamp, sid):
            raise ChangedMemory("Session or preferences changed")
        windows = _handoff_windows(db, sid)
        sources, rows = ledger._history(sid, False, None)
    report = {"budget": budget, "through": sources[-1]["seq"] if sources else 0}
    selections = {}
    for mode in ("classic", "adaptive"):
        trial = replace(prefs, mode=mode, windows=windows if mode == "adaptive" else ())
        # The selector annotates its own copy of every row.
        view = render(sources, [dict(r) for r in rows], budget, safe_json, prefs=trial)
        covered = view.pack.coverage
        selections[mode] = {r["seq"] for r in view.rows if r["included"]}
        report[mode] = dict(bytes=view.pack.byte_count, turns=len(selections[mode]),
                            deferred=covered["memory"]["deferred"], omitted=covered["omitted"],
                            repeated=covered["memory"]["repeated"],
                            omitted_required=covered["omitted_required"])
    for mode, other in (("adaptive", "classic"), ("classic", "adaptive")):
        unique = sorted(selections[mode] - selections[other])
        report[mode].update(unique=unique[:16], unique_count=len(unique))
    return report
