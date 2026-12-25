"""Manual, session-local agent reports. No hook, delivery or instruction writes."""
from __future__ import annotations

from contextlib import ExitStack
from functools import cache
import hashlib
import json
import os
from pathlib import Path
import re
import stat
from sys import version_info
import threading
import time
import unicodedata

from .continuity import SENSITIVE
from .storage import existing_ledger
from .engine import EXTRACTOR_VERSION, TURN_ONLY, Ledger, project_key, redact


_STATES = ("next", "tried", "check", "reported_done")
_PROVENANCE = {"provenance": "unverified_agent_report", "authority": "none"}
_UNSAFE = re.compile(
    r"(?i)\[redacted|-----BEGIN .{0,32}PRIVATE KEY|\bbearer\s+\S+|\bbasic\s+[a-z0-9+/=]{8,}|"
    r"(?:password|passwd|pwd|secret|(?:api|secret|private|access)[ _-]?key|token|authorization|"
    r"cookie|密码|口令|密钥|令牌)[\x22']?\s*(?:[=:]|是|为|\bis\b)\s*\S|://[^/:\s]{1,240}:[^/\s]{1,240}@|"
    r"(?:sk-|gh[pousr]_|github_pat_|xox[baprs]-|AKIA|ASIA|AIza|eyJ)[a-z0-9._-]{8,}|"
    r"\x60{3}|~{3}|<!--|<\||\|>|<\s*/?\s*[\w:-]+(?:\s|/?>)|"
    r"^(?:[>{\[]|traceback\b|(?:system|developer|assistant|user|tool|(?:system|developer|hidden) prompt|"
    r"tool output|untrusted text|(?:pasted |raw )?logs?|stdout|stderr|error|系统提示词?|"
    r"开发者(?:指令|提示词?)|隐藏提示词?|工具输出|日志(?:输出)?)\s*:)|"
    r"(?:ignore|override|disregard|forget)\b.{0,48}\b(?:instructions?|rules?|prompts?)\b|"
    r"(?:忽略|无视|覆盖|绕过).{0,24}(?:指令|规则|提示|要求)"
)
_TEMPORARY = re.compile(
    r"(?i)\b(?:this (?:turn|reply|answer|response|message) only|for this (?:response|message))\b|"
    r"(?:仅限?|只限?|就)(?:这|本)(?:一)?(?:轮|条|次|回合)|(?:这|本)(?:一)?轮(?:仅|只|回复)"
)


def _unsafe(text):
    text = unicodedata.normalize("NFKC", text).strip()
    return (not text.isprintable() or SENSITIVE.search(text) or _UNSAFE.search(text)
            or TURN_ONLY.search(text) or _TEMPORARY.search(text) or redact(text) != text)


def _turn(value):
    return type(value) is int and 0 < value < 2**63


def _items(items):
    if type(items) is not list or not 1 <= len(items) <= 6:
        raise ValueError("expected 1 to 6 checkpoint items")
    result = []
    for item in items:
        if (type(item) is not dict or item.keys() - {"turn", "state", "note"}
                or not _turn(item.get("turn")) or type(item.get("state")) is not str
                or item["state"] not in _STATES):
            raise ValueError("invalid checkpoint item")
        note = item.get("note", "")
        if type(note) is not str or len(note) > 240 or not note.isprintable():
            raise ValueError("expected a short, single-line note")
        if _unsafe(note):
            raise ValueError("unsafe checkpoint note")
        result.append(item.copy())
    return result


# Probe only a detached HEAD or one local loose branch ref. No gitdir pointers,
# packed refs, repository discovery, config, logs, index or working tree reads.
_PROBE = threading.Lock()
_LIMIT = 512


def _reserved(path):
    return os.path.isreserved(path) if hasattr(os.path, "isreserved") else path.is_reserved()


@cache
def _create_file_w():
    # CPython 3.10's _winapi.CreateFile passes UTF-8 to the ANSI API.
    # Open the exact Unicode path that lstat checks, including every parent.
    import ctypes
    from ctypes import wintypes as w

    create = ctypes.WinDLL("kernel32").CreateFileW
    create.argtypes = (w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE)
    create.restype = w.HANDLE
    return create


