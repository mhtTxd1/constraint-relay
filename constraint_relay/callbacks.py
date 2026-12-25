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


def mark(project_id, agent, session, event, event_id=None):
    """An archived session name changes. Keep the pre-clear event scope."""
    identity = [project_id, agent, session, event, str(event_id) if event_id else None]
    return hashlib.sha256(json.dumps(identity, separators=(",", ":")).encode()).digest()


def accept(db, sid, fingerprint):
    """Serialize with the corresponding handoff/clear in one write transaction."""
    if db.execute("SELECT 1 FROM hook_marks WHERE mark=? LIMIT 1", (fingerprint,)).fetchone():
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


def deliverable(ledger, key, capture, pack):
    """An inline lookup may have yielded to a newer prompt or a clear."""
    db = ledger.db
    db.execute("BEGIN")
    try:
        sid = ledger.session(*key)
        if not is_current(db, sid, capture):
            return False
        receipt = latest(db, sid)
        if not receipt or receipt[0] != pack.delivery_id:
            return False
        if pack.coverage.get("assist", {}).get("added_bytes"):
            prefs = ledger.preferences(*key[:2], sid)
            if prefs.assist != "host" or prefs.stamp != pack.preference_revision:
                return False
        return True
    finally:
        db.execute("ROLLBACK")
