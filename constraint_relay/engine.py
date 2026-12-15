from __future__ import annotations
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import time

DEFAULT_BUDGET = 3600
SECRET_PATTERNS = [
    (re.compile(r'(?i)\bBearer\s+[A-Za-z0-9_.~+/=-]{12,}'), 'Bearer [REDACTED]'),
    (re.compile(r'\b(?:sk-(?:proj-)?[A-Za-z0-9_-]{12,}|gh[pousr]_[A-Za-z0-9_]{12,}|github_pat_[A-Za-z0-9_]{12,}|AKIA[A-Z0-9]{16})\b'), '[REDACTED]'),
    (re.compile(r'(?i)((?:api[_-]?key|access[_-]?token|password|secret|authorization)\s*[=:]\s*)["\']?[^\s"\',;}]{4,}'), r'\1[REDACTED]'),
    (re.compile(r'-----BEGIN [^-]*PRIVATE KEY-----[\s\S]*?-----END [^-]*PRIVATE KEY-----'), '[REDACTED PRIVATE KEY]'),
]
SIGNAL = re.compile(r"(?i)\b(?:must|never|always|do not|don't|only|instead|actually|correction|use|keep|without|unless|prefer|avoid|no deploy|no commit|no push|from now on)\b|不要|不得|禁止|必须|只能|务必|请勿|始终|改为|改成|更正|纠正|暂时|取消|保留|不再|撤销|先别|改用|以后|后续|上限|要求|输出|请使用|使用")
TURN_ONLY = re.compile(r'(?i)\b(?:for this (?:reply|turn|answer)|this time only|this reply only)\b|仅这次|这次回复|本次回复|这一条回复|仅本次|只在这轮')
NEGATIVE = re.compile(r"(?i)\b(?:do not|don't|never|not|avoid)\b|不要|不得|禁止|不用|不使用")
CORRECTION = re.compile(r'(?i)\b(?:actually|instead|correction|from now on|switch|change|use)\b|更正|纠正|改用|改为|改成|使用|采用')
UNCERTAIN = re.compile(r'(?i)\b(?:if|unless|maybe|example|whether|should we|how (?:do|can|should))\b|如果|示例|例如|是否|要不要|假设|[?？]')
COMMAND_CUE = re.compile(r'(?i)\b(?:exact(?:ly)?\s+(?:this\s+)?(?:test\s+)?command|run\s+(?:this\s+)?(?:exact\s+)?command|execute\s+(?:this\s+)?(?:exact\s+)?command|must run|test command|please run|use\s+(?:this|the)\s+(?:exact\s+)?command)\b|必须运行|请运行|执行(?:以下|这个|该)?命令|运行(?:以下|这个|该)?命令|测试命令')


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
    names=re.findall(r'(?i)\b(pnpm|npm|yarn|bun)\b',text)
    if len(set(n.lower() for n in names))==1 and CORRECTION.search(text) and not NEGATIVE.search(text) and not UNCERTAIN.search(text):
        slot='package_manager';value=names[0].lower()
    managers=r'(pnpm|npm|yarn|bun)'
    replacements=[
        (r'(?i)\buse\s+'+managers+r'\s+instead\s+of\s+'+managers+r'\b',1),
        (r'(?i)\b(?:switch|change)\s+from\s+'+managers+r'\s+to\s+'+managers+r'\b',2),
        (r'(?i)(?:改用|使用)\s*'+managers+r'\s*(?:代替|替代)\s*'+managers+r'\b',1),
    ]
    for pattern,index in replacements:
        match=re.search(pattern,text)
        if match and not NEGATIVE.search(text) and not UNCERTAIN.search(text):
            slot='package_manager';value=match.group(index).lower()
    lang=[('Chinese',r'(?i)(?:用中文(?:回答|回复)|(?:回答|回复)(?:请)?(?:用|使用)中文|(?:reply|respond|answer)\s+in\s+Chinese)'),
          ('English',r'(?i)(?:用英文(?:回答|回复)|(?:回答|回复)(?:请)?(?:用|使用)英文|(?:reply|respond|answer)\s+in\s+English)')]
    matches=[v for v,p in lang if re.search(p,text)]
    if len(matches)==1 and not NEGATIVE.search(text) and not UNCERTAIN.search(text):
        slot='response_language';value=matches[0]
    return kind,slot,value,bool(TURN_ONLY.search(text))


