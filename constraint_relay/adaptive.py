"""Private, reversible handoff preferences. No new text or authority is created.

Automatic evidence is session-local. Explicit settings and ratings are shared
only within the same project and host. Stored forms are fingerprints of a
short, user-supplied label.
"""
from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field
from hashlib import sha256
import json
import re
import secrets
import unicodedata

from .streams import stream_pool, work
from .wording import SHARING_GRANT
from .selection import _DIRECTED, _REQUEST, _SIGNIFICANT, _ranks, _serial_reports


class ChangedMemory(ValueError):
    """Another request changed the selected conversation or its preferences."""


@dataclass
class Profile:
    mode: str = "adaptive"
    stamp: str = ""
    votes: dict = field(default_factory=dict)
    learned: dict = field(default_factory=dict)
    windows: tuple = ()
    assist: str = "off"
    quotes: str = "standard"

    def summary(self):
        result = dict(mode=self.mode, votes=len(self.votes), patterns=len(self.learned))
        if self.assist == "host":
            result["assist"] = self.assist
        if self.quotes == "compact":
            result["quotes"] = self.quotes
        return result


def _digest(record):
    return sha256(repr(record).encode("utf-8")).hexdigest()[:32]


def receipt_turns(through, raw):
    """Return the exact prepared turns, never infer absence from a partial index."""
    if type(through) is not int or through < 1 or not isinstance(raw, str) or len(raw) > 256000:
        return None
    try:
        receipt = json.loads(raw)
        spans = receipt["spans"]
        if (not isinstance(spans, list) or type(receipt["selected"]) is not int
                or len(spans) != receipt["selected"]
                or not all(isinstance(s, list) and len(s) == 3 and all(type(i) is int for i in s)
                           and 0 < s[0] <= through and 0 <= s[1] < s[2] for s in spans)
                or len({tuple(s) for s in spans}) != len(spans)):
            return None
        return tuple(sorted({s[0] for s in spans}))
    except (TypeError, KeyError, ValueError, RecursionError):
        return None


def _handoff_windows(db, sid):
    """The last few actual preparations, never manual previews or other sessions."""
    if sid is None:
        return ()
    recent = db.execute("""SELECT seq,coverage FROM deliveries
                           WHERE session_id=? AND event IN ('compact','resume','SessionStart')
                           AND seq<(SELECT MAX(seq) FROM sources WHERE session_id=?)
                           ORDER BY id DESC LIMIT 8""", (sid, sid))
    windows = {}
    for seq, raw in recent:
        if seq not in windows:
            windows[seq] = receipt_turns(seq, raw)
    return tuple(sorted((seq, sent) for seq, sent in windows.items() if sent is not None))


_REMINDER = re.compile(
    r"^(?:(?:我(?:之前|前面|刚才)?(?:说过|提过|说了)|再说一次|前面说的|别忘了|记得|我再强调一次)"
    r"(?:了|吗|啊)?[，,：:。！!？?\s]+|(?:as i said|as mentioned|a reminder|remember|i said|again|"
    r"i already (?:asked|said))[\s,:.!-]+)", re.I)


def _recoveries(windows, groups):
    """If the user repeats an omitted request, boost the NEW turn only.

    Exact source match, except for an optional introductory reminder. Do not
    resurrect old spans, generalize instructions or change retirement rules.
    """
    if not windows:
        return {}
    before = {}
    for through, sent in windows:
        for seq in range(through + 1, through + 5):
            before[seq] = through, sent
    seen, restored = {}, {}
    for seq, group in groups.items():
        if len(group) != 1:
            continue
        r = group[0]
        if (r["category"] != "goal" or r.get("turn_only") or r.get("paused_by")
                or r.get("slot") or r.get("review_turns") or r.get("restores")):
            continue
        body = r["body"].strip()
        if not 2 <= len(body) <= 512 or _SMALL_TALK.fullmatch(body):
            continue
        clean = _REMINDER.sub("", body, count=1).strip()
        if len(clean) < 2 or _SMALL_TALK.fullmatch(clean):
            continue
        if seq in before:
            through, sent = before[seq]
            prior = seen.get(body) or seen.get(clean)
            if prior and prior <= through and prior not in sent:
                restored[seq] = prior
        seen[body] = seen[clean] = seq
    return restored


