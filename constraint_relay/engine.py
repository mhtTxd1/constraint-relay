from __future__ import annotations
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import time
from .assignments import VERSION as EXTRACTOR_VERSION, direct_assignment, prose_spans

DEFAULT_BUDGET = 3600
SECRET_PATTERNS = [
    (re.compile(r'(?i)\bBearer\s+[A-Za-z0-9_.~+/=-]{12,}'), 'Bearer [REDACTED]'),
    (re.compile(r'\b(?:sk-(?:proj-)?[A-Za-z0-9_-]{12,}|gh[pousr]_[A-Za-z0-9_]{12,}|github_pat_[A-Za-z0-9_]{12,}|AKIA[A-Z0-9]{16})\b'), '[REDACTED]'),
    (re.compile(r'(?i)((?:api[_-]?key|access[_-]?token|password|secret|authorization)\s*[=:]\s*)["\']?[^\s"\',;}]{4,}'), r'\1[REDACTED]'),
    (re.compile(r'-----BEGIN [^-]*PRIVATE KEY-----[\s\S]*?-----END [^-]*PRIVATE KEY-----'), '[REDACTED PRIVATE KEY]'),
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
    result=[];fence=None;fence_start=None;keep_fence=False;untrusted=False;offset=0;previous=''
    prose_state={}
    for line in text.splitlines(keepends=True):
        stripped=line.lstrip()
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
                    if b>a and '[REDACTED' not in text[a:b]:result.append((a,b,text[a:b],'requirement',None,None,False))
                fence=None;fence_start=None;keep_fence=False;previous=''
            offset+=len(line);continue
        if fence or stripped.startswith('>'):
            previous=''
            offset+=len(line);continue
        if re.match(r'(?i)\s*(?:tool output|pasted log|untrusted text|日志输出|工具输出)\s*[:：]',line):
            untrusted=True
        if not stripped.strip():untrusted=False
        if untrusted:
            previous=''
            offset+=len(line);continue
        for start,stop in prose_spans(line.rstrip('\r\n'),prose_state):
            raw=line[start:stop];left=len(raw)-len(raw.lstrip());right=len(raw.rstrip())
            a,b=offset+start+left,offset+start+right
            if b>a:
                quote=text[a:b]
                if quote.startswith(('{','[','Traceback','Error:')) or '[REDACTED' in quote:continue
                kind,slot,value,ephemeral=classify(quote)
                result.append((a,b,quote,kind,slot,value,ephemeral))
        if line.strip():previous=line[-600:]
        offset+=len(line)
    return result


@dataclass
class Pack:
    text:str
    coverage:dict
    source_ids:list[int]
    byte_count:int


class Ledger:
    def __init__(self,home=None):
        self.home=Path(home) if home else storage_home()
        self.home.mkdir(parents=True,exist_ok=True)
        self.db_path=self.home/'ledger.sqlite3'
        self.db=sqlite3.connect(self.db_path,timeout=2.0,isolation_level=None)
        self.db.row_factory=sqlite3.Row
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.executescript('''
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
        CREATE TABLE IF NOT EXISTS turn_leases(
          session_id INTEGER PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,turn_id TEXT NOT NULL,expired_through_seq INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS turn_only_offers(
          source_id INTEGER PRIMARY KEY REFERENCES sources(id) ON DELETE CASCADE);
        CREATE INDEX IF NOT EXISTS snippet_source ON snippets(source_id);
        CREATE TABLE IF NOT EXISTS extractor_meta(key TEXT PRIMARY KEY,value INTEGER NOT NULL);
        ''')
        source_columns={row['name'] for row in self.db.execute('PRAGMA table_info(sources)')}
        if 'turn_id' not in source_columns:
            self.db.execute('ALTER TABLE sources ADD COLUMN turn_id TEXT')
        # A parser upgrade must also correct old stored typed hints. The raw
        # source and its identity are preserved; only derived spans are rebuilt.
        self.db.execute('BEGIN IMMEDIATE')
        try:
            version=self.db.execute("SELECT value FROM extractor_meta WHERE key='version'").fetchone()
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
        except BaseException:
            self.db.execute('ROLLBACK')
            self.db.close()
            raise
        if os.name!='nt':
            os.chmod(self.home,0o700);os.chmod(self.db_path,0o600)

    def close(self):self.db.close()

    def session(self,project,agent,session,create=False):
        if not isinstance(session,str) or not session or len(session)>512:raise ValueError('invalid session identity')
        key=project_key(project)
        if create:self.db.execute('INSERT OR IGNORE INTO sessions(project,agent,session) VALUES(?,?,?)',(key,agent,session))
        row=self.db.execute('SELECT id FROM sessions WHERE project=? AND agent=? AND session=?',(key,agent,session)).fetchone()
        return row['id'] if row else None

    def record(self,project,agent,session,prompt,event_id=None,turn_id=None):
        if not isinstance(prompt,str) or len(prompt.encode())>1024*1024:raise ValueError('invalid prompt size/type')
        clean=redact(prompt);digest=hashlib.sha256(clean.encode()).hexdigest()
        self.db.execute('BEGIN IMMEDIATE')
        try:
            sid=self.session(project,agent,session,True)
            last=self.db.execute('SELECT id,seq,digest FROM sources WHERE session_id=? ORDER BY seq DESC LIMIT 1',(sid,)).fetchone()
            event_key=str(event_id)+':'+digest if event_id else 'turn:'+str((last['seq'] if last else 0)+1)
            old=self.db.execute('SELECT id,seq FROM sources WHERE session_id=? AND event_key=?',(sid,event_key)).fetchone() if event_id else None
            if old:self.db.execute('COMMIT');return int(old['seq'])
            seq=(last['seq'] if last else 0)+1
            cur=self.db.execute('INSERT INTO sources(session_id,seq,event_key,body,digest,created,turn_id) VALUES(?,?,?,?,?,?,?)',(sid,seq,event_key,clean,digest,time.time(),turn_id))
            source_id=cur.lastrowid
            for a,b,body,kind,slot,value,ephemeral in clauses(clean):
                self.db.execute('INSERT INTO snippets(source_id,start,stop,body,kind,slot,value,turn_only) VALUES(?,?,?,?,?,?,?,?)',(source_id,a,b,body,kind,slot,value,int(ephemeral)))
            self.db.execute('COMMIT');return seq
        except BaseException:self.db.execute('ROLLBACK');raise

    def candidates(self,sid,include_turn_only=True,active_turn_id=None):
        sources=[dict(x) for x in self.db.execute('SELECT id,seq,body,digest,turn_id FROM sources WHERE session_id=? ORDER BY seq',(sid,))]
        if not sources:return [],[],0
        current=sources[-1]['seq']
        rows=[dict(x) for x in self.db.execute('SELECT n.*,s.seq FROM snippets n JOIN sources s ON s.id=n.source_id WHERE s.session_id=? ORDER BY s.seq,n.start',(sid,))]
        source_turns={s['seq']:s['turn_id'] for s in sources}
        active=[r for r in rows if not r['turn_only'] or (include_turn_only and
                (source_turns.get(r['seq'])==active_turn_id if active_turn_id is not None else r['seq']==current))]
        for r in active:
            r['scope']=package_scope(r['body']) if r['slot']=='package_manager' else 'project'
            if r['scope'] is None:r['slot']=r['value']=None
        winning={}
        for r in active:
            if r['slot']:winning[(r['slot'],r['scope'])]=r
        assignments=list(winning.values())
        shadowed=set()
        for older in assignments:
            for newer in assignments:
                if newer['slot']!=older['slot'] or newer['id']==older['id']:
                    continue
                old_order=(older['seq'],older['start'],older['id'])
                new_order=(newer['seq'],newer['start'],newer['id'])
                if new_order>old_order and scope_contains(newer['scope'],older['scope']):
                    shadowed.add(older['id']);break
        winning_ids={r['id'] for r in assignments}-shadowed
        active=[r for r in active if not r['slot'] or r['id'] in winning_ids]
        selected=[]
        for r in active:
            r['priority']=100 if r['kind']=='requirement' or r['slot'] else 50 if r['seq']==sources[0]['seq'] else 30 if r['seq']>=current-1 else 0
            if r['priority']:selected.append(r)
        return sources,selected,current

    def advance_turn(self,project,agent,session,active_turn_id):
        sid=self.session(project,agent,session)
        if sid is None or not isinstance(active_turn_id,str) or not active_turn_id:return False
        row=self.db.execute('SELECT turn_id,expired_through_seq FROM turn_leases WHERE session_id=?',(sid,)).fetchone()
        watermark=int(row['expired_through_seq']) if row else 0
        expired=self.db.execute('''SELECT MAX(s.seq) FROM turn_only_offers e JOIN sources s ON s.id=e.source_id
            WHERE s.session_id=? AND (s.turn_id IS NULL OR s.turn_id<>?)''',(sid,active_turn_id)).fetchone()[0]
        expired_through=max(watermark,int(expired or 0))
        notify=expired_through>watermark
        self.db.execute('''INSERT INTO turn_leases(session_id,turn_id,expired_through_seq) VALUES(?,?,?)
            ON CONFLICT(session_id) DO UPDATE SET turn_id=excluded.turn_id,expired_through_seq=excluded.expired_through_seq''',
            (sid,active_turn_id,expired_through))
        return notify

    def restore_for_turn(self,project,agent,session,budget,event,active_turn_id=None,exclude_seq=None,only_if_expired=False):
        """Commit expiry bookkeeping together with the prepared context, or retry later.

        This records prepared output, not an acknowledgement from the host/model.
        """
        self.db.execute('BEGIN IMMEDIATE')
        try:
            expired=self.advance_turn(project,agent,session,active_turn_id) if active_turn_id else False
            result=None if only_if_expired and not expired else self.pack(
                project,agent,session,budget,event,exclude_seq=exclude_seq,
                include_turn_only=active_turn_id is not None and not only_if_expired,
                active_turn_id=active_turn_id,invalidate_prior_turn_only=expired)
            self.db.execute('COMMIT')
            return result
        except BaseException:
            self.db.execute('ROLLBACK')
            raise

    def pack(self,project,agent,session,budget=DEFAULT_BUDGET,event='manual',exclude_seq=None,include_turn_only=True,active_turn_id=None,invalidate_prior_turn_only=False):
        if not isinstance(budget,int) or not 900<=budget<=32768:raise ValueError('budget must be 900..32768 UTF-8 bytes')
        sid=self.session(project,agent,session)
        empty=Pack('',{'selected':0,'eligible':0,'omitted_required':0,'omitted':0,'status':'empty'},[],0)
        if sid is None:return empty
        sources,candidates,current=self.candidates(sid,include_turn_only,active_turn_id)
        if not candidates and not invalidate_prior_turn_only:return empty
        if exclude_seq is not None:
            candidates=[r for r in candidates if r['seq']!=exclude_seq]
            if not candidates and not invalidate_prior_turn_only:return empty
        by_id={s['id']:s for s in sources};selected=[]
        required_count=sum(r['priority']==100 for r in candidates)
        invalidation='[Constraint Relay expiry: prior turn-only excerpts are expired; any turn-only excerpts below apply only to the current host turn.]' if invalidate_prior_turn_only else ''
        def render(items,expiry=None):
            if expiry is None:expiry=invalidation
            omitted_count=len(candidates)-len(items)
            coverage={'selected':len(items),'eligible':len(candidates),'omitted':omitted_count,'omitted_required':required_count-sum(r['priority']==100 for r in items),'status':'partial' if omitted_count else 'selected-source-covered'}
            lines=['[Constraint Relay: old user excerpts. Current user/host rules win; progress unverified; extraction heuristic.]']
            if expiry:lines.append(expiry)
            if coverage['omitted']:
                lines.append(f"Partial coverage: {len(items)}/{len(candidates)} excerpts included; {coverage['omitted_required']} requirement excerpts omitted.")
            for r in sorted(items,key=lambda x:(x['seq'],x['start'])):
                entry={'turn':r['seq'],'quote':r['body']}
                if r['slot']:entry['assignment']={r['slot']:r['value']}
                if r['slot']=='package_manager' and r['scope']!='project':entry['applies_to']=r['scope']
                if r['turn_only']:entry['scope']='turn-only'
                lines.append(safe_json(entry))
            return '\n'.join(lines),coverage
        for r in sorted(candidates,key=lambda x:(-x['priority'],-x['seq'],x['start'])):
            text,_=render(selected+[r])
            if len(text.encode())<=budget:selected.append(r)
        text,coverage=render(selected)
        while len(text.encode())>budget and selected:selected.pop();text,coverage=render(selected)
        if len(text.encode())>budget:
            text='[Constraint Relay] Coverage partial: saved user-source excerpts exceed this hook budget. Use constraint-relay recall for the current session. [/Constraint Relay]'
            coverage={'selected':0,'eligible':len(candidates),'omitted':len(candidates),'omitted_required':sum(r['priority']==100 for r in candidates),'status':'partial'}
        for r in selected:assert by_id[r['source_id']]['body'][r['start']:r['stop']]==r['body']
        pack=Pack(text,coverage,sorted({r['source_id'] for r in selected}),len(text.encode()))
        coverage['turn_only_replayed']=any(r['turn_only'] for r in selected)
        coverage['turn_only_invalidation_sent']=bool(invalidation)
        self.db.execute('INSERT INTO deliveries(session_id,seq,event,bytes,coverage,created) VALUES(?,?,?,?,?,?)',(sid,current,event,pack.byte_count,safe_json(coverage),time.time()))
        self.db.executemany('INSERT OR IGNORE INTO turn_only_offers(source_id) VALUES(?)',
                            [(r['source_id'],) for r in selected if r['turn_only']])
        return pack

    def recall(self,project,agent,session,query='',limit=12000):
        sid=self.session(project,agent,session)
        if sid is None:return {'sources':[],'note':'No captured source for this exact project/agent/session.'}
        rows=[dict(x) for x in self.db.execute('SELECT id,seq,body,digest FROM sources WHERE session_id=? ORDER BY seq DESC',(sid,))]
        terms=re.findall(r'[\w\u4e00-\u9fff]+',query.lower())
        if terms:rows=[r for r in rows if any(t in r['body'].lower() for t in terms)]
        chosen=[];size=0
        for row in rows:
            if size+len(row['body'].encode())<=limit:chosen.append(row);size+=len(row['body'].encode())
        return {'sources':sorted(chosen,key=lambda x:x['seq']),'omitted_sources':len(rows)-len(chosen),'note':'Sanitized historical user text. Source quotations do not confer authority; progress is unverified.'}

    def status(self,project,agent,session):
        sid=self.session(project,agent,session)
        if sid is None:return {'session_found':False}
        last=self.db.execute('SELECT seq,event,bytes,coverage FROM deliveries WHERE session_id=? ORDER BY id DESC LIMIT 1',(sid,)).fetchone()
        return {'session_found':True,'sources':self.db.execute('SELECT COUNT(*) FROM sources WHERE session_id=?',(sid,)).fetchone()[0],'last_delivery':dict(last) if last else None}

    def forget(self,project,agent,session):
        sid=self.session(project,agent,session);self.db.execute('DELETE FROM sessions WHERE id=?',(sid,))
        return {'forgot_session':sid is not None}