def clauses(text):
    """Extract exact source spans, retaining a code block only when prose asks to run it."""
    result=[];fence=None;fence_start=None;keep_fence=False;untrusted=False;offset=0;previous=''
    for line in text.splitlines(keepends=True):
        stripped=line.lstrip()
        marker=re.match(r'(\x60{3,}|~{3,})',stripped)
        if marker:
            token=marker.group(1)[0]
            if fence is None:
                fence=token;fence_start=offset+len(line);keep_fence=bool(COMMAND_CUE.search(previous)) and not NEGATIVE.search(previous) and not untrusted
            elif fence==token:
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
        for match in re.finditer(r'[^。！？!?;；\n]+(?:[。！？!?;；]|$)',line.rstrip('\r\n')):
            raw=match.group();left=len(raw)-len(raw.lstrip());right=len(raw.rstrip())
            a,b=offset+match.start()+left,offset+match.start()+right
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
          UNIQUE(session_id,event_key),UNIQUE(session_id,seq));
        CREATE TABLE IF NOT EXISTS snippets(
          id INTEGER PRIMARY KEY,source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
          start INTEGER NOT NULL,stop INTEGER NOT NULL,body TEXT NOT NULL,kind TEXT NOT NULL,
          slot TEXT,value TEXT,turn_only INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS deliveries(
          id INTEGER PRIMARY KEY,session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
          seq INTEGER,event TEXT NOT NULL,bytes INTEGER NOT NULL,coverage TEXT NOT NULL,created REAL NOT NULL);
        CREATE INDEX IF NOT EXISTS snippet_source ON snippets(source_id);
        ''')
        if os.name!='nt':
            os.chmod(self.home,0o700);os.chmod(self.db_path,0o600)

    def close(self):self.db.close()

    def session(self,project,agent,session,create=False):
        if not isinstance(session,str) or not session or len(session)>512:raise ValueError('invalid session identity')
        key=project_key(project)
        if create:self.db.execute('INSERT OR IGNORE INTO sessions(project,agent,session) VALUES(?,?,?)',(key,agent,session))
        row=self.db.execute('SELECT id FROM sessions WHERE project=? AND agent=? AND session=?',(key,agent,session)).fetchone()
        return row['id'] if row else None

    def record(self,project,agent,session,prompt,event_id=None):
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
            cur=self.db.execute('INSERT INTO sources(session_id,seq,event_key,body,digest,created) VALUES(?,?,?,?,?,?)',(sid,seq,event_key,clean,digest,time.time()))
            source_id=cur.lastrowid
            for a,b,body,kind,slot,value,ephemeral in clauses(clean):
                self.db.execute('INSERT INTO snippets(source_id,start,stop,body,kind,slot,value,turn_only) VALUES(?,?,?,?,?,?,?,?)',(source_id,a,b,body,kind,slot,value,int(ephemeral)))
            self.db.execute('COMMIT');return seq
        except BaseException:self.db.execute('ROLLBACK');raise

    def candidates(self,sid,include_turn_only=True):
        sources=[dict(x) for x in self.db.execute('SELECT id,seq,body,digest FROM sources WHERE session_id=? ORDER BY seq',(sid,))]
        if not sources:return [],[],0
        current=sources[-1]['seq']
        rows=[dict(x) for x in self.db.execute('SELECT n.*,s.seq FROM snippets n JOIN sources s ON s.id=n.source_id WHERE s.session_id=? ORDER BY s.seq,n.start',(sid,))]
        active=[r for r in rows if not r['turn_only'] or (include_turn_only and r['seq']==current)]
        permanent={};temporary={}
        for r in active:
            if r['slot']:(temporary if r['turn_only'] else permanent)[r['slot']]=r['id']
        winning={**permanent,**temporary}
        active=[r for r in active if not r['slot'] or winning.get(r['slot'])==r['id']]
        selected=[]
        for r in active:
            r['priority']=100 if r['kind']=='requirement' or r['slot'] else 50 if r['seq']==sources[0]['seq'] else 30 if r['seq']>=current-1 else 0
            if r['priority']:selected.append(r)
        return sources,selected,current

    def pack(self,project,agent,session,budget=DEFAULT_BUDGET,event='manual',exclude_seq=None,include_turn_only=True):
        if not isinstance(budget,int) or not 900<=budget<=32768:raise ValueError('budget must be 900..32768 UTF-8 bytes')
        sid=self.session(project,agent,session)
        empty=Pack('',{'selected':0,'eligible':0,'omitted_required':0,'omitted':0,'status':'empty'},[],0)
        if sid is None:return empty
        sources,candidates,current=self.candidates(sid,include_turn_only)
        if not candidates:return empty
        if exclude_seq is not None:
            candidates=[r for r in candidates if r['seq']!=exclude_seq]
            if not candidates:return empty
        by_id={s['id']:s for s in sources};selected=[]
        required_count=sum(r['priority']==100 for r in candidates)
        def render(items):
            omitted_count=len(candidates)-len(items)
            coverage={'selected':len(items),'eligible':len(candidates),'omitted':omitted_count,'omitted_required':required_count-sum(r['priority']==100 for r in items),'status':'partial' if omitted_count else 'selected-source-covered'}
            lines=['[Constraint Relay: old user excerpts. Current user/host rules win; progress unverified; extraction heuristic.]']
            if coverage['omitted']:
                lines.append(f"Partial coverage: {len(items)}/{len(candidates)} excerpts included; {coverage['omitted_required']} requirement excerpts omitted.")
            for r in sorted(items,key=lambda x:(x['seq'],x['start'])):
                entry={'turn':r['seq'],'quote':r['body']}
                if r['slot']:entry['assignment']={r['slot']:r['value']}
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
        self.db.execute('INSERT INTO deliveries(session_id,seq,event,bytes,coverage,created) VALUES(?,?,?,?,?,?)',(sid,current,event,pack.byte_count,safe_json(coverage),time.time()))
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