def profile(db, project_id, agent, sid=None):
    # Older read-only ledgers may lack some or all preference tables.
    scope = project_id, agent
    tables = {row[0] for row in db.execute("""
        SELECT name FROM sqlite_master WHERE type='table'
        AND name IN ('memory_modes','memory_assist','memory_quotes')""")} if db is not None else set()
    if "memory_modes" not in tables:
        return Profile(stamp=_digest((scope, None, [], ())))
    config = db.execute("SELECT mode, revision FROM memory_modes WHERE project=? AND agent=?", scope).fetchone()
    assist = "off"
    if "memory_assist" in tables and db.execute(
            "SELECT 1 FROM memory_assist WHERE project=? AND agent=?", scope).fetchone():
        assist = "host"
    quotes = "standard"
    if "memory_quotes" in tables and db.execute(
            "SELECT 1 FROM memory_quotes WHERE project=? AND agent=?", scope).fetchone():
        quotes = "compact"
    votes = []
    counts = defaultdict(lambda: defaultdict(set))
    direct = {}
    for source_id, choice, form, digest, text in db.execute("""
        SELECT v.source_id,v.direction,v.form,t.digest,
               CASE WHEN v.form!='' THEN trim(t.body, char(9,10,11,12,13,32)) END
        FROM memory_votes v JOIN sources t ON t.id=v.source_id JOIN sessions s ON s.id=t.session_id
        WHERE v.project=? AND v.agent=? AND s.project=v.project AND s.agent=v.agent
        ORDER BY v.source_id""", scope):
        votes.append((source_id, choice, form, digest))
        direct[source_id] = choice
        if form:
            # A pasted CRLF or padding does not provide a second example.
            counts[form][choice].add(_digest(text.strip()))
    # A single contrary vote suspends generalization. Individual choices stand.
    learned = {form: next(iter(tally)) for form, tally in counts.items()
               if len(tally) == 1 and len(next(iter(tally.values()))) >= 2}
    mode = config[0] if config else "adaptive"
    windows = _handoff_windows(db, sid) if mode == "adaptive" else ()
    # Preserve the previous stamp for standard-format ledgers.
    revision = (scope, tuple(config) if config else None, votes, windows)
    if quotes == "compact":
        revision += (quotes,)
    return Profile(mode, _digest(revision), direct, learned, windows, assist=assist, quotes=quotes)


def session_stamp(db, profile_stamp, sid):
    if sid is None:
        return ""
    tail = db.execute("SELECT id,seq,created,digest FROM sources WHERE session_id=? ORDER BY seq DESC LIMIT 1",
                      (sid,)).fetchone()
    return _digest((profile_stamp, sid, tuple(tail))) if tail else ""


def defaults_profile(db, project_id, agent):
    """Use the inspector's session boundary. A startup marker can precede the first prompt."""
    if db is not None and db.execute("""
            SELECT 1 FROM sessions s WHERE s.project=? AND s.agent=?
            AND EXISTS (SELECT 1 FROM sources t WHERE t.session_id=s.id) LIMIT 1""",
            (project_id, agent)).fetchone():
        raise ChangedMemory("A conversation has started. Refresh first.")
    return profile(db, project_id, agent)


# A distinctive delimiter is necessary. Similar wording, language or a shared
# keyword is not enough to infer a preference. No matching on arbitrary URLs.
_LABEL = re.compile(r"^(?:【([^【】\n]{2,20})】|([\w][\w .-]{0,22}[\w])\s*(?:[:：](?!/)|[|｜]))\s*(?=\S)")
_GENERIC = frozenset(("re", "http", "https", "git", "user", "assistant", "system", "tool", "问题", "用户", "要求"))


_ASIDE = re.compile(
    r"^([a-z]+(?: [a-z]+){1,4}|[\u4e00-\u9fff]{4,10})\s*[,，、]\s*(?=\S)", re.I)


def _form(text):
    match = _LABEL.match(text)
    if match is None:
        # Recurring conversational openings also work without special syntax.
        opener = _ASIDE.match(text)
        if opener and len(opener[1]) >= 4:
            return _digest(("opener", opener[1].casefold()))
        return ""
    tag = unicodedata.normalize("NFKC", match[1] or match[2]).casefold()
    if tag in _GENERIC or not any(c.isalpha() for c in tag):
        return ""
    return _digest(("label", tag))


def validate_assist(agent, value):
    if value not in ("host", "off"):
        raise ValueError("Invalid assist setting")
    if agent == "doubao" and value == "host":
        raise ValueError("Doubao is capture-only and does not support host assist")


