"""Bind an in-flight hook to its own prompt and prepared handoff.

All identifiers here stay in SQLite or in the current process. No new copy
of a message or of an event payload goes into the deduplication index.
"""
from collections import namedtuple
import hashlib
import json


Capture = namedtuple("Capture", "seq generation fresh")


def bind(db, sid, seq):
    """Direct local calls may still give a sequence number, hooks pass a Capture."""
    if type(seq) is int:
        row = db.execute("SELECT generation FROM hook_generations WHERE session_id=?", (sid,)).fetchone()
        return Capture(seq, row[0], False) if row else None
    return seq


def is_current(db, sid, capture):
    """Call inside the snapshot that reads or consumes the matching event."""
    if not capture:
        return False
    row = db.execute("""SELECT generation, (SELECT max(seq) FROM sources WHERE session_id=?)
                        FROM hook_generations WHERE session_id=?""", (sid, sid)).fetchone()
    return bool(row and row[0] and row[0] == capture.generation and row[1] == capture.seq)


def same_lifetime(ledger, key, capture):
    """A just-prepared pack must not cross a forget or clear on its way out.

    A new prompt in the same lifetime does not revoke a committed handoff.
    Otherwise that prompt and the previous one could both miss the restore.
    """
    from .engine import project_key
    project, agent, session = key
    return ledger.db.execute("""SELECT 1 FROM sessions s JOIN hook_generations g ON g.session_id=s.id
        WHERE s.project=? AND s.agent=? AND s.session=? AND g.generation=?""",
        (project_key(project), agent, session, capture.generation)).fetchone() is not None


def mark(project_id, agent, session, event, event_id=None):
    """An archived session name changes. Keep the pre-clear event scope."""
    identity = [project_id, agent, session, event, str(event_id) if event_id else None]
    return hashlib.sha256(json.dumps(identity, separators=(",", ":")).encode()).digest()


def seen(db, fingerprint):
    return db.execute("SELECT 1 FROM hook_marks WHERE mark=? LIMIT 1", (fingerprint,)).fetchone() is not None


def accept(db, sid, fingerprint):
    """Serialize with the corresponding handoff/clear in one write transaction."""
    if seen(db, fingerprint):
        return False
    db.execute("INSERT INTO hook_marks(session_id,mark) VALUES(?,?)", (sid, fingerprint))
    return True


def archived(db, scope, event_key):
    # One index entry per clear. Source event keys stay in the old session.
    return db.execute("""SELECT 1 FROM hook_marks h CROSS JOIN sources s
                         WHERE h.mark=? AND s.session_id=h.session_id AND s.event_key=?
                         LIMIT 1""", (scope, event_key)).fetchone() is not None


def latest(db, sid):
    """Only host preparations, never manual previews or unrelated sessions."""
    return db.execute("""SELECT id,seq,event,coverage FROM deliveries WHERE session_id=?
                         AND event IN ('compact','resume','SessionStart','UserPromptSubmit')
                         ORDER BY id DESC LIMIT 1""", (sid,)).fetchone()


def boundary(end, raw):
    """Gemini records a live prompt before delivering the previous history."""
    try:
        value = json.loads(raw).get("compacted_through", end)
        if type(value) is int and 0 < value <= end:
            return value
    except (TypeError, AttributeError, ValueError, RecursionError):
        pass
    return None


def may_recall_turn(ledger, key, capture, turn):
    """Only reject impossible exact lookups. Recall rechecks any possible match."""
    from .adaptive import receipt_turns
    if not 0 < turn < capture.seq:
        return False
    db = ledger.db
    db.execute("BEGIN")
    try:
        sid = ledger.session(*key)
        if not is_current(db, sid, capture):
            return False
        receipt = latest(db, sid)
        if not receipt:
            return False
        _, end, _, raw = receipt
        prepared = receipt_turns(end, raw)
        through = boundary(end, raw) if prepared is not None else None
        return through is not None and turn <= through and turn not in prepared
    finally:
        db.execute("ROLLBACK")


def unchanged(ledger, key, capture, receipt, prefs, sources, version):
    """An unrelated project's write is no reason to drop a valid match.

    The caller holds a new read or write transaction after the lookup. Recheck
    the original inputs if another connection committed while we searched.
    """
    db = ledger.db
    if db.execute("PRAGMA data_version").fetchone()[0] == version:
        return True
    sid = ledger.session(*key)
    if not is_current(db, sid, capture) or latest(db, sid) != receipt:
        return False
    fresh = ledger.preferences(*key[:2])
    return (fresh.stamp == prefs.stamp and fresh.assist == prefs.assist
            and ledger._history_change(sid, sources) == "unchanged")


Draft = namedtuple("Draft", "sid capture sources view prefs")


def _pending(db, sid, capture):
    pending = db.execute("""SELECT b.through_seq FROM compression_pending p
        LEFT JOIN compression_boundaries b USING(session_id) WHERE p.session_id=?""", (sid,)).fetchone()
    if not pending or not is_current(db, sid, capture):
        return None
    # A marker from v0.7 did not record its watermark. Only a freshly
    # appended head may consume it, never the retry of a previous event.
    through = pending[0] if pending[0] is not None else capture.seq - 1
    return through if 0 < through < capture.seq else None


def gemini_prompt(ledger, key, capture, budget, supplement, question=None):
    """Prepare without a write lock. Claim the boundary and any extra bytes together."""
    db = ledger.db
    version = db.execute("PRAGMA data_version").fetchone()[0]
    db.execute("BEGIN")
    try:
        sid = ledger.session(*key)
        through = _pending(db, sid, capture)
        if through is None:
            return None
        from .engine import render, safe_json
        prefs = ledger.preferences(*key[:2], sid)
        sources, rows = ledger._history(sid, False, None, snapshot=(0, None))
        requested = None
        if question and prefs.mode == "adaptive":
            from .lookback import inline_turn
            requested = inline_turn(db, sid, capture.seq, question, sources, rows, prefs, through)
        view = render(sources, rows, budget, safe_json, False, capture.seq, prefs, True,
                      requested_turn=requested)
        view.pack.coverage["compacted_through"] = through
        extra = None
        if supplement and view.pack.text and prefs.assist == "host":
            extra = supplement(Draft(sid, capture, sources, view, prefs))
    finally:
        db.execute("ROLLBACK")

    with ledger._writer():
        if db.execute("PRAGMA data_version").fetchone()[0] != version:
            # New prompt wins and can still see the unconsumed marker. A
            # clear or a resume may have legitimately consumed it instead.
            if (sid != ledger.session(*key) or _pending(db, sid, capture) != through
                    or ledger._history_change(sid, sources) != "unchanged"):
                return None
            fresh = ledger.preferences(*key[:2], sid)
            if fresh.stamp != prefs.stamp or fresh.assist != prefs.assist:
                # Keep the ordinary restore on an opt-out, but never send
                # or charge for a supplement chosen with stale preferences.
                db.execute("DELETE FROM compression_pending WHERE session_id=?", (sid,))
                return ledger.pack(*key, budget, "compact", exclude_seq=capture.seq,
                                   include_turn_only=False, compacted_through=through)
        db.execute("DELETE FROM compression_pending WHERE session_id=?", (sid,))
        pack = ledger._deliver(sid, "compact", view)
        if extra:
            text, turns = extra
            pack.supplement = "\n" + text
            db.execute("INSERT INTO assist_reads VALUES(?,?,?,?)",
                       (pack.delivery_id, capture.seq, safe_json(turns), len(pack.supplement.encode())))
        return pack
