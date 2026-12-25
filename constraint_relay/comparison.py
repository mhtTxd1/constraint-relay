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
    observed = []
    # The preview is paired. The optional repeat evidence comes from actual
    # historical receipts only, independent of either preview's current budget.
    for mode in ("classic", "adaptive"):
        trial = replace(prefs, mode=mode, windows=windows if mode == "adaptive" else ())
        # The selector annotates its own copy of every row.
        view = render(sources, [dict(r) for r in rows], budget, safe_json, prefs=trial)
        if mode == "adaptive":
            for row in view.rows:
                old = row.get("recovered_from_turn")
                if old:
                    repeated = row["seq"]
                    through = max(n for n, sent in windows if n < repeated)
                    observed.append(dict(original=old, through=through, repeated=repeated))
        covered = view.pack.coverage
        selections[mode] = {r["seq"] for r in view.rows if r["included"]}
        report[mode] = dict(bytes=view.pack.byte_count, turns=len(selections[mode]),
                            deferred=covered["memory"]["deferred"], omitted=covered["omitted"],
                            repeated=covered["memory"]["repeated"],
                            omitted_required=covered["omitted_required"])
    for mode, other in (("adaptive", "classic"), ("classic", "adaptive")):
        unique = sorted(selections[mode] - selections[other])
        report[mode].update(unique=unique[:16], unique_count=len(unique))
    report["observed"] = dict(preparations=len(windows), reassertions=observed)
    return report


def related_turns(project, home, agent, session, query, stamp):
    """Offer only references into the open, unchanged session. No stored queries."""
    from .mcp import _hidden, _visible, _within_bounds
    from .topics import related
    if (not isinstance(query, str) or not 1 <= len(query.strip()) <= 128
            or not query.isprintable() or not isinstance(stamp, str) or not stamp):
        raise ValueError("Invalid search")
    with existing_ledger((Path(home) / "ledger.sqlite3").resolve()) as db:
        ledger = Ledger.reader(db)
        sid = ledger.session(project, agent, session)
        if not sid or stamp != session_stamp(db, profile(db, project_key(project), agent).stamp, sid):
            raise ChangedMemory("Session or preferences changed")
        if _hidden(query):
            return {"turns": []}
        if not _within_bounds(db, sid):
            return {"turns": [], "reason": "archive_limit"}
        sources, rows = ledger._history(sid, False, None)
    groups, _ = _visible(sources, rows)
    return {"turns": related(groups, query, 8, sources)[:8]}