def validate_default(agent, op, value):
    if op == "assist":
        validate_assist(agent, value)
    elif not ((op == "mode" and value in ("adaptive", "classic"))
              or (op == "quotes" and value in ("standard", "compact"))):
        raise ValueError("Invalid default preference")


def update(ledger, project, agent, session, op, *, value=None, turn=None, stamp=None, defaults_stamp=None):
    """Change one preference. Handoff preparation never calls this method."""
    from .engine import project_key
    scope = project_key(project), agent
    with ledger._writer():
        db = ledger.db
        if defaults_stamp is not None:
            if session is not None or turn is not None or stamp is not None:
                raise ValueError("Default preferences cannot target a conversation")
            before = defaults_profile(db, *scope)
            if defaults_stamp != before.stamp:
                raise ChangedMemory("Preferences changed. Refresh first.")
        else:
            before = profile(db, *scope)
        sid = ledger.session(project, agent, session) if session is not None else None
        if stamp is not None and (not sid or not isinstance(stamp, str) or not stamp
                                  or stamp != session_stamp(db, before.stamp, sid)):
            raise ChangedMemory("Conversation or preferences changed. Refresh first.")
        if defaults_stamp is not None or op in ("mode", "assist", "quotes"):
            validate_default(agent, op, value)
        mode = before.mode
        if op == "mode" and turn is None:
            mode = value
        elif op == "assist" and turn is None:
            if value == "host":
                db.execute("INSERT INTO memory_assist(project,agent) VALUES (?,?) ON CONFLICT DO NOTHING", scope)
            else:
                db.execute("DELETE FROM memory_assist WHERE project=? AND agent=?", scope)
        elif op == "quotes" and turn is None:
            if value == "compact":
                # Create the optional table only on explicit opt-in, in the
                # same transaction as the preference and its revision.
                db.execute("""CREATE TABLE IF NOT EXISTS memory_quotes(
                    project TEXT NOT NULL, agent TEXT NOT NULL, PRIMARY KEY(project,agent)) WITHOUT ROWID""")
                db.execute("INSERT INTO memory_quotes(project,agent) VALUES (?,?) ON CONFLICT DO NOTHING", scope)
            elif before.quotes == "compact":
                db.execute("DELETE FROM memory_quotes WHERE project=? AND agent=?", scope)
        elif op == "reset" and value is None and turn is None:
            db.execute("DELETE FROM memory_votes WHERE project=? AND agent=?", scope)
        elif op == "rate" and value in ("more", "less", "undo") and type(turn) is int and 0 < turn < 2**63:
            source = db.execute("SELECT id,body FROM sources WHERE session_id=? AND seq=?", (sid, turn)).fetchone()
            if source is None:
                raise ValueError("Unknown source turn")
            source_id, body = source
            if value == "undo":
                db.execute("DELETE FROM memory_votes WHERE source_id=? AND project=? AND agent=?",
                           (source_id, *scope))
            else:
                if mode != "adaptive":
                    raise ValueError("Enable adaptive handoffs first")
                view = ledger.preview(project, agent, session)
                eligible = "can_reduce" if value == "less" else "can_rate"
                if not any(r["seq"] == turn and r.get(eligible) for r in view.rows):
                    raise ValueError("This turn is protected or inactive")
                db.execute("""INSERT INTO memory_votes(source_id,project,agent,direction,form)
                              VALUES (?,?,?,?,?) ON CONFLICT(source_id) DO UPDATE SET
                              direction=excluded.direction,form=excluded.form""",
                           (source_id, *scope, value, _form(body.strip())))
        else:
            raise ValueError("Invalid memory action")
        # All preferences share one revision in either mode.
        db.execute("""INSERT INTO memory_modes(project,agent,mode,revision) VALUES (?,?,?,?)
                      ON CONFLICT(project,agent) DO UPDATE SET mode=excluded.mode,revision=excluded.revision""",
                   (*scope, mode, secrets.token_hex(12)))
        return profile(db, *scope).summary()

# Priority may not be learned for an action or grant of authority.
_AUTHORITY = re.compile(
    r"\b(?:deploy|uploads?|push|pull request|commit|publis(?:h|hed)|releases?|delete|erase|"
    r"approv\w*|authori[sz]\w*|consent|permission|secrets?|tokens?|passwords?|credential\w*)\b|"
    r"部署|上线|发布|推送|提交|上传|删除|覆盖|授权|同意|批准|确认|账号|密码|权限|密钥|令牌|"
    + SHARING_GRANT, re.I)

