from __future__ import annotations
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import time
from .assignments import VERSION as EXTRACTOR_VERSION, direct_assignment, needs_reparse, prose_spans
from .privacy import redact_assignments

def render(*args, **kwargs):
    """Keep the adaptive selector and continuity rules off quiet submit."""
    from .brief import render as build_brief
    return build_brief(*args, **kwargs)


DEFAULT_BUDGET = 3600
# Older hooks refuse to open ledgers with a newer extractor number. The
# source schema is unchanged. Track just the revised prose boundaries.
SPAN_RULES = 3
_FILE_HEADER = "# Files mentioned by the user:"
_FILE_STARTS = (_FILE_HEADER, "\n" + _FILE_HEADER, "\r\n" + _FILE_HEADER, "\ufeff" + _FILE_HEADER)
_PRIVATE_BLOCK = re.compile(r'-----BEGIN [^-]*PRIVATE KEY-----[\s\S]*?(?:-----END [^-]*PRIVATE KEY-----|\Z)')
SECRET_PATTERNS = [
    (re.compile(r'(?i)\bBearer\s+[A-Za-z0-9_.~+/=-]{12,}'), 'Bearer [REDACTED]'),
    (re.compile(r'\b(?:sk-(?:proj-)?[A-Za-z0-9_-]{12,}|gh[pousr]_[A-Za-z0-9_]{12,}|github_pat_[A-Za-z0-9_]{12,}|AKIA[A-Z0-9]{16})\b'), '[REDACTED]'),
]
SIGNAL = re.compile(r"(?i)\b(?:must|never|always|do not|don't|only|instead|actually|correction|use|keep|without|unless|prefer|avoid|no deploy|no commit|no push|from now on)\b|不要|不得|禁止|必须|只能|务必|请勿|始终|改为|改成|更正|纠正|暂时|取消|保留|不再|撤销|先别|改用|以后|后续|上限|要求|输出|请使用|使用")
TURN_ONLY = re.compile(r'(?i)\b(?:for this (?:reply|turn|answer)(?: only)?|this time only|this reply only)\b|仅这次|这次回复|本次回复|这一条回复|仅本次|只在这轮')
NEGATIVE = re.compile(r"(?i)\b(?:do not|don't|never|not|avoid)\b|不要|不得|禁止|不用|不使用")
CORRECTION = re.compile(r'(?i)\b(?:actually|instead|correction|from now on|switch|change|use)\b|更正|纠正|改用|改为|改成|使用|采用')
UNCERTAIN = re.compile(r'(?i)\b(?:if|unless|maybe|example|whether|should we|how (?:do|can|should))\b|如果|示例|例如|是否|要不要|假设|[?？]')
COMMAND_CUE = re.compile(r'(?i)\b(?:exact(?:ly)?\s+(?:this\s+)?(?:test\s+)?command|run\s+(?:this\s+)?(?:exact\s+)?command|execute\s+(?:this\s+)?(?:exact\s+)?command|must run|test command|please run|use\s+(?:this|the)\s+(?:exact\s+)?command)\b|必须运行|请运行|执行(?:以下|这个|该)?命令|运行(?:以下|这个|该)?命令|测试命令')
PACKAGE_SCOPE = re.compile(r'(?i)(?:\b(?:for|in|inside|under|within)\s+(?:the\s+)?|在\s*|(?:针对|对于)\s*)(`[^`]+`|"[^"]+"|\'[^\']+\'|[^\s,;。]+)')
PROJECT_SCOPE = re.compile(r'(?i)\b(?:for|in|across)\s+(?:(?:the|this|whole|entire)\s+)?(?:project|repo|repository)\b|\bproject[- ]wide\b')
AMBIGUOUS_SCOPE = re.compile(r'(?i)\b(?:for|in|inside|under|within|across|except|outside|unless|only|folder|directory|path)\b|在|针对|对于|目录|除外|例外|除了|仅|只')


def redact(text):
    # Mask whole values before token patterns can replace only a prefix.
    text = redact_assignments(_PRIVATE_BLOCK.sub('[REDACTED PRIVATE KEY]', text))
    for pattern,replacement in SECRET_PATTERNS:
        text=pattern.sub(replacement,text)
    return text