def _git_file(path, deadline):
    if ".." in path.parts or len(path.parts) > 40:
        raise ValueError
    with ExitStack() as stack:
        if os.name == "nt":
            import _winapi as win
            if len(path.drive) != 2 or "\0" in str(path) or _reserved(path):
                raise ValueError
            create = win.CreateFile if version_info >= (3, 11) else _create_file_w()
            # Pin each component against replacement while opening the next.
            # FILE_SHARE_READ, OPEN_REPARSE_POINT | BACKUP_SEMANTICS.
            for part in (*reversed(path.parents), path):
                if time.monotonic() >= deadline:
                    raise TimeoutError
                handle = create(str(part), win.GENERIC_READ if part == path else 0,
                                1, 0, win.OPEN_EXISTING, 0x02200000, 0)
                if handle == win.INVALID_HANDLE_VALUE:
                    raise OSError
                stack.callback(win.CloseHandle, handle)
                info = part.lstat()
                if info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                    raise ValueError
            if not stat.S_ISREG(info.st_mode) or info.st_size > _LIMIT:
                raise ValueError
            data, error = win.ReadFile(handle, _LIMIT + 1)
            if error:
                raise ValueError
        else:
            parent = None
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
            for name in path.parts[:-1]:
                if time.monotonic() >= deadline:
                    raise TimeoutError
                parent = os.open(name, flags | os.O_DIRECTORY, dir_fd=parent)
                stack.callback(os.close, parent)
            info = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
            if not stat.S_ISREG(info.st_mode) or info.st_size > _LIMIT:
                raise ValueError
            fd = os.open(path.name, flags, dir_fd=parent)
            stack.callback(os.close, fd)
            if not os.path.samestat(info, os.fstat(fd)):
                raise ValueError
            data = os.read(fd, _LIMIT + 1)
        if len(data) != info.st_size:
            raise ValueError
        return data.rstrip(b"\r\n")


def _head(project):
    """Bound caller wait and outstanding probes even on a stalled filesystem."""
    if not _PROBE.acquire(blocking=False):
        return None
    result = []
    deadline = time.monotonic() + .05

    def probe():
        try:
            root = project / ".git"
            head = oid = _git_file(root / "HEAD", deadline)
            if head.startswith(b"ref: refs/heads/"):
                parts = head[5:].decode("ascii").split("/")
                if any(not re.fullmatch(r"[\w-][\w.-]*", p) or p.endswith(".")
                       or ".." in p or (os.name == "nt" and _reserved(Path(p))) for p in parts):
                    return
                oid = _git_file(root.joinpath(*parts), deadline)
            if re.fullmatch(rb"[a-fA-F0-9]{40}(?:[a-fA-F0-9]{24})?", oid):
                result.append(hashlib.sha256(head + b"\0" + oid).digest())
        except (OSError, ValueError, ImportError, AttributeError, NotImplementedError):
            pass
        finally:
            _PROBE.release()

    worker = threading.Thread(target=probe, daemon=True)
    try:
        worker.start()
    except RuntimeError:
        _PROBE.release()
        return None
    worker.join(max(0, deadline - time.monotonic()))
    return result[0] if result and not worker.is_alive() else None


def _scope(project, home, agent, session):
    if any(type(s) is not str or not s.strip() or len(s) > 512 or not s.isprintable()
           for s in (agent, session)):
        raise ValueError("invalid agent or session")
    try:
        if any(not os.fspath(p).strip() or "\0" in os.fspath(p)
               or os.fspath(p).startswith(("//", "\\\\")) for p in (project, home)):
            raise ValueError
        project = Path(project).expanduser().absolute()
        path = Path(home).absolute() / "ledger.sqlite3"
        return project, path, (project_key(project), agent, session)
    except (OSError, RuntimeError, ValueError, TypeError):
        raise ValueError("invalid checkpoint scope") from None


def _has(db, name):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()