# A negative example must be unambiguously non-directive. These vetoes cover
# operational status, questions, conditions and corrections that may look like
# a passing remark, even after a familiar prefix.
_GUARD = re.compile(
    r"[?？!！<>/\\\x60=]|(?:https?:|[a-z0-9_-]+\.[a-z]{1,8}\b)|"
    r"\b(?:no|not|never|(?:do|ca|did|could|does|wo|must)n['’]t|cannot|except|if|until|unless|when|"
    r"must|will|should|can you|approved?|allowed?|permission|authorize|access|credentials?|guarantee|"
    r"always|never|before|after|only|still|blocked|broken|bug|defect|risk|incorrect|wrong|lost|"
    r"crashes?|fails?|missing|errors?|warn|stopped|revert|restore|fix|prevent|avoid|test|tests|"
    r"withdraw(?:ing|n)?|withdrew|(?:retract|rescind)(?:ed|ing)?|revok(?:e[ds]?|ing)|"
    r"take (?:that |it )?back|cancel|discard|disregard|scratch that|misspoke|misread|"
    r"changed (?:my|our) minds?|was mistaken|made a mistake|no longer|"
    r"deploy|push|commit|delete|drop|remove|release|published|branch|passed|done|complete|completed|"
    r"regression|request|wish|want|like to|idea|mean|noticed that|expect|fault|issue|working|implement|make|add|ensure|keep|write|use|try|prefer|preserve|without|confirm|acceptance|"
    r"important|decision|todo|because|rather|actually|change|switch|build|run|set|send|save)\b|"
    r"不|没|请|必须|需要|希望|应该|要|想|再把|记下|只[选用带写说做改在]|最后|添加|补充|至少|最多|尚未|能否|麻烦|回归|反馈|用例|算上|排查|故障|建议|如果|除非|只[能可允许限给]|还是|别[再去动用替改把发碰写做让删加]|"
    r"暂[不缓停]|等我|允许|许可|授权|批准|确认|同意|权限|条件|限制|要求|问题|错误|修复|异常|故障|缺少|"
    r"无效|丢失|失败|通过|卡住|闪退|警告|崩溃|无法|打不开|风险|撤回|撤销|取消|恢复|替换|换成|"
    r"收回|作废|撤掉|改口|改主意|[说写弄搞算记想看读]错|想岔|口误|有误|纠正|更正|"
    r"改[成为用回动掉]|提交|上传|推送|发布|部署|分支|删|安装|测试|运行|执行|完成|待办|验收|决定|"
    r"注意|保留|确保|继续|再来|改一下|帮|给我|实现|导出|输出|加上|试试|记住|记得|重要", re.I)
# Never use the mere presence of "I", "is", "我" or a familiar label as
# evidence of irrelevance. An observed state can be the only bug description.
_CLAIM = re.compile(
    r"\b(?:preference|chose|chosen|asked|meant|blank|empty|freezes?|hangs?|unresponsive|"
    r"actual|expected|incorrect|looks? (?:off|odd)|locked|disabled|offline|ready|"
    r"answer|reply|respond|language|format|plan|owner|date|today by|tomorrow by)\b|"
    r"偏好|首选|喜欢|选[了择用]|指的是|我(?:是说|说的|说过)|应该|才对|最终|交付|只|仅|"
    r"页面|空白|白屏|黑屏|卡顿|消失|看不到|重叠|遮挡|加载|生效|答复|回复|回答|格式|语言|"
    r"方案|截止|期限|切记|采用|按.{0,16}(?:做|来|写|排)", re.I)
_ANCHOR = re.compile(
    r"[a-z][A-Z][A-Za-z]+|\b[A-Z]{2,}\b|[_#@%$€¥]|[“”「」\"『』]")
_SMALL_TALK = re.compile(
    r"(?:i(?: am|'m|’m) back|hi|hello|ok(?:ay)?|thanks?|back|我回来了|我来了|知道了|收到|谢谢|好的?)[.。,，!！ ]*", re.I)