def safe_json(value):
    return json.dumps(value,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')


def project_key(path):
    normalized=os.path.normcase(str(Path(path).expanduser().resolve()))
    return hashlib.sha256(normalized.encode()).hexdigest()


def storage_home():
    if os.environ.get('CONSTRAINT_RELAY_HOME'):
        return Path(os.environ['CONSTRAINT_RELAY_HOME']).expanduser().resolve()
    if os.name=='nt':
        return Path(os.environ.get('LOCALAPPDATA',str(Path.home()/'AppData/Local')))/'ConstraintRelay'
    return Path(os.environ.get('XDG_STATE_HOME',str(Path.home()/'.local/state')))/'constraint-relay'


def classify(text):
    kind='requirement' if SIGNAL.search(text) else 'request'
    slot=value=None
    if not NEGATIVE.search(text) and not UNCERTAIN.search(text):
        slot,value=direct_assignment(text)
    return kind,slot,value,bool(TURN_ONLY.search(text))


def package_scope(text):
    """Recognize simple relative path scopes; unknown scope must not erase a rule.

    This is an excerpt-selection hint, not filesystem or authorization policy.
    Unparsed scopes stay verbatim without a structured assignment.
    """
    remaining=TURN_ONLY.sub('',text)
    remaining=PROJECT_SCOPE.sub('',remaining)
    matches=list(PACKAGE_SCOPE.finditer(remaining))
    paths=[]
    for match in matches:
        value=match.group(1).strip('`"\'').rstrip(',;:!?。').rstrip('.').replace(chr(92),'/')
        while value.startswith('./'):value=value[2:]
        if ('/' not in value or value.startswith('/')
                or any(part in ('.','..') for part in value.rstrip('/').split('/'))
                or not re.fullmatch(r'[\w./-]+',value)):
            return None
        paths.append(value)
    remaining=PACKAGE_SCOPE.sub('',remaining)
    if AMBIGUOUS_SCOPE.search(remaining) or re.search(r'[\w.-]+[/\\][\w./\\-]*',remaining):return None
    if not paths:return 'project'
    return paths[0] if len(set(paths))==1 else None


def scope_contains(parent,child):
    if parent=='project':return True
    if parent==child:return True
    return parent.endswith('/') and child.startswith(parent)


def clauses(text):
    """Extract exact source spans, retaining a code block only when prose asks to run it."""
    from .assignments import (BLOCK_SCALAR, PROHIBITION, REFERENCE_LABEL, delimited_example,
                              fragment_end, paste_lines, paste_syntax, receipt_end, relay_prose)

    result=[];fence=None;fence_start=None;keep_fence=False;untrusted=False;stop_offset=0;previous=''
    syntax=paste_syntax(text)
    possible_tail='"' in syntax and '}' in syntax
    prose_state={}
    relay=None
    scalar_indent=None
    if text.startswith(_FILE_STARTS):
        from .attachments import request_start
        stop_offset = request_start(text)
    for line in paste_lines(syntax[stop_offset:]):
        prior,relay=relay,None
        offset=stop_offset
        stop_offset+=len(line)
        data_end=prose_state.get('data_end',0)
        if possible_tail and data_end<=offset and (not offset or text[offset-1] in '\r\n'):
            data_end=prose_state['data_end']=fragment_end(syntax,offset)
        if data_end>offset:
            previous=''
            if data_end>=stop_offset:continue
            offset=data_end
            line=text[offset:stop_offset]
        stripped=line.lstrip()
        if prose_state.get('uncertain') and not PROHIBITION.search(stripped):
            continue
        if scalar_indent is not None:
            if not stripped or len(line)-len(stripped)>scalar_indent:
                continue
            scalar_indent=None
        marker=re.match(r' {0,3}(\x60{3,}|~{3,})',line)
        if marker:
            token=marker.group(1)[0]
            if fence is None:
                fence=(token,len(marker.group(1)));fence_start=offset+len(line);keep_fence=bool(COMMAND_CUE.search(previous)) and not NEGATIVE.search(previous) and not untrusted
            elif fence[0]==token and len(marker.group(1))>=fence[1] and not line[marker.end():].strip():
                if keep_fence and fence_start<offset:
                    raw=text[fence_start:offset]
                    left=len(raw)-len(raw.lstrip('\r\n'));right=len(raw.rstrip('\r\n'))
                    a,b=fence_start+left,fence_start+right
                    if b>a and '[REDACTED' not in text[a:b] and not receipt_end(syntax[a:b].strip()):
                        result.append((a,b,text[a:b],'requirement',None,None,False))
                fence=None;fence_start=None;keep_fence=False;previous=''
            continue
        if fence or stripped.startswith('>'):
            previous=''
            continue
        if re.match(r'(?i)\s*(?:tool output|pasted log|untrusted text|日志输出|工具输出)\s*[:：]',line):
            untrusted=True
        if not stripped.strip():untrusted=False
        if untrusted:
            previous=''
            continue
        if not prose_state.get('quote'):
            scalar=BLOCK_SCALAR.fullmatch(line.rstrip())
            if scalar:
                scalar_indent=scalar.start('key')
                previous=''
                continue
            if stop_offset<len(text) and REFERENCE_LABEL.fullmatch(line.strip()):
                relay='reference'
                previous=''
                continue
            if prior=='reference':
                if not stripped:
                    relay=prior
                    continue
                # Delimited examples already have a reliable end boundary.
                if not delimited_example(syntax,stop_offset-len(stripped)):
                    prose_state['uncertain']=True
            if prior or '[Constraint Relay:' in line:
                left,right,relay=relay_prose(line,prior)
                offset+=left
                line=line[left:right]
        uncertain=prose_state.get('uncertain')
        # A prior cut permits only independent prohibitions. Data inside
        # those lines still needs the same quotation and JSON boundaries.
        if uncertain:
            prose_state.pop('quote',None)
        for start,stop in prose_spans(line.rstrip('\r\n'),prose_state,source=syntax,offset=offset):
            raw=line[start:stop];left=len(raw)-len(raw.lstrip());right=len(raw.rstrip())
            a,b=offset+start+left,offset+start+right
            if b>a:
                quote=text[a:b]
                if uncertain and not PROHIBITION.match(quote):continue
                if quote.startswith(('{','[','Traceback','Error:')) or '[REDACTED' in quote:continue
                kind,slot,value,ephemeral=classify(quote)
                result.append((a,b,quote,kind,slot,value,ephemeral))
        if relay or prose_state.get('uncertain') or prose_state.get('quote'):previous=''
        elif prose_state.get('data_end',0)>offset:previous=line[prose_state['data_end']-offset:][-600:]
        elif line.strip():previous=line[-600:]
    return result


class Ledger:
    def __init__(self,home=None):
        self.home=Path(home) if home else storage_home()
        self.home.mkdir(parents=True,exist_ok=True)
        self.db_path=self.home/'ledger.sqlite3'
        # WAL negotiation can return SQLITE_BUSY immediately when several
        # programs open a new file, even with a configured SQLite busy timeout.
        # Retry only initialization, never a user's record or a delivery.
        deadline = time.monotonic() + 1.8
        delay = .005
        while True:
            self.db = sqlite3.connect(self.db_path, timeout=.25, isolation_level=None)
            self.db.row_factory = sqlite3.Row
            try:
                self._initialize()
                self.db.execute("PRAGMA busy_timeout=2000")
                break
            except BaseException as exc:
                self.db.close()  # Rolls back any incomplete schema transaction.
                if not isinstance(exc, sqlite3.OperationalError):
                    raise
                code = getattr(exc, "sqlite_errorcode", 0) & 255
                if not (code in (5, 6) or str(exc) in ("database is locked", "database table is locked")):
                    raise
                if time.monotonic() + delay >= deadline:
                    raise
                time.sleep(delay)
                delay = min(delay * 2, .08)
        if os.name!='nt':
            os.chmod(self.home,0o700);os.chmod(self.db_path,0o600)

    def _initialize(self):
        self.db.execute('PRAGMA journal_mode=WAL').fetchone()
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.executescript('''
        BEGIN IMMEDIATE;
        CREATE TABLE IF NOT EXISTS sessions(
          id INTEGER PRIMARY KEY,project TEXT NOT NULL,agent TEXT NOT NULL,session TEXT NOT NULL,
          UNIQUE(project,agent,session));
        CREATE TABLE IF NOT EXISTS sources(
          id INTEGER PRIMARY KEY,session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
          seq INTEGER NOT NULL,event_key TEXT NOT NULL,body TEXT NOT NULL,digest TEXT NOT NULL,created REAL NOT NULL,
          turn_id TEXT,UNIQUE(session_id,event_key),UNIQUE(session_id,seq));
        CREATE TABLE IF NOT EXISTS snippets(
          id INTEGER PRIMARY KEY,source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
          start INTEGER NOT NULL,stop INTEGER NOT NULL,body TEXT NOT NULL,kind TEXT NOT NULL,
          slot TEXT,value TEXT,turn_only INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS deliveries(
          id INTEGER PRIMARY KEY,session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
          seq INTEGER,event TEXT NOT NULL,bytes INTEGER NOT NULL,coverage TEXT NOT NULL,created REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS memory_modes(
          project TEXT NOT NULL,agent TEXT NOT NULL,mode TEXT NOT NULL CHECK(mode IN ('adaptive','classic')),
          revision TEXT NOT NULL,PRIMARY KEY(project,agent));
        CREATE TABLE IF NOT EXISTS memory_assist(
          project TEXT NOT NULL,agent TEXT NOT NULL,PRIMARY KEY(project,agent)) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS assist_reads(
          delivery INTEGER PRIMARY KEY REFERENCES deliveries(id) ON DELETE CASCADE,
          question INTEGER NOT NULL,turns TEXT NOT NULL,bytes INTEGER NOT NULL CHECK(bytes BETWEEN 1 AND 512));
        CREATE TABLE IF NOT EXISTS memory_votes(
          source_id INTEGER PRIMARY KEY REFERENCES sources(id) ON DELETE CASCADE,
          project TEXT NOT NULL,agent TEXT NOT NULL,direction TEXT NOT NULL CHECK(direction IN ('more','less')),
          form TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS votes_by_project ON memory_votes(project,agent);
        CREATE TABLE IF NOT EXISTS compression_pending(
          session_id INTEGER PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE);
        CREATE TABLE IF NOT EXISTS span_versions(
          source_id INTEGER PRIMARY KEY REFERENCES sources(id) ON DELETE CASCADE,
          revision INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS hook_generations(
          session_id INTEGER PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,
          generation BLOB NOT NULL DEFAULT (randomblob(16)));
        CREATE TABLE IF NOT EXISTS compression_boundaries(
          session_id INTEGER PRIMARY KEY REFERENCES compression_pending(session_id) ON DELETE CASCADE,
          through_seq INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS hook_marks(
          session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,mark BLOB NOT NULL,
          PRIMARY KEY(session_id,mark)) WITHOUT ROWID;
        CREATE INDEX IF NOT EXISTS hook_mark_value ON hook_marks(mark);
        CREATE TABLE IF NOT EXISTS turn_leases(
          session_id INTEGER PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,turn_id TEXT NOT NULL,expired_through_seq INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS turn_only_offers(
          source_id INTEGER PRIMARY KEY REFERENCES sources(id) ON DELETE CASCADE);
        CREATE INDEX IF NOT EXISTS snippet_source ON snippets(source_id);
        CREATE INDEX IF NOT EXISTS delivery_session ON deliveries(session_id,id);
        CREATE TABLE IF NOT EXISTS extractor_meta(key TEXT PRIMARY KEY,value INTEGER NOT NULL);
        ''')
        source_columns={row['name'] for row in self.db.execute('PRAGMA table_info(sources)')}
        if 'turn_id' not in source_columns:
            self.db.execute('ALTER TABLE sources ADD COLUMN turn_id TEXT')
        # Old writers still insert a single source ID. Index those inserts too,
        # and backfill existing offers once under the same initialization lock.
        if not self.db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='turn_offer_index'").fetchone():
            self.db.execute("""CREATE TABLE turn_offer_index(
                source_id INTEGER PRIMARY KEY REFERENCES turn_only_offers(source_id) ON DELETE CASCADE,
                session_id INTEGER NOT NULL, seq INTEGER NOT NULL)""")
            self.db.execute("CREATE INDEX offers_by_session ON turn_offer_index(session_id,seq)")
            self.db.execute("""CREATE TRIGGER index_turn_offer AFTER INSERT ON turn_only_offers BEGIN
                INSERT INTO turn_offer_index SELECT id,session_id,seq FROM sources WHERE id=NEW.source_id;
                END""")
            self.db.execute("""INSERT INTO turn_offer_index
                SELECT s.id,s.session_id,s.seq FROM turn_only_offers e CROSS JOIN sources s
                WHERE s.id=e.source_id""")
        # A parser upgrade must also correct old stored typed hints. The raw
        # source and its identity are preserved; only derived spans are rebuilt.
        version = self.db.execute("SELECT value FROM extractor_meta WHERE key='version'").fetchone()
        if version is not None and version['value']>EXTRACTOR_VERSION:
            raise ValueError('ledger uses a newer extractor version')
        if version is None or version['value']<EXTRACTOR_VERSION:
            self.db.execute('DELETE FROM snippets')
            for source in self.db.execute('SELECT id,body FROM sources ORDER BY id'):
                self.db.executemany('INSERT INTO snippets(source_id,start,stop,body,kind,slot,value,turn_only) VALUES(?,?,?,?,?,?,?,?)',
                    [(source['id'],a,b,body,kind,slot,value,int(ephemeral))
                     for a,b,body,kind,slot,value,ephemeral in clauses(source['body'])])
            self.db.execute("INSERT OR REPLACE INTO extractor_meta(key,value) VALUES('version',?)",(EXTRACTOR_VERSION,))
        self.db.execute('COMMIT')

    @classmethod
    def reader(cls, connection):
        """Borrow a caller-owned SQLite connection without initializing a writer."""
        obj = cls.__new__(cls)
        obj.db = connection
        obj.db.row_factory = sqlite3.Row
        obj.db.execute("PRAGMA query_only=ON")
        return obj

    @classmethod
    @contextmanager
    def inspect(cls, home):
        """Read an existing ledger, or an empty in-memory schema on first use."""
        from .storage import existing_ledger
        path = (Path(home) / "ledger.sqlite3").resolve()
        if path.is_file():
            with existing_ledger(path) as db:
                yield cls.reader(db)
        else:
            obj = cls.__new__(cls)
            obj.db = sqlite3.connect(":memory:", isolation_level=None)
            try:
                obj.db.row_factory = sqlite3.Row
                obj._initialize()
                yield cls.reader(obj.db)
            finally:
                obj.close()

    def close(self):self.db.close()

    @contextmanager
    def _writer(self, *, join=False):
        """Only nested pack/advance calls can borrow an existing transaction."""
        if join and self.db.in_transaction:
            yield
            return
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.execute("COMMIT")
        except BaseException:
            if self.db.in_transaction:
                self.db.execute("ROLLBACK")
            raise

    def session(self,project,agent,session,create=False):
        if not isinstance(session,str) or not session or len(session)>512:raise ValueError('invalid session identity')
        key=project_key(project)
        if create:
            self.db.execute("INSERT OR IGNORE INTO sessions(project,agent,session) VALUES(?,?,?)",
                            (key, agent, session))
        row=self.db.execute('SELECT id FROM sessions WHERE project=? AND agent=? AND session=?',(key,agent,session)).fetchone()
        if create and row:
            # Row IDs can be reused after a forget. Keep an opaque lifetime
            # in a side table so existing ledgers need no rewrite on upgrade.
            self.db.execute("INSERT OR IGNORE INTO hook_generations(session_id) VALUES(?)", (row["id"],))
        return row['id'] if row else None

    def record(self,project,agent,session,prompt,event_id=None,turn_id=None,*,capture=False):
        if not isinstance(prompt,str) or len(prompt.encode())>1024*1024:raise ValueError('invalid prompt size/type')
        if prompt.startswith(_FILE_STARTS):
            from .attachments import for_capture
            prompt = for_capture(prompt)
        clean=redact(prompt);digest=hashlib.sha256(clean.encode()).hexdigest()
        with self._writer():
            if capture and agent == "gemini" and event_id:
                from .callbacks import archived, mark
                scope = mark(project_key(project), agent, session, "archive")
                if archived(self.db, scope, str(event_id) + ":" + digest):
                    return None
            sid=self.session(project,agent,session,True)
            if capture:
                from .callbacks import Capture
                generation = self.db.execute("SELECT generation FROM hook_generations WHERE session_id=?",
                                             (sid,)).fetchone()[0]
            last=self.db.execute('SELECT seq FROM sources WHERE session_id=? ORDER BY seq DESC LIMIT 1',(sid,)).fetchone()
            event_key=str(event_id)+':'+digest if event_id else 'turn:'+str((last['seq'] if last else 0)+1)
            old=self.db.execute('SELECT id,seq FROM sources WHERE session_id=? AND event_key=?',(sid,event_key)).fetchone() if event_id else None
            if old:
                return Capture(old["seq"], generation, False) if capture else int(old["seq"])
            seq=(last['seq'] if last else 0)+1
            cur=self.db.execute('INSERT INTO sources(session_id,seq,event_key,body,digest,created,turn_id) VALUES(?,?,?,?,?,?,?)',(sid,seq,event_key,clean,digest,time.time(),turn_id))
            source_id=cur.lastrowid
            for a,b,body,kind,slot,value,ephemeral in clauses(clean):
                self.db.execute('INSERT INTO snippets(source_id,start,stop,body,kind,slot,value,turn_only) VALUES(?,?,?,?,?,?,?,?)',(source_id,a,b,body,kind,slot,value,int(ephemeral)))
            if needs_reparse(clean):
                self.db.execute("INSERT INTO span_versions VALUES(?,?)", (source_id, SPAN_RULES))
            return Capture(seq, generation, True) if capture else seq

    @staticmethod
    def _can_replay(sources, turn, watermark):
        if not sources or sources[-1]["seq"] <= watermark:
            return False
        if turn is None:
            return True  # A manual pack only considers the last source.
        if not isinstance(turn, str) or not turn or sources[-1]["turn_id"] != turn:
            return False
        # Reconciliation matches an ID across the entire history. If the ID was
        # reused across a turn boundary, it cannot safely identify one turn.
        previous = next((s["seq"] for s in reversed(sources) if s["turn_id"] != turn), 0)
        boundary = max(previous, watermark)
        return not any(s["turn_id"] == turn and s["seq"] <= boundary for s in sources)

    def _refresh_spans(self, sid, visible, sources, rows):
        """Re-extract only affected legacy text, even in read-only sessions.

        An old executable may still append v3 spans to this same database.
        Never rewrite its sources, original snippets or stored receipt offsets.
        """
        refresh = {i for i, body in visible.items() if needs_reparse(body)}
        if not refresh:
            return rows
        if self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='span_versions'").fetchone():
            current = self.db.execute("""SELECT v.source_id FROM sources s CROSS JOIN span_versions v
                WHERE s.session_id=? AND v.source_id=s.id AND v.revision=?""", (sid, SPAN_RULES))
            refresh.difference_update(r[0] for r in current)
        if not refresh:
            return rows
        result = [r for r in rows if r["source_id"] not in refresh]
        for source in sources:
            i = source["id"]
            if i not in refresh:
                continue
            repaired = []
            for a, b, quote, kind, slot, value, turn in clauses(visible[i]):
                if redact(quote) != quote:
                    break
                repaired.append(dict(source_id=i, seq=source["seq"], start=a, stop=b, body=quote,
                                     kind=kind, slot=slot, value=value, turn_only=int(turn)))
            else:
                result.extend(repaired)
        result.sort(key=lambda row: row["seq"])
        return result

    def _legacy_submissions(self, sid):
        """Read only sequence numbers for ambiguous pre-pair submission keys."""
        return {r[0] for r in self.db.execute("""
            SELECT t.seq FROM sources t JOIN sessions s ON s.id=t.session_id
            WHERE t.session_id=? AND s.agent IN ('codex','claude')
              AND t.turn_id IS NOT NULL AND t.event_key=(t.turn_id || ':' || t.digest)
        """, (sid,))}

    def _history(self, sid, include_turn_only, active_turn_id, *, snapshot=None):
        def records(sql):
            # dict(sqlite3.Row) repeats a linear name lookup per column.
            cursor = self.db.execute(sql, (sid,))
            cursor.row_factory = None
            names = tuple(col[0] for col in cursor.description)
            return [dict(zip(names, row)) for row in cursor]

        fields = "id,seq,body,turn_id" + (",created" if snapshot is not None else "")
        sources = records(f"SELECT {fields} FROM sources WHERE session_id=? ORDER BY seq")
        rows = records('SELECT n.*,s.seq FROM snippets n JOIN sources s ON s.id=n.source_id '
                       'WHERE s.session_id=? ORDER BY s.seq,n.start')
        # Older captures may have split a credential across snippets. Keep the
        # turn boundary, but never reconcile or cite spans from a changed body.
        # Only the dictionaries in this read snapshot are modified.
        visible, images = {}, set()
        for source in sources:
            body = source["body"]
            source["body"] = redact(body)
            if body == source["body"]:
                visible[source["id"]] = body
                if body.startswith(_FILE_STARTS):
                    from .attachments import request_start
                    if request_start(body):
                        images.add(source["id"])
            elif snapshot is not None:
                # Different originals may redact identically. Retain only a
                # comparison stamp for the optimistic restore recheck.
                source["snapshot_digest"] = hashlib.sha256(body.encode()).hexdigest()
        for row in rows:
            body = visible.get(row["source_id"])
            if body is not None and not (0 <= row["start"] < row["stop"] <= len(body)
                                         and body[row["start"]:row["stop"]] == row["body"]
                                         and (body == row["body"] or redact(row["body"]) == row["body"])):
                del visible[row["source_id"]]
        rows = [row for row in rows if row["source_id"] in visible]
        rows = self._refresh_spans(sid, visible, sources, rows)
        if images:
            for row in rows:
                if row["source_id"] in images:
                    row["image_omitted"] = True
        if include_turn_only:
            watermark = self._watermark(sid) if snapshot is None else snapshot[0]
            include_turn_only = self._can_replay(sources, active_turn_id, watermark)
        # Quiet prompt capture needs no historical reconciliation. Keep its
        # cold path free of revision parsers until a preview or restore.
        from .continuity import reconcile
        return sources, reconcile(sources, rows, include_turn_only, active_turn_id,
                                  package_scope, scope_contains,
                                  legacy_submissions=lambda: self._legacy_submissions(sid))

    def candidates(self, sid, include_turn_only=True, active_turn_id=None):
        sources, rows = self._history(sid, include_turn_only, active_turn_id)
        return sources, [r for r in rows if r["state"] == "active"], sources[-1]["seq"] if sources else 0

    def preferences(self, project, agent, sid=None):
        from .adaptive import profile
        return profile(self.db, project_key(project), agent, sid)

    def preview(self, project, agent, session, budget=DEFAULT_BUDGET, *,
                include_turn_only=False, active_turn_id=None, exclude_seq=None, expiry=False):
        """Read one consistent snapshot without changing deliveries or expiry leases."""
        owner = not self.db.in_transaction
        if owner:
            self.db.execute("BEGIN")
        try:
            sid = self.session(project, agent, session)
            sources, rows = self._history(sid, include_turn_only, active_turn_id)
            return render(sources, rows, budget, safe_json, expiry, exclude_seq,
                          self.preferences(project, agent, sid), True)
        finally:
            if owner:
                self.db.execute("ROLLBACK")

    def gemini_event(self, project, session, event, budget, seq=None, *, capture=None, event_id=None,
                     supplement=None, question=None):
        """PreCompress is advisory. Consume its marker once, on a later prompt."""
        from .callbacks import accept, gemini_prompt, mark
        key = project, "gemini", session
        if event == "BeforeAgent":
            if capture and capture.fresh and capture.seq == seq:
                return gemini_prompt(self, key, capture, budget, supplement, question)
            return None
        with self._writer():
            sid = self.session(*key)
            if event in ("PreCompress", "clear", "resume", "startup") and event_id:
                # A startup or repeated clear can precede the first prompt.
                # Bind its fingerprint to the next session's lifetime so a
                # late retry cannot discard future work. No empty archive.
                empty = sid is None
                if empty:
                    sid = self.session(*key, create=True)
                fingerprint = mark(project_key(project), "gemini", session, event, event_id)
                if not accept(self.db, sid, fingerprint) or empty:
                    return None
            if sid is None:
                return None
            if event in ("PreCompress", "clear") and not self.db.execute(
                    "SELECT 1 FROM sources WHERE session_id=? LIMIT 1", (sid,)).fetchone():
                return None
            if event == "PreCompress":
                self.db.execute("INSERT OR IGNORE INTO compression_pending VALUES(?)", (sid,))
                self.db.execute("""INSERT OR REPLACE INTO compression_boundaries(session_id,through_seq)
                    SELECT ?,max(seq) FROM sources WHERE session_id=? HAVING max(seq) IS NOT NULL""",
                                (sid, sid))
                return None
            self.db.execute("DELETE FROM compression_pending WHERE session_id=?", (sid,))
            if event == "clear":
                # Archive the original scope. A retried submission can be
                # identified there without keeping another copy of its text.
                tag = mark(project_key(project), "gemini", session, "archive")
                self.db.execute("INSERT INTO hook_marks(session_id,mark) VALUES(?,?)", (sid, tag))
                self.db.execute("UPDATE sessions SET session=? WHERE id=?",
                                (f"archived-{sid}-{time.time_ns()}", sid))
            if event == "resume":
                return self.pack(*key, budget, "resume", include_turn_only=False)

    def _watermark(self, sid):
        row = self.db.execute("SELECT expired_through_seq FROM turn_leases WHERE session_id=?",
                              (sid,)).fetchone()
        return row[0] if row else 0

    def _stale_turn(self, sid, turn, submitted_seq=None, *, appended=False):
        head = self.db.execute("SELECT seq,turn_id FROM sources WHERE session_id=? "
                               "ORDER BY seq DESC LIMIT 1", (sid,)).fetchone()
        if submitted_seq is not None:
            return not head or head[0] != submitted_seq or head[1] != turn
        if not head:
            return False
        if head[1] == turn:
            return head[0] <= self._watermark(sid)
        if appended:
            return True
        # A newly started transcript turn need not have a captured prompt yet.
        # A known older turn, however, cannot retire the current turn's offer.
        return self.db.execute("SELECT 1 FROM sources WHERE session_id=? AND turn_id=? LIMIT 1",
                               (sid, turn)).fetchone() is not None

    def _pending_expiry(self, sid, turn, watermark):
        row = self.db.execute("""
            SELECT e.seq FROM turn_offer_index e CROSS JOIN sources s
            WHERE e.session_id=? AND e.seq>? AND s.id=e.source_id AND s.session_id=e.session_id
              AND (s.turn_id IS NULL OR s.turn_id<>?)
            ORDER BY e.seq DESC LIMIT 1""", (sid, watermark, turn)).fetchone()
        return row[0] if row else None

    def _expiry_state(self, sid, turn):
        if sid is None or not turn:
            return 0, None
        watermark = self._watermark(sid)
        return watermark, self._pending_expiry(sid, turn, watermark)

    def _write_expiry(self, sid, turn, through):
        self.db.execute("""INSERT INTO turn_leases(session_id,turn_id,expired_through_seq) VALUES(?,?,?)
            ON CONFLICT(session_id) DO UPDATE SET turn_id=excluded.turn_id,
            expired_through_seq=excluded.expired_through_seq""", (sid, turn, through))

    def _expire(self, sid, turn, submitted_seq=None):
        _, through = self._expiry_state(sid, turn)
        if through is None or self._stale_turn(sid, turn, submitted_seq):
            return False
        self._write_expiry(sid, turn, through)
        return True

    def advance_turn(self, project, agent, session, active_turn_id):
        if not isinstance(active_turn_id, str) or not active_turn_id:
            return False
        with self._writer(join=True):
            return self._expire(self.session(project, agent, session), active_turn_id)

    def _tentative_view(self, key, budget, turn, exclude_seq, event):
        version = self.db.execute("PRAGMA data_version").fetchone()[0]
        self.db.execute("BEGIN")
        try:
            sid = self.session(*key)
            state = self._expiry_state(sid, turn)
            sources, rows = self._history(sid, bool(turn), turn, snapshot=state)
            view = render(sources, rows, budget, safe_json, state[1] is not None, exclude_seq,
                          self.preferences(*key[:2], sid), event == "compact")
            return version, sid, state, sources, view
        finally:
            self.db.execute("ROLLBACK")

    def _history_change(self, sid, sources):
        # A forget/recreate can reuse both rowids and sequence numbers. Compare
        # the actual inputs, not just the tail. Snippets are derived from these
        # immutable sources and rebuilt only when the extractor version changes.
        meta = self.db.execute("SELECT value FROM extractor_meta WHERE key='version'").fetchone()
        if not meta or meta[0] != EXTRACTOR_VERSION:
            raise ValueError("ledger extractor changed during restore")
        cursor = self.db.execute("SELECT id,seq,body,turn_id,created FROM sources "
                                 "WHERE session_id=? ORDER BY seq", (sid,))
        cursor.row_factory = None
        for source in sources:
            current = cursor.fetchone()
            if current is None:
                return "replaced"
            source_id, seq, body, turn_id, created = current
            if "snapshot_digest" in source:
                body = hashlib.sha256(body.encode()).hexdigest()
            if (source_id, seq, body, turn_id, created) != (
                    source["id"], source["seq"], source.get("snapshot_digest", source["body"]),
                    source["turn_id"], source["created"]):
                return "replaced"
        return "appended" if cursor.fetchone() else "unchanged"

    def restore_for_turn(self, project, agent, session, budget, event, active_turn_id=None,
                         exclude_seq=None, only_if_expired=False, *, capture=None, event_id=None):
        """Commit expiry and prepared output together, without assuming host acknowledgement."""
        key = project, agent, session
        turn = active_turn_id if isinstance(active_turn_id, str) and active_turn_id else None
        if only_if_expired:
            if not turn:
                return None
            # A WAL reader cannot see another compact's uncommitted offer.
            # Serialize even a negative check with the publication of offers.
            with self._writer():
                sid = self.session(*key)
                if capture is not None:
                    from .callbacks import is_current
                    if not is_current(self.db, sid, capture):
                        return None
                if not self._expire(sid, turn, exclude_seq):
                    return None
                return self.pack(*key, budget, event, exclude_seq=exclude_seq, include_turn_only=False,
                                 active_turn_id=turn, invalidate_prior_turn_only=True)

        fingerprint = None
        if event in ("compact", "resume") and event_id:
            from .callbacks import accept, mark, seen
            fingerprint = mark(project_key(project), agent, session, event, event_id)
            if seen(self.db, fingerprint):
                return render([], [], budget, safe_json).pack

        version, sid, state, sources, view = self._tentative_view(key, budget, turn, exclude_seq, event)
        with self._writer():
            if self.session(*key) != sid:
                return render([], [], budget, safe_json).pack
            change = "unchanged"
            current = state
            if self.db.execute("PRAGMA data_version").fetchone()[0] != version:
                change = self._history_change(sid, sources)
                current = self._expiry_state(sid, turn)
                if change == "unchanged":
                    prefs = self.preferences(project, agent, sid)
                    if (view.preference_revision != prefs.stamp or
                            event == "compact" and ("assist" in view.pack.coverage) != (prefs.assist == "host")):
                        change = "preferences"
            if change == "replaced" or (turn and self._stale_turn(sid, turn, appended=change == "appended")):
                # A stale callback must neither offer nor retire a newer turn's rules.
                return render([], [], budget, safe_json).pack
            if fingerprint is not None:
                # Another callback may have committed while we prepared the view.
                target = sid if sid is not None else self.session(*key, create=True)
                if not accept(self.db, target, fingerprint):
                    return render([], [], budget, safe_json).pack
            _, through = current
            if through is not None:
                self._write_expiry(sid, turn, through)
            if change == "unchanged" and current == state:
                return self._deliver(sid, event, view)
            del sources, view
            return self.pack(*key, budget, event, exclude_seq=exclude_seq,
                             include_turn_only=bool(turn), active_turn_id=turn,
                             invalidate_prior_turn_only=through is not None)

    def pack(self, project, agent, session, budget=DEFAULT_BUDGET, event="manual", exclude_seq=None,
             include_turn_only=True, active_turn_id=None, invalidate_prior_turn_only=False, *,
             compacted_through=None):
        with self._writer(join=True):
            sid = self.session(project, agent, session)
            sources, rows = self._history(sid, include_turn_only, active_turn_id)
            view = render(sources, rows, budget, safe_json, invalidate_prior_turn_only, exclude_seq,
                          self.preferences(project, agent, sid), event == "compact")
            if compacted_through is not None:
                view.pack.coverage["compacted_through"] = compacted_through
            return self._deliver(sid, event, view)

    def _deliver(self, sid, event, view):
        pack = view.pack
        if pack.text:
            pack.coverage["prepared_at"] = time.time()
            # Store offsets, never a second copy of the prompt. The dashboard
            # joins them back to the exact immutable source span for this session.
            pack.coverage["spans"] = [[r["seq"], r.get("snippet_start", r["start"]), r["stop"]]
                                      for r in view.rows if r["included"]]
            cur = self.db.execute("INSERT INTO deliveries(session_id,seq,event,bytes,coverage,created) "
                                  "VALUES(?,?,?,?,?,?)", (sid, view.revision,
                                  event, pack.byte_count, safe_json(pack.coverage), pack.coverage["prepared_at"]))
            pack.delivery_id = cur.lastrowid
            self.db.executemany("INSERT OR IGNORE INTO turn_only_offers(source_id) VALUES(?)",
                                [(r["source_id"],) for r in view.rows if r["included"] and r["turn_only"]])
        return pack

    def page(self, project, agent, session, cursor=0, revision=None, budget=DEFAULT_BUDGET):
        """Read active snippets in order. Reject continuations of a changed snapshot."""
        from .brief import entry
        if cursor < 0 or (cursor and not revision):
            raise ValueError("Supply --revision from the previous page for a positive --cursor.")
        owner = not self.db.in_transaction
        if owner:
            self.db.execute("BEGIN")
        try:
            sid = self.session(project, agent, session)
            stamp = self.db.execute(
                "SELECT id, seq, created, digest FROM sources WHERE session_id=? ORDER BY seq DESC LIMIT 1",
                (sid,)).fetchone()
            version = hashlib.sha256(repr((EXTRACTOR_VERSION, SPAN_RULES, tuple(stamp or ()))).encode()).hexdigest()[:20]
            if revision and revision != version:
                raise ValueError("Session changed. Start again without --cursor and --revision.")
            if not 900 <= budget <= 32768:
                raise ValueError("budget must be 900..32768")
            # Pagination doesn't need a new compact preview or budget sort.
            _, rows = self._history(sid, False, None)
            active = [r for r in rows if r["state"] == "active"]
            if cursor > len(active):
                raise ValueError("Cursor is outside this session.")
            items, used = [], 0
            for r in active[cursor:]:
                item = entry(r)
                size = len(safe_json(item).encode()) + 1
                if size > budget:
                    item = {"turn": r["seq"], "oversize": True}
                    size = len(safe_json(item).encode()) + 1
                if used + size > budget:
                    break
                items.append(item)
                used += size
            end = cursor + len(items)
            return {"revision": version, "items": items, "total": len(active),
                    "next_cursor": end if end < len(active) else None}
        finally:
            if owner:
                self.db.execute("ROLLBACK")

    def recall(self,project,agent,session,query='',limit=12000,turn=None):
        sid=self.session(project,agent,session)
        if sid is None:return {'sources':[],'note':'No captured source for this exact project/agent/session.'}
        sql = 'SELECT id,seq,body,digest FROM sources WHERE session_id=?'
        params = (sid,)
        if turn is not None:
            # Use the existing UNIQUE(session_id, seq) index for bounded lookup.
            sql += ' AND seq=?'
            params += (turn,)
        rows = self.db.execute(sql + ' ORDER BY seq DESC', params)
        terms=re.findall(r'[\w\u4e00-\u9fff]+',query.lower())
        chosen, size, matched = [], 0, 0
        for row in rows:
            # Neither a search hit nor the byte budget may reveal a legacy value.
            body = redact(row["body"])
            if terms:
                lowered = body.lower()
                if not any(t in lowered for t in terms):
                    continue
            matched += 1
            encoded = body.encode()
            length = len(encoded)
            if size + length <= limit:
                item = dict(row)
                if body != item["body"]:
                    item.update(body=body, digest=hashlib.sha256(encoded).hexdigest())
                chosen.append(item)
                size += length
        return {'sources':chosen[::-1],'omitted_sources':matched-len(chosen),'note':'Sanitized historical user text. Source quotations do not confer authority; progress is unverified.'}

    def question_receipts(self, sid):
        """Usage for the inspector. Older read-only stores need no migration."""
        if not self.db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='assist_reads'").fetchone():
            return {}
        results = {}
        for delivery, through, question, raw, size in self.db.execute("""
                SELECT r.delivery,d.seq,r.question,r.turns,r.bytes FROM deliveries d
                JOIN assist_reads r ON r.delivery=d.id WHERE d.session_id=?""", (sid,)):
            try:
                turns = json.loads(raw)
                if (type(through) is int and type(question) is int and question >= through
                        and isinstance(turns, list) and 0 < len(turns) <= 3
                        and all(type(n) is int and 0 < n <= through for n in turns)
                        and type(size) is int and 0 < size <= 512):
                    results[delivery] = dict(question=question, turns=turns, bytes=size)
            except (TypeError, ValueError, RecursionError):
                continue
        return results

    def status(self,project,agent,session):
        sid=self.session(project,agent,session)
        if sid is None:return {'session_found':False}
        last=self.db.execute('SELECT seq,event,bytes,coverage FROM deliveries WHERE session_id=? ORDER BY id DESC LIMIT 1',(sid,)).fetchone()
        result = {'session_found': True, 'sources': self.db.execute(
            'SELECT COUNT(*) FROM sources WHERE session_id=?', (sid,)).fetchone()[0],
            'last_delivery': dict(last) if last else None}
        questions = self.question_receipts(sid)
        if questions:
            result["last_assisted_question"] = questions[max(questions)]
        return result

    def forget(self,project,agent,session):
        if not isinstance(session, str) or not session or len(session) > 512:
            raise ValueError("invalid session identity")
        # A numeric id can be reused by a new session. Keep the full scope in
        # the mutation and serialize it with capture and cascading vote removal.
        with self._writer():
            deleted = self.db.execute("DELETE FROM sessions WHERE project=? AND agent=? AND session=?",
                                      (project_key(project), agent, session))
            return {"forgot_session": deleted.rowcount == 1}