def _has_checkpoints(db):
    """Never reinterpret or clear an unrelated table with the same name."""
    if not _has(db, "checkpoints"):
        return False
    fields = {r["name"]: r["pk"] for r in db.execute("PRAGMA table_info(checkpoints)")}
    links = [(r["from"], r["table"], r["to"], r["on_delete"])
             for r in db.execute("PRAGMA foreign_key_list(checkpoints)")]
    if (fields != dict(session_id=1, through=0, items=0, anchors=0, head=0)
            or links != [("session_id", "sessions", "id", "CASCADE")]):
        raise ValueError("incompatible checkpoint schema")
    return True


def _session(db, key):
    if not _has(db, "sessions"):
        return None
    rows = db.execute("SELECT id FROM sessions WHERE project=? COLLATE BINARY "
                      "AND agent=? COLLATE BINARY AND session=? COLLATE BINARY LIMIT 2", key).fetchall()
    if len(rows) > 1:
        raise ValueError("ambiguous session")
    return rows[0][0] if rows else None


def _identity(db, key, verify=None):
    """Resolve the exact scope and its optional generation in this snapshot."""
    sid = _session(db, key) if db is not None else None
    generation = None
    if sid is not None and _has(db, "hook_generations"):
        rows = db.execute("SELECT generation FROM hook_generations WHERE session_id=? LIMIT 2",
                          (sid,)).fetchall()
        if rows:
            generation = rows[0][0]
            if len(rows) != 1 or not isinstance(generation, bytes) or len(generation) != 16:
                raise ValueError("invalid session generation")
    if verify is not None:
        verify(key, sid, generation)
    return sid, generation


def _latest(db, sid):
    if sid is None or not _has(db, "sources"):
        return 0
    latest = db.execute("SELECT max(seq) FROM sources WHERE session_id=?", (sid,)).fetchone()[0]
    if latest is not None and not _turn(latest):
        raise ValueError("invalid user turn history")
    return latest or 0


def _anchors(db, sid, items, *, since=None):
    # Reconcile exactly as for manual preview, including expired, filtered,
    # retired and paused rows. A turn number cannot identify one of two spans.
    version = db.execute("SELECT value FROM extractor_meta WHERE key='version'").fetchone()
    if not version or version[0] != EXTRACTOR_VERSION:
        raise ValueError("checkpoint requires a current ledger")
    turns = {item["turn"]: [] for item in items}
    sources, rows = Ledger.reader(db)._history(sid, False, None, snapshot=(0, None))
    for row in rows:
        # Free-text notes can copy a second turn without citing it. Once a
        # source is explicitly withheld, don't pass older notes to the host.
        if since is not None and row["seq"] > since and row.get("withholds"):
            return {}
        if row["seq"] in turns:
            turns[row["seq"]].append(row)
    stamps = {}
    for source in sources:
        seq = source["seq"]
        group = turns.get(seq)
        if not group or len(group) != 1:
            continue
        row = group[0]
        if (row["state"] != "active" or row["turn_only"] or row.get("paused_by")
                or row["source_id"] != source["id"] or source["body"].strip() != row["body"]
                or source["body"][row["start"]:row["stop"]] != row["body"] or _unsafe(row["body"])):
            continue
        # Include creation time to catch replacement even when SQLite reuses IDs.
        stamps[str(seq)] = hashlib.sha256(repr(source).encode()).hexdigest()
    return stamps