# A standalone description of the user's surroundings or their own reading
# activity. Prefer extra context to treating a new request as an aside.
_PERSONAL = re.compile(
    r"^(?:(?:i|we)\s+(?:just|am|was|were|have|had|saw|got|[a-z]{2,20}ed)\b|"
    r"(?:刚才|刚刚|我|这边|现在|这会儿|今天|刚|眼下|手边).{0,32}(?:了|着|过|看到|看见|在))", re.I)
_INCIDENTAL = re.compile(
    r"(?:\b(?:i|we)(?:['’]ve| (?:just|am|was|have|had|were))? "
    r"(?:scrolled|skimmed|glanced|flipped|switched (?:tabs?|windows?)|reread|"
    r"looked (?:back|over|away)|took a break|got back|came back|turned the page)\b|"
    r"\b(?:coffee|tea|lunch|snack|breakfast|pencil|notebook|desk|window seat|weather|"
    r"raining|rain stopped|by the window|sticky note|paper copy)\b|"
    r"茶杯|喝(?:了|点|了点|了杯|了口)?茶|咖啡|吃饭|午饭|早餐|晚饭|窗外|靠窗|铅笔|座位|桌[上边]|纸质|手边|便签|"
    r"(?:我|刚才|刚|这边|现在|这会儿).{0,16}(?:切回|翻到|翻了|翻看|挪到|看了[一下遍眼]|"
    r"又看|读了|走神|放在|记在|看完|读完|换了个|歇了|休息了))", re.I)
_STATUS_DETAIL = re.compile(
    r"\b(?:read|readout|reading|measured|took|spent|timer|elapsed|batch|iteration|sample|counter)\b|"
    r"\d\s*(?:ms|milliseconds?|seconds?|毫秒|秒)|计时|耗时|读数|测得|测到|第\s*\d+\s*(?:轮|次|组|批|遍)", re.I)
_TOPIC = re.compile(r"[a-z]{4,32}|(?=[\u4e00-\u9fff]{2})[\u4e00-\u9fff]", re.I)
_COMMON = frozenset(("about", "after", "also", "before", "from", "have", "just", "look", "with",
                     "need", "only", "will", "this", "that", "then", "they", "please", "over",
                     "there", "here", "when", "where", "while", "your", "some", "what", "again",
                     "一下", "刚才", "现在", "这边", "刚刚", "之前", "这个", "那个", "我的", "我们",
                     "里面", "看到", "今天", "上次", "可以", "刚好", "还有", "先把", "我在"))


def _payload(text):
    label = _LABEL.match(text)
    if label is None:
        opener = _ASIDE.match(text)
        if opener and opener[1].casefold() in ("by the way", "just a note", "顺便一提", "说句题外话"):
            label = opener
    return text[label.end():] if label else text


def _topics(text):
    text = _payload(text).casefold()[:512]
    for token in _TOPIC.finditer(text):
        word = token[0] if len(token[0]) > 1 else text[token.start():token.start() + 2]
        if word not in _COMMON:
            yield word


def _incidental(text, reading):
    if not text or work(text) or _GUARD.search(text) or _CLAIM.search(text) or _SIGNIFICANT.search(text):
        return False
    content = _payload(text)
    if work(content) or _DIRECTED.search(content) or _REQUEST.search(content) or _ANCHOR.search(content):
        return False
    if reading and _STATUS_DETAIL.search(content):
        return True
    if any(c.isdigit() for c in content):
        return False
    if _SMALL_TALK.fullmatch(content):
        return True
    # A noun such as "notebook" is not evidence by itself. Look for an
    # observation made in the first person or a clearly marked aside.
    return bool(_INCIDENTAL.search(content) and
                (_payload(text) != text or _PERSONAL.match(content)))


def _nearby(turns, distance=7):
    """Three nearby observations establish a habit. Never fill the gaps."""
    window, marked = deque(), set()
    for n in turns:
        while window and n - window[0] >= distance:
            window.popleft()
        window.append(n)
        if len(window) >= 3:
            marked.update(window)
    return marked


def _linked(groups):
    for group in groups.values():
        for row in group:
            for name in ("review_turns", "restores"):
                yield from row.get(name, ())
            for key in ("paused_by", "conflict_with_turn", "restored_by", "corrects_turn"):
                if row.get(key):
                    yield row[key]


# A vote on an old observation must not break a tie against a later explicit
# correction of the same field. Match a whole subject within its scope.
_RETHINK = re.compile(
    r"^(?:i was wrong|we were wrong|i misspoke|i was mistaken|i changed my mind|we changed our minds?)"
    r"(?: about |[,:]\s*)|^(?:我(?:们)?(?:刚才|刚刚|之前)?(?:[说写弄搞算记想看读]错|改主意|改口)了?|"
    r"(?:更正|纠正)(?:一下)?)[，,：:]\s*")