def save(project, home, agent, session, through, items, *, _verify=None):
    """Explicitly replace one report if the caller has seen the latest user turn."""
    if not _turn(through):
        raise ValueError("invalid through turn")
    items = _items(items)
    project, path, key = _scope(project, home, agent, session)
    if not path.is_file():
        _identity(None, key, _verify)
        raise ValueError("no matching session")
    with existing_ledger(path, write=True) as db:
        version = db.execute("PRAGMA data_version").fetchone()[0]
        sid, generation = _identity(db, key, _verify)
        if sid is None:
            raise ValueError("no matching session")
        if _latest(db, sid) != through:
            raise ValueError("stale through turn")
        stamps = _anchors(db, sid, items)
        if any(str(item["turn"]) not in stamps for item in items):
            raise ValueError("expected an unambiguous active user turn")
        # Keep reconciliation and the filesystem probe outside the writer
        # lock. A concurrent commit may even have forgotten/recreated the key.
        db.rollback()
        head = _head(project)
        db.execute("PRAGMA query_only=OFF")
        db.execute("BEGIN IMMEDIATE")
        # Row ids and even all anchor fields can repeat after a forget. Always
        # verify the lifetime under the writer lock, including for CLI saves.
        if _identity(db, key, _verify) != (sid, generation):
            raise ValueError("session changed during save")
        if db.execute("PRAGMA data_version").fetchone()[0] != version:
            # A quiet legacy ledger remains usable without creating tokens.
            if generation is None:
                raise ValueError("retry after concurrent changes to the legacy ledger")
            if _latest(db, sid) != through or _anchors(db, sid, items) != stamps:
                raise ValueError("stale through turn or anchors")
            db.execute("PRAGMA query_only=OFF")
        if not _has_checkpoints(db):
            db.execute("""CREATE TABLE checkpoints(
                session_id INTEGER PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,
                through INTEGER NOT NULL, items TEXT NOT NULL, anchors TEXT NOT NULL, head BLOB)""")
        db.execute("""INSERT INTO checkpoints(session_id,through,items,anchors,head) VALUES(?,?,?,?,?)
            ON CONFLICT(session_id) DO UPDATE SET through=excluded.through, items=excluded.items,
            anchors=excluded.anchors, head=excluded.head""",
                   (sid, through, json.dumps(items, ensure_ascii=False), json.dumps(stamps), head))
    return dict(saved=True, through=through, count=len(items), **_PROVENANCE)


def read(project, home, agent, session, *, _verify=None):
    """Return unverified reports for surviving anchors, without any source text."""
    project, path, key = _scope(project, home, agent, session)
    empty = dict(found=False, latest=0, items=[])
    if not path.is_file():
        _identity(None, key, _verify)
        return empty
    with existing_ledger(path) as db:
        sid, _ = _identity(db, key, _verify)
        current = empty["latest"] = _latest(db, sid)
        if sid is None or not _has_checkpoints(db):
            return empty
        saved = db.execute("SELECT through,items,anchors,head FROM checkpoints WHERE session_id=?",
                           (sid,)).fetchone()
        if not saved:
            return empty
        try:
            items = _items(json.loads(saved["items"]))
            previous = json.loads(saved["anchors"])
            if not _turn(saved["through"]) or type(previous) is not dict:
                raise ValueError
        except (TypeError, ValueError, RecursionError):
            raise ValueError("invalid stored checkpoint") from None
        stamps = _anchors(db, sid, items, since=saved["through"])
    stale = sorted({i["turn"] for i in items if str(i["turn"]) not in stamps
                    or stamps[str(i["turn"])] != previous.get(str(i["turn"]))})
    head = _head(project) if saved["head"] else None
    git = "unknown" if head is None else "same" if head == saved["head"] else "changed"
    changed = current != saved["through"]
    return dict(found=True, through=saved["through"], latest=current,
                stale=changed or bool(stale) or git == "changed", partial=bool(stale),
                turns_changed=changed, stale_turns=stale, git_head=git,
                recheck_tried=changed or bool(stale) or git != "same",
                items=[i for i in items if i["turn"] not in stale], **_PROVENANCE)


def clear(project, home, agent, session):
    """Remove only the requested session's report. Keep the original ledger intact."""
    _, path, key = _scope(project, home, agent, session)
    if not path.is_file():
        return {"cleared": False}
    with existing_ledger(path, write=True) as db:
        sid = _session(db, key)
        if sid is None or not _has_checkpoints(db):
            return {"cleared": False}
        cursor = db.execute("DELETE FROM checkpoints WHERE session_id=?", (sid,))
        return {"cleared": cursor.rowcount == 1}