_TAKE_BACK = re.compile(
    r"i (?:retract|withdraw|rescind) my (?:previous |earlier )?statement about (?:the )?([a-z0-9_ -]{3,64})|"
    r"我(?:收回|撤回)(?:刚才|之前)?关于([\u4e00-\u9fff]{2,24})的说法")
_UNCLEAR = re.compile(
    r"\b(?:if|unless|maybe|perhaps|possibly|probably|might|or|undecided|example)\b|"
    r"可能|或许|也许|大概|假如|如果|还是|或者|暂定|待定|比如")
_FIELD = re.compile(
    r"(?:the )?((?:my )?[a-z][a-z0-9_-]{2,31}(?: [a-z0-9_-]{1,32}){0,4}?)"
    r"(?:(?:, it)? (?:is|was|should be|must be)|, it['’]s) [\w.-]+(?: [\w.-]+){0,3}|"
    r"([\u4e00-\u9fff]{2,24}?)(?:应该是|应为|改为|改成|设为|是|为)[\w.-]{1,24}")
_COLOR_PREFERENCE = re.compile(r"(i (?:like|prefer)) an? ([a-z]+) ([a-z][a-z-]{2,30})")


def _boost_subject(text):
    if match := _FIELD.fullmatch(text):
        return match[1] or match[2]
    if match := _COLOR_PREFERENCE.fullmatch(text):
        from .lookback import _PALETTE
        if _PALETTE.fullmatch(match[2]):
            return match[1], match[3]


def _rating_field(body, *, include_observations=True):
    """Match a whole field within its label, retaining an explicit edit flag."""
    text = body.casefold().rstrip(".!。！")
    scope = ""
    edit = _RETHINK.match(text)
    if not edit and (label := _LABEL.match(text)):
        # Preserve distinct scopes such as Header: and Footer:.
        tag = (label[1] or label[2]).strip()
        if tag not in ("note", "aside", "随记", "备注", "旁注"):
            scope = tag
        text = text[label.end():]
        edit = _RETHINK.match(text)
    withdrawal = _TAKE_BACK.fullmatch(text)
    if withdrawal:
        subject = withdrawal[1] or withdrawal[2]
    elif edit:
        subject = _boost_subject(text[edit.end():])
    elif include_observations:
        subject = _boost_subject(text)
    else:
        return None, False
    if not subject or _UNCLEAR.search(text):
        return None, False
    return (scope, subject), bool(edit or withdrawal)


def _limit_more(groups, boosted):
    """Remove only the ranking bonus. Both quotes and the vote stay intact."""
    revised = set()
    first = min(boosted)
    for seq in reversed(groups):
        if seq < first:
            break
        row = groups[seq][0]
        if not row.get("can_rate"):
            continue
        # "I withdraw that definition" can mean a different remark. Only
        # pause a bonus on the immediately preceding whole observation,
        # without inferring a target or changing the underlying vote.
        if (seq in boosted and seq + 1 in groups
                and groups[seq + 1][0].get("previous_withdrawal")):
            row["memory_superseded"] = True
            boosted.discard(seq)
        key, edit = _rating_field(row["body"], include_observations=bool(revised and seq in boosted))
        if not key:
            continue
        if key in revised and not row.get("recovered_from_turn"):
            if seq in boosted:
                row["memory_superseded"] = True
            boosted.discard(seq)
        if edit:
            revised.add(key)


def personalize(groups, by_id, priorities, prefs, under_pressure):
    """Partition candidate turns, preserving their original spans and states."""
    stats = dict(**prefs.summary(), automatic=0, learned=0, repeated=0, reconsidered=0, deferred=0, saved_bytes=0)
    # The inspector attaches saved votes separately for display. They
    # must not reach either of the optional host selectors in classic mode.
    if not groups or prefs.mode != "adaptive":
        return stats, set(), None
    linked = set(_linked(groups))
    ranks = _ranks(groups, priorities)
    observations = []
    examples = defaultdict(list)
    pending = set()
    candidates = []
    newest = max(groups)
    first = min(groups)
    boosted = set()
    reconsider = {}
    observed_forms = {}
    repeats = {}
    recovered = _recoveries(prefs.windows, groups)
    # Only high frequency numeric telemetry may move out under budget pressure.
    readings = _serial_reports(groups, ranks)
    # Explicit tasks are anchors. Reconsider background if active work names it.
    # The index is transient, never stored or shared across sessions.
    topics = None
    for seq, group in groups.items():
        row = group[0]
        vote = prefs.votes.get(row["source_id"])
        if vote:
            for r in group:
                r["memory_vote"] = vote
        if (len(group) != 1 or row["turn_only"]
                or row.get("paused_by") or row.get("restored_by") or row.get("reported_done")
                or row.get("corrects_turn") or row.get("review_turns") or row.get("restores")
                or row.get("slot") or row.get("subject") or row.get("conflict_with_turn")
                or row["category"] != "goal" or seq in linked):
            continue
        text = row["body"]
        if (len(text) > 512 or text != by_id[row["source_id"]]["body"].strip()
                or "\n" in text or "\r" in text):
            continue
        if _AUTHORITY.search(text):
            continue
        row["can_rate"] = True
        if under_pressure and ranks[seq] < 80 and not vote:
            candidates.append(seq)
        reading = seq in readings
        reducible = (ranks[seq] < 80 and len(text) <= 260 and _incidental(text, reading))
        form = _form(text) if reducible or prefs.learned else ""
        match = prefs.learned.get(form)
        if reducible:
            row["can_reduce"] = True
        if match == "less" and (not reducible or seq in (first, newest)):
            match = None
        # Preserve the evidence of a habit even if one member receives an
        # explicit rating. A single vote must never change a neighbor's fate.
        if reducible and (not reading or under_pressure):
            observations.append(seq)
            if form:
                examples[form].append(seq)
                if not vote:
                    observed_forms[seq] = form
                    if form in repeats and match != "more":
                        reconsider[seq] = repeats[form]
        choice = vote or match
        if reducible and not vote and choice != "more":
            if topics is None:
                topics = {}
                for n, batch in groups.items():
                    if ranks[n] >= 80 or n == newest and not _form(batch[0]["body"]):
                        for part in batch:
                            for token in _topics(part["body"]):
                                topics[token] = n
            anchor = max((topics.get(t, 0) for t in _topics(text) if topics.get(t) != seq), default=0)
            if anchor:
                row["relevant_to_turn"] = anchor
                choice = "keep"
        if seq in recovered and not vote:
            row["recovered_from_turn"] = recovered[seq]
            stats["repeated"] += 1
            # A reassertion after an omission is a local counterexample to
            # the background classifier. Back off for *future* similar
            # observations only. Do not change votes or resurrect old turns.
            earlier = observed_forms.get(recovered[seq])
            if earlier:
                repeats[earlier] = seq
            choice = "more"
        elif match and not vote and choice == match and seq not in reconsider:
            row["memory_match"] = match
            stats["learned"] += 1
        if choice == "more":
            # Below explicit constraints, changes and checks. Not a pin.
            boosted.add(seq)
            continue
        if reducible and choice == "less":
            pending.add(seq)
    local_ranks, pool = None, set()
    if under_pressure and len(candidates) >= 4:
        local_ranks = ranks.copy()
        pool = stream_pool(groups, local_ranks, candidates, _topics) - boosted
        for seq in pool:
            groups[seq][0]["memory_stream"] = True
    auto = _nearby(observations)
    for turns in examples.values():
        if len(turns) >= 3:
            auto.update(turns)
    # A conversation made entirely of observations gives no indication
    # they are secondary. Explicit feedback remains effective.
    if len(observations) == len(groups):
        auto.clear()
    auto.discard(newest)
    auto.discard(first)
    auto.difference_update(boosted, pending)
    auto = {n for n in auto if not groups[n][0].get("relevant_to_turn")}
    for seq in reconsider.keys() & (auto | pending):
        groups[seq][0]["reconsidered_after"] = reconsider[seq]
        stats["reconsidered"] += 1
        auto.discard(seq)
        pending.discard(seq)
    for seq in auto:
        groups[seq][0]["memory_auto"] = True
    stats.update(automatic=len(auto))
    # Keep the rated turn out of automatic deferrals even when its extra
    # priority is no longer warranted. Reassertions use a separate signal.
    if under_pressure and boosted:
        _limit_more(groups, boosted)
    return stats, auto | pending, (ranks, readings, boosted, local_ranks, pool)
