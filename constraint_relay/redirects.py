"""Reconcile explicit course changes across a few related turns.

These are derived links. A match never updates the original ledger, and
undo can only follow a link to an ordinary, non-operational deliverable.
"""
from collections import Counter, defaultdict, deque, namedtuple
import re

from .evidence_filter import risky
from .holds import HoldState, _command, hold_transition
from .progress import _task, _title, completion_subject

# First isolate the withdrawn part of a request. Never match words in the
# *new* task against earlier instructions (e.g. "ditch A and put B there").
_CUE = re.compile(
    r"\b(?:cancel|cancellation|withdraw|ditch|drop|discard|forget|kill|scrap|remove|"
    r"abandon|undo|reinstate|restore|replace|reverse|cross|throw|take|bring|scratch)\b|"
    r"\bis off (?:the|our) (?:plan|list)\b|砍|取消|撤|划掉|删掉|作废|不用|不要了|放弃|恢复|收回|换掉", re.I)
# Treat apostrophes inside words as contractions, not quotation marks.
_QUOTED = re.compile(r"""["“”‘「」『』《》«»]|(?<![a-z])['’]|['’](?![a-z])""", re.I)
_UNCERTAIN = re.compile(
    r"[?？\x60<>]|(?:^|\s)(?:if|unless|after|before|until|once|maybe|perhaps|might|"
    r"assuming|example|hypothetical|instead of cancelling|don't|do not|not|never|"
    r"should|would|could|except|without|when|provided|whether|said|mentions?)\b|"
    r"如果|假如|要是|除非|但凡|之后|之前需要|前提|是否|假设|比如|例如|举例|翻译|说明一下|"
    r"但是|[，,。]但|只在|不含|不包[括含]|除外|除了|例外|(?:他|她|客户|对方|助手|文档|系统|同事|日志)(?:们)?说|"
    r"\b(?:but|excluding|except|only on|only in|apart from|partial|partially|subject to|pending)\b|"
    r"不要(?:把|去)?(?:撤|取消|砍|删|恢复)|别(?:再|去)?(?:撤|取消|砍|删|恢复)|未取消|没有|不再|并不|暂时|仅当|也许|考虑|可能|暂缓",
    re.I)
_PROTECT = re.compile(
    r"\b(?:never|prohibited|must|avoid|preserve|retain|protect|leave|unchanged|keep|"
    r"read[- ]only|security|privacy|authorization|confirmation|approval|rule|constraint|"
    r"permission|consent|secret|guardrails?|redact\w*|masking|credentials?|auth(?:entication)?|deploy\w*|push\w*|publish\w*|commit\w*|upload\w*|install|backup|"
    r"test|tests|verify|check|safety|review|limit|unless|without|until|if|don't|do not)\b|"
    r"不得|不要|取消授权|禁止|不能|许可|审批|必须|不许|保留|保持|务必|全程|仅限|限制|约束|"
    r"权限|授权|确认|同意|批准|备份|保护|安全|验证|测试|隐私|访问|部署|推送|发布|提交|上传|检查|审核|"
    r"脱敏|限流|帐号|账号|加密|凭据|密钥|鉴权|校验|审计|只读|审批|保密|私有",
    re.I)
_RESTORE = re.compile(
    r"^(?:please )?(?:(?:i |let['’]s )?(?:take back|reverse|undo|revert) "
    r"(?:the |that |my )?(?:cancellation|[\w -]{2,48} change)|"
    r"(?:reinstate|restore|bring back) (?:the |that |my )?(?:original|previous|exact|cancelled|canceled)\b)|"
    r"^(?:我(?:们)?(?:之前)?(?:收回|撤回)|撤回).{1,38}(?:改动|那句话|取消|撤销)|"
    r"(?:按|还是|依照).{0,24}(?:原样|最开始|第一版|原来|之前|最初).{0,16}恢复|恢复(?:最初|原来|第一版|原先)", re.I)
_REPLACE = re.compile(r"^replace (?:the|that|our|my) ([\w -]{3,65}?) with ", re.I)
_DROP = re.compile(
    r"^(?:(?:actually|correction|please)[,:]? )?(?:please )?(?:"
    r"(?:cancel|discard|ditch|forget|scrap|drop|abandon|kill|throw out|withdraw) (.+?)|"
    r"(?:take|cross) (.+?) off (?:the |my |our )?(?:list|plan).*|"
    r"remove (.+?) from (?:the |my |our )?(?:plan|spec|list|scope|requirements|backlog).*)$", re.I)
_CN_DROP = re.compile(
    r"^(?:请|先|把|将|之前的|原来的|我说的)*(?:"
    r"(.+?)(?:整个|这条|这项|已经|也|都|彻底|全部|一并|也就|先)*(?:取消|撤掉|撤销|撤了|作废|砍[掉了]|划掉|删掉|不要了|不用.{0,3}了)(?:了|吧|掉)*|"
    r"(?:取消|放弃|撤销|砍掉|删掉|划掉)(.{2,48}))$")
_POLICY_SUBJECT = re.compile(
    r"(.{2,18}?)(?:时|的时候|下)[那这][套个种].{0,12}(?:方法|方案|做法|流程|设置|逻辑)")
_ALL = re.compile(r"\band (?:its|all|the associated)\b|including|altogether|连同|一并|一起|和.+?都|以及", re.I)
_CUT = re.compile(
    r"[。！？!；;，,]|\.(?: |$)|\s+and\s+(?:add|create|make|do|put|use|switch|start|replace|work|leave|"
    r"build|fix|show|keep|write|draft|update|prepare|refactor)\b", re.I)
_PARTIAL = re.compile(r"\b(?:only|except|but|part of|just|one of|rather than)\b|局部|部分|只有|只(?:把|改|删|撤|取消)|其余|以外|除外|别的|仅|暂不", re.I)
_NEGATED = re.compile(r"不(?:要|用|必|再)?(?:把|去|继续)?(?:删|砍|取消|撤|放弃|恢复)|没(?:有)?(?:把|去)?(?:删|砍|取消|撤|放弃|恢复)|不用取消")
_WINDOW = 128


def _intent(text):
    """Require either a direct control or an explicit correction plus new scope."""
    if len(text) > 360 or not _CUE.search(text) or _QUOTED.search(text):
        return None
    text = text.casefold().strip()
    # "Don't just pause ... Cancel it" is an explicit correction to a
    # temporary deferral. A bare negation is never such a correction.
    if m := re.fullmatch(r"(?:don't|do not) just (?:put (.{2,55}) on hold|pause (.{2,55}))[.,;] +"
                         r"(?:cancel|drop|scrap) it(?: outright| completely)?(?: and .+)?[.!]?", text):
        obj = m[1] or m[2]
        if not _UNCERTAIN.search(text.split("just ", 1)[1]) and not _PROTECT.search(obj):
            return "drop", obj, False
    if _UNCERTAIN.search(text) or _NEGATED.search(text):
        return None
    if _RESTORE.search(text):
        return "restore", text, False
    if m := re.match(r"^(.{2,40})别只是(?:挂起|暂缓|暂停)[，,](?:整个)?(?:需求|任务)?都?(?:撤掉|取消|不要了)[。！]", text):
        return "drop", m[1], False
    if m := re.match(r"^(?:i(?:'ve| have)? (?:finished|completed) (.+?) myself, (?:so )?(?:take|cross) (?:that task|it) off|"
                     r"(.{2,40})我自己(?:写好|完成|做完)了[，,](?:从.{1,12})?(?:划掉|取消))[。.!！]", text):
        return "done", m[1] or m[2], False
    core = re.sub(r"^(?:actually|correction)[,:] +", "", text)
    head = _CUT.split(core, maxsplit=1)[0]
    if not head or _PARTIAL.search(head) or _PROTECT.search(head.replace("不要了", "")):
        return None
    if m := _REPLACE.match(head):
        return "replace", m[1], False
    control = _DROP.fullmatch(head) or _CN_DROP.fullmatch(head)
    if not control:
        return None
    target = next(x for x in control.groups() if x)
    # Deictic descriptions identify a former policy by its *condition*
    # ("登录时那套旧流程"). The generic policy name is not the subject.
    if m := _POLICY_SUBJECT.fullmatch(target):
        target = m[1]
    # Short commands are handled by exact, scoped matching. Require extra
    # evidence for a less literal match across a change of direction.
    if text.rstrip("。.!！ ") == head and not re.search(
            r"altogether|completely|for good|entire|off the list|from the (?:spec|plan|list)|"
            r"这个需求|这项任务|彻底|连同|一并|整个", head):
        return None
    # If the speaker enumerated the cancelled work after a comma, keep
    # those names but stop at the sentence boundary before any new task.
    if re.search(r"^(?:cancel all|之前的.+全部撤销)", core):
        if m := re.search(r"[,，] *(?:including )?([^。.!！]{3,70})[。.!！]", core):
            return "drop", m[1], True
    return "drop", target, bool(_ALL.search(head) or re.search(r", [^,.]{1,26} and all\b", core))


_FILLER = re.compile(
    r"\b(?:a|an|the|that|this|those|these|whole|entire|for|from|of|and|all|"
    r"work|plan|request|spec|idea|task|please|its|completely|altogether|good|original|"
    r"earlier|previous|cancellation|change|my|our|to|your|it|off|now|instead|also|"
    r"add|implement|write|fix|make|build|create|give|only|use|update)\b|"
    r"这个|这项|原来|原先|之前|那套|那个|那条|需求|计划|想法|任务|原样|整[个套]|之前|"
    r"我自己|写好了|一并|全部|一起|连同|彻底|直接|的|这[个项]|按我|第一版|完整|最开始|"
    r"不再|不用|做个|添加|加上|取消|恢复|删掉|砍掉|实现")
_TERM = re.compile(r"[a-z][a-z0-9-]*|[\u4e00-\u9fff]+")
_GENERIC = frozenset("file page button feature tool ui view guide command code part test component"
                     " change file project line output make plan other original"
                     " 功能 按钮 页面 工具 改动 列表 命令 项目 文档 内容 模块 文件 所有 这个 问题".split())
_SECOND_GOAL = re.compile(
    r"[。.!！]\s*\w|(?<!^)\b(?:and|also|plus|then)\s+(?:add|build|make|write|update|implement|fix|run|show|provide)\b|"
    r"并且|(?<!^)顺便|同时|另外|以及|还要|再加上|然后", re.I)
_ACTION = re.compile(
    r"^(?:please |also |then |while [\w' ]+, )*(?:add|implement|create|write|design|make|"
    r"build|fix|draft|work on|develop|put|show|set up)\b|"
    r"^(?:请|先|帮我|给)?(?:添加|做个|开发|写|整理|分析|创建|设计|实现|统计|生成|优化|查下|修复)", re.I)


def _terms(text):
    """Casefolded words and short Chinese character spans, used only as anchors."""
    tokens = set()
    for term in _TERM.findall(_FILLER.sub(" ", text.casefold())):
        if term.isascii():
            if term.endswith("ison") and len(term) > 8:
                tokens.add(term[:-4])
            elif term.endswith("e") and len(term) > 6:
                tokens.add(term[:-1])
            if len(term) > 7 and term.startswith("auto"):
                tokens.add(term[4:])
            if len(term) >= 6 and term.endswith("er"):
                tokens.add(term[:-2])
            if len(term) >= 5 and term.endswith("ies"):
                term = term[:-3] + "y"
            elif len(term) > 3:
                term = term.removesuffix("s")
            if len(term) > 2:
                tokens.add(term)
        else:
            # No substring stemming of single characters or permissions.
            for size in range(2, min(5, len(term)) + 1):
                tokens.update(term[i:i+size] for i in range(len(term) - size + 1))
    return tokens - _GENERIC



def _covers(target, text, together):
    """A common noun is insufficient when the edit names another scope.

    Require the object words in the old instruction too, including location,
    colour, identifiers, and platform. Ignore only grammatical framing of
    the withdrawal and inflections of the same word.
    """
    if together:
        target = re.split(r"\band (?:its|all|the associated)\b|连同|和|以及", target)[0]
    text = text.casefold()
    target = _FILLER.sub(" ", target)
    if any(n not in text for n in re.findall(r"\d+", target)):
        return False
    for word in _TERM.findall(target):
        if len(word) < 2 or word in text:
            continue
        if word.isascii():
            if word in {"in", "on", "at", "as", "with", "by", "for", "from", "entirely"}:
                continue
            if word == "scheduled" and re.search(r"\bevery \d|\bhourly|\bdaily", text):
                continue
            # The lexical roots must agree. The edit may use the agent noun
            # ("sorter" for "sort") or a plural.
            if _terms(word) & _terms(text):
                continue
        else:
            if together and word.startswith("定时") and re.search(r"每.{0,6}(?:时|分|天|周|秒)", text):
                word = word[2:]
            # Common grammatical wrapping of a clause. Named characters
            # inside the subject must still be present in the request.
            word = re.sub(r"^(?:加|做|写)|(?:方法|方案|功能|操作|改动|命令|规则)$", "", word)
            word = word.replace("跳转", "跳").replace("加", "")
            if all(c in text for c in word):
                continue
        return False
    return True


def _match(target, options, together):
    """Allow one identifiable target, or the target and its own elaboration."""
    anchors = _terms(target)
    if not anchors:
        return []
    matches = []
    for seq, text in options:
        overlap = anchors & _terms(text)
        if not overlap:
            continue
        # A lone qualifying fragment (e.g., "登录" in "登录页面") is
        # not a reference to the whole deliverable.
        strong = any((len(x) >= 4 if x.isascii() else len(x) >= 3) for x in overlap)
        literal = any(not x.isascii() and (text.startswith(x) or target.startswith(x))
                      for x in overlap)
        shared_short = any(not x.isascii() and len(x) == 2 for x in overlap)
        if shared_short and target.startswith(("改", "写", "删", "做", "加", "修")) and target[0] not in text:
            continue
        if not strong and not literal and len(overlap) < 2 and not (shared_short and (together or target[0] in text)):
            continue
        matches.append((seq, text, overlap))
        if len(matches) > 2 or (len(matches) > 1 and not together):
            return []
    if not matches:
        return []
    if not _covers(target, " ".join(m[1] for m in matches), together):
        return []
    # Do not let a partial name stand in for a second, independently
    # requested deliverable or interpret an unsupported modifier as scope.
    if len(matches) > 1:
        main, detail = matches
        if _ACTION.search(detail[1]) or not main[2] & detail[2]:
            return []
    return [m[0] for m in matches]


def _standalone(group, source):
    if (len(group) != 1 or len(source) > 360 or _PROTECT.search(source)
            or _QUOTED.search(source)
            or (re.search(r"\band\b", source, re.I)
                and not re.search(r"\b(?:that|which) [^.]+\band [a-z]+s\b", source, re.I))
            or re.search(r"^[^，,。]*[与和、]", source)
            or _SECOND_GOAL.search(source) or re.search(r"[?？\x60<>]", source)):
        return False
    return all(r["state"] == "active" and r["category"] == "goal"
               and not any(r.get(k) for k in ("slot", "turn_only", "paused_by", "review_turns",
                                               "subject", "conflict_with_turn")) for r in group)


# These frames name a single deliverable. Keep the topic of a change of
# plan as additional evidence, never discard a location in the preamble.
_Withdrawal = namedtuple("_Withdrawal", "name topic tail output", defaults=("", "", None))
_NAME = r"[a-z][a-z0-9-]*(?: [a-z][a-z0-9-]*){0,7}?"
_PLAN = re.compile(
    r"^(?:change of plans?|i(?:'ve| have)? changed my mind)"
    rf"(?: (?:for|about) (?:the |that |our )?({_NAME}))?[.!,:] +")
_RETHINK = re.compile(
    rf"i(?:'ve| have)? (?:gone off|decided against|changed my mind about) (?:the |that |our )?({_NAME})[.!] +"
    r"(?:please )?(?:cancel|drop|scratch|scrap) (?:it|that(?: (?:whole|entire) "
    r"(?:task|idea|feature|widget|addition|request))?)(?: entirely| completely| altogether)?[.!]?")
_WITHDRAW = re.compile(
    r"(?:please )?(scratch|drop|scrap|cancel|ditch|discard) (?:the |that |our )?"
    rf"(?:whole |entire )?({_NAME})( entirely| completely| altogether| for good)?")
_DELIST = re.compile(
    rf"(?:please )?(?:drop|remove) (?:the |that |our )?({_NAME}) "
    r"from (?:the |our |my )?(?:spec|specification|list|plan|scope|requirements|backlog)[.!]?")
_OUTPUT_CHANGE = re.compile(
    rf"(?:(?:the|that) ({_NAME}) is off (?:the|our) (?:plan|list)|"
    rf"(?:scratch|drop|scrap|cancel) (?:the|that) ({_NAME}) idea)"
    r" (?:altogether|entirely|completely|for good)[.!] +"
    r"((?:write|draft|create|make|give me) (?:an?|one) [a-z].*)")
_CN_PLAN = re.compile(
    r"([\w-]{2,24})(?:那条|这条|这项|那项)改一?下[，,] *(?:取消([\w-]{2,24})|([\w-]{2,24})取消)"
    r"[，,] *((?:换成|改成|改为|改用).+)")
_CN_RETHINK = re.compile(
    r"(?:我(?:们)?改主意了|计划有变|计划变了)[。！!，,：:] *请?(?:取消|撤掉|砍掉|放弃)"
    r"([\w -]{2,48}?)(?:这项任务|这个需求)?(?:[。！!，,] *(.*))?")
_CN_WHOLE = re.compile(
    r"(?:我改主意了[，,：:] *)?请?(?:把|将)?(?:前面|之前|原来)?(?:那个|那项|那条|的)?"
    r"([\w -]{2,48}?)(?:这项任务|这个需求)?也?(?:整个|整项|彻底)(?:换掉|撤掉|取消|砍掉|删掉)(?:了|吧)?"
    r"(?:[。！!，,] *(.*))?")
_REMAINDER = re.compile(
    rf"(?:deliver|ship|show|provide|include|output) only (?:the |our )?({_NAME})[.!]?|"
    r"只(?:交付|提供|显示|输出|做)(?:那|这)?(?:一?[个项条行份])?([\w-]{2,24}?)(?:就行|即可)?[。！!]?")
_DOUBT = re.compile(
    r"\b(?:if|unless|when|or|for now|temporarily|subject to|provided|assuming|except|only|"
    r"not|maybe|may|might|pending|example|quote|says?|said|wrote|suggest\w*|propos\w*|means?|"
    r"hypothetical|depending|instead of|on condition|as long as)\b|n't\b|"
    r"若|假如|建议|提议|提到|原话|示例|引用|据说|暂|要看|确定后|等我|再决定|除非|否则|不|别|才|只|吗|呢", re.I)
_GUARD = re.compile(
    r"\b(?:no|never|always|only|should|cannot|require\w*|ensure|prevent|forbid|restrictions?|constraints?|"
    r"guard\w*|rules?|limits?|consent|permissions?|polic(?:y|ies)|verification|validation|"
    r"credentials?|passwords?|access|encrypt\w*|backups?|audit\w*|checks?|approvals?|"
    r"private|internal|approved|local[- ]only|offline|confidential|sensitive|tokens?)\b|"
    r"需[要经]|要求|先问|征得|等我|再动|允许|严禁|避免|始终|规则|防止|上限|口令|密码|限制|离线|私密|敏感", re.I)

# Require the named work to be the direct object of an ordinary request.
# Matching a phrase after "add a label to ..." would erase a different task.
_EN_REQUEST = re.compile(
    r"(?:while you(?:'re| are) (?:at it|(?:in )?there|here), )?(?:(?:please|also|then) )*"
    r"(?:(?:add|build|create|make|design|write|draft|implement|develop|put|work on) (?:a |an |the |our )?|"
    r"give (?:the |my |our )?[\w-]+(?: [\w-]+){0,4} (?:a|an) )"
    r"(?:(?:new|small|little|simple|basic|compact|larger|large) )?"
    r"(?:(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten)-)?")
_LOCATION = re.compile(r" (?:on|in|to|next to|for|at|under|above|below) (?:[\w-]+ ){0,3}[\w-]+")
_CN_REQUEST = re.compile(
    r"(?:(?:给|为|在)[\w-]{1,16})?(?:做|加|添加|增加|开发|实现|创建|设计|生成|写|编写)"
    r"(?:一?[个项])?(?:按(?!钮)[\w-]{0,6})?")
_CN_TRANSFORM = re.compile(
    r"(?:(?:做|写|建|开发|创建)一?个小?(?:工具|脚本|程序|命令|插件)[，,])?(?:把|将)[\w-]{1,20}")


def _clear_change(text):
    """Separate the old name, its topic and any follow-up before matching."""
    text = text.casefold().replace("’", "'")
    if m := _DELIST.fullmatch(text):
        return _Withdrawal(m[1])
    if m := _OUTPUT_CHANGE.fullmatch(text):
        item = m[1] or re.search(r"\b(?:in its place|instead)(?:[.!]|$)", m[3])
        return _Withdrawal(m[1] or m[2], tail=m[3], output="item" if item else "format")
    if m := _CN_WHOLE.fullmatch(text) or _CN_RETHINK.fullmatch(text):
        return _Withdrawal(m[1].strip(), tail=m[2] or "")
    if m := _CN_PLAN.fullmatch(text):
        return _Withdrawal(m[2] or m[3], m[1], m[4])
    if m := _RETHINK.fullmatch(text):
        return _Withdrawal(m[1])
    plan = _PLAN.match(text)
    core = (text[plan.end():] if plan else text).removeprefix("let's ")
    cut = _CUT.search(core)
    head = core[:cut.start()] if cut else core
    tail = core[len(head):].lstrip(" .!;,").removeprefix("and ")
    m = _WITHDRAW.fullmatch(head)
    if not m or (m[1] != "scratch" and core == text and not m[3]):
        return None
    return _Withdrawal(m[2], (plan and plan[1]) or "", tail)


def _specific_name(name):
    generic = {"widget", "thing", "stuff", "control", "item", "element", "version", "option"}
    return any(len(w) >= 4 and w not in _GENERIC and w not in generic
               for w in (token.removesuffix("s") for token in _TERM.findall(_FILLER.sub(" ", name))))


def _remaining_goal(change, seq, groups, sources):
    """Recognize 'Deliver only A' when A is a distinct, existing goal."""
    m = _REMAINDER.fullmatch(change.tail)
    if not m:
        return None
    name = m[1] or m[2]
    if (_PROTECT.search(name) or _GUARD.search(name) or _DOUBT.search(name)
            or _UNCERTAIN.search(name) or not _terms(name) or _terms(name) & _terms(change.name)
            or re.search(r"\b(?:on|in|by|for|at|to|from|during|under|via|with|and)\b|[在向给和与]", name)):
        return None
    # Never withdraw this source. A goal may mention protected work and
    # still corroborate what remains, so do not consult the removal list.
    phrase = re.compile(r"\b" + re.escape(name) + r"\b" if name.isascii() else re.escape(name))
    found = None
    for n in range(seq - 1, 0, -1):
        if found is None and seq - n > _WINDOW:
            break
        if n not in groups:
            continue
        body = sources[n]["body"].strip()
        source = body.casefold()
        if not (match := phrase.search(source)):
            continue
        # A previous scope reduction and its complete reversal only
        # reasserted this surviving goal. Never skip a sibling or suffix.
        if all(r.get("reversed_by") and not r.get("_followup") for r in groups[n]):
            continue
        undo = _whole_restoration(groups[n])
        if undo and undo.kept and _mentions(undo.kept.casefold(), name):
            continue
        row = groups[n][0]
        if (found or len(groups[n]) != 1 or row["state"] != "active" or row["category"] != "goal"
                or row.get("paused_by") or row.get("turn_only") or row.get("slot")
                or len(body) > 360 or row["body"] != body or _QUOTED.search(body)
                or _DOUBT.search(body) or _UNCERTAIN.search(body) or _GUARD.search(body)):
            return None
        if name.isascii():
            if not _requested_object(source, match, "", True, False):
                return None
        elif (not re.fullmatch(r"[\w-]{0,20}(?:加|做|写|添加|增加|实现|生成|显示|输出)(?:一?[个项条行份])?",
                               source[:match.start()])
              or not re.fullmatch(r"[\u4e00-\u9fff]{0,3}[。！!]?", source[match.end():])):
            return None
        found = n
    return found


def _clear_scope(text, name, topic, tail):
    # Allow an inline command only in a separate, explicit new task.
    if tail.startswith(("改成", "改为", "改做", "换成", "改用")):
        text = text.removesuffix(tail) + re.sub(r"\x60[\w ./-]+\x60", "", tail)
    if (_QUOTED.search(text) or _UNCERTAIN.search(text) or _PARTIAL.search(text)
            or _DOUBT.search(text) or "\n" in text or "\r" in text
            or _PROTECT.search(name + " " + topic) or _GUARD.search(name + " " + topic)
            or not _terms(name) or _ALL.search(name)):
        return False
    if not tail:
        return True
    if (name in tail or (re.search(r"\b(?:keep|continue|still|remains)\b|继续|保留", tail)
                         and _terms(name) & _terms(tail))
            or re.search(r"\b(?:it|its|that|this|them|their|those|both|one|ones|existing)\b|"
                         r"^keep .+ (?:on|in|for) |它|^(?:这个|那个)", tail)):
        return False
    if m := re.match(r"(?:the |our )(.{1,48}) (?:is still|remains) ", tail):
        return _specific_name(m[1])
    return bool(re.match(
        r"(?:instead[ ,]+|now )?(?:add|build|make|put|write|start|use|switch|continue|fix|keep)\b|"
        r"(?:改成|换成|改为|改用|改做).+|[\w-]{1,12}就负责[\w-]{2,32}[。！!]?$|"
        r"[^，,。]{2,36}继续(?:做|修|写|开发)?[。！!]?$", tail))


def _object_pattern(name, topic):
    if name.isascii():
        if not _specific_name(name):
            return None
        return re.compile(r"\b" + re.escape(name) + r"(?![\w-])")
    if topic:
        # A named setting and its cancelled value must be related in the
        # same instruction. A shared noun by itself cannot select a setting.
        values = [name] + [name[:i] for i in range(2, len(name) - 1) if topic.endswith(name[i:])]
        return re.compile(re.escape(topic) + r"(?:改成|改为|设为|设置为|换成)(?:按|用)?"
                          + "(?:" + "|".join(map(re.escape, values)) + ")")
    # Chinese modifiers can omit 的. A format can also follow the action.
    parts = re.fullmatch(r"([\u4e00-\u9fff]{2,}?)的? *([a-z][a-z0-9-]+) *([\u4e00-\u9fff]{2,})", name)
    pattern = re.escape(name.replace("的", "").replace(" ", ""))
    if parts:
        pattern += rf"|(?P<format>{parts[1]}{parts[3]}(?:成|为|生成){parts[2]})(?![a-z0-9-])"
    return re.compile(pattern)


def _requested_object(source, match, topic, english, direct):
    before = source[:match.start()]
    after = source[match.end():].rstrip("。.！!")
    if english:
        # A direct withdrawal may shorten a unique compound noun. Require
        # an article and a single modifier, never a preposition or clause.
        if direct:
            before = re.sub(r" (an?|the) [a-z]+ $", r" \1 ", before)
        if not _EN_REQUEST.fullmatch(before) or re.search(r"\b(?:plus|as well as)\b", source):
            return False
        if direct and re.fullmatch(r" (?:that|which) [\w -]+", after):
            return not re.search(r"\band (?:\w+ (?:a|an|another)|adds?|builds?|creates?|makes?|writes?|fixes?)\b", after)
        if re.search(r"\band\b", source):
            return False
        if topic:
            if not re.search(r"\b" + re.escape(topic) + r"\b", source):
                return False
            after = after.removeprefix(" " + topic)
        return not after or bool(_LOCATION.fullmatch(after))
    if direct and not before and re.match(r"也?(?:做|写|实现|开发)(?:一下|出来)?[，,]", after):
        return not any(_ACTION.match(part) or re.match(r"另|还|再|并|顺带", part)
                       for part in re.split("[，,]", after)[1:])
    if re.search(r"和|与|及|并|、|同时|然后|还要|顺便|再加", source):
        return False
    before = re.sub(r"^(?:另外)?(?:请|先|帮我)*", "", before)
    if topic:
        return bool(re.fullmatch(r"(?:把|将)[\w-]{0,20}", before)
                    and re.fullmatch(r"(?:从\w{1,5}到\w{1,5})?", after))
    request = _CN_TRANSFORM if match.lastgroup == "format" else _CN_REQUEST
    return not after and bool(request.fullmatch(before))


def _description(name):
    """A purpose can precede the object in a short reference to it."""
    if name.isascii():
        return re.fullmatch(r"([a-z][a-z-]{2,}) ([a-z][a-z-]+(?: [a-z-]+)?)", name)
    return re.fullmatch(r"([\w-]{2,20}?)(?:的|[这那][个条项份套段种])([\w-]{2,16})", name)


def _described_request(parts, source):
    """Corroborate the relationship, not just the presence of both words."""
    action, noun = parts.groups()
    if action.isascii():
        # A purpose can also be a relative verb modifying the direct object.
        relative = re.search(r"\b" + re.escape(noun) + r"(?= (?:that|which) "
                             + re.escape(action) + r"(?:s|es)\b)", source)
        if relative:
            return (_EN_REQUEST.fullmatch(source[:relative.start()])
                    and _requested_object(source, relative, "", True, True))
        # "rotate action" -> "add a toolbar action to rotate the canvas".
        purpose = re.search(r"\b" + re.escape(noun + " to " + action) + r"\b", source)
        if not purpose or re.search(r"\b(?:and|plus|as well as)\b", source):
            return False
        prefix = source[:purpose.start()]
        return (not re.search(r"\b(?:of|to|for|in|on|with|about|from)\b", prefix)
                and re.fullmatch(r"(?:please |also )*(?:add|create|implement|build|make|design) "
                                 r"(?:an? |the )?(?:[a-z-]+ ){0,2}", prefix)
                and re.fullmatch(r"[\w -]*[.!]?", source[purpose.end():]))
    # A Chinese request may introduce the component and then state its
    # purpose in a single clause, with the verb after its object.
    clauses = re.split("[，,]", source)
    if len(clauses) != 2:
        return False
    head, detail = clauses
    if (not re.search(r"加|写|做|创建|开发|生成|设计|实现", head)
            or re.search(r"并|还要|以及|顺便|再|、|和|与", detail)):
        return False
    component = noun in head or (noun[-1] in "项条" and noun[:-1] in head
                                 and head.endswith(noun[-1]))
    return component and (action in detail or
                          (len(action) >= 3 and detail.find(action[1:]) >= 0
                           and detail.rfind(action[0]) > detail.find(action[1:])))


def _separate_output(text, change, seq, groups):
    """A complete replacement names a different deliverable in a new sentence."""
    name, tail = change.name, change.tail
    if (not _clear_scope(text, name, "", "") or _terms(name) & _terms(tail)
            or _PROTECT.search(tail) or _GUARD.search(tail) or _CUE.search(tail)):
        return False
    # An "off the plan" status alone does not establish a replacement.
    if change.output == "item":
        request, _, follow_up = tail.rstrip(".!").partition(". ")
        if not re.fullmatch(r"[\w -]+ (?:in its place|instead)", request):
            return False
        if re.search(r"\b(?:one(?!-)|version|replacement|copy)\b", request):
            return False
        if follow_up:
            # A separate status must refer to another live goal. Require
            # two distinct words so two stems of one word cannot suffice.
            words = _terms(follow_up) & set(_TERM.findall(follow_up))
            if not re.fullmatch(r"(?:i|we)\b[\w' -]+", follow_up) or not any(
                    len(words.intersection(_TERM.findall(r["body"].casefold()))) >= 2
                    for n in range(max(1, seq - _WINDOW), seq) for r in groups.get(n, ())
                    if r["state"] == "active" and r["category"] == "goal"
                    and len(r["body"]) <= 360 and name not in r["body"].casefold()):
                return False
        tail = tail.replace("in its place", "instead")
    # A possessive can describe each new entry in a quantified output,
    # but cannot borrow details from the thing being withdrawn.
    if re.search(r"\bits\b", tail.partition(", ")[0]):
        return False
    return not re.search(r"\b(?:it|that|this|them|their|those|both|ones|existing|old|original)\b", tail)


def _output_request(source, match, change):
    """Require a single creation request, with the name as its object or format."""
    before = source[:match.start()]
    after = source[match.end():].rstrip(".!")
    if _CUE.search(source) or re.search(
            r"\b(?:and|plus|fix|issues?|problems?|bugs?|errors?|fail\w*|crash\w*|broken|"
            r"missing|mandatory|local|wait|hold)\b", source):
        return False
    if change.output == "item":
        if not re.fullmatch(r"(?:please )?(?:write|draft|create) an? (?:(?!non-)[a-z]+(?:-[a-z]+)? )?", before):
            return False
        location, _, detail = after.partition(", ")
        return bool(re.fullmatch(r"(?: (?:for|in) the (?:[a-z-]+ ){0,2}[a-z-]+)?", location)
                    and (not detail or re.fullmatch(r"(?:starting|ending) with (?:how|where) to [\w -]+", detail)))
    # In "make the X a Y", a request for a different Y must explicitly
    # refer to X again. Never treat the format alone as the whole job.
    owner = re.fullmatch(r"(?:please )?make the (?:[a-z-]+ )?([a-z-]{4,}) an? (?:[a-z-]+ )?", before)
    return bool(owner and _specific_name(owner[1])
                and re.fullmatch(r"(?: (?:grouped|sorted|ordered) by [\w -]+)?", after)
                and re.fullmatch(r"[\w -]+ (?:in|for) the " + re.escape(owner[1])
                                 + r"(?:, one (?:for each|per) [\w -]+)?[.!]?", change.tail))


def _clear_match(change, direct, remaining, seq, groups, sources):
    """Count mixed and paused mentions as competitors, never as targets."""
    name, topic, tail = change.name, change.topic, change.tail
    text = sources[seq]["body"].strip().casefold()
    if remaining:
        text, tail = text.removesuffix(tail), ""
    if change.output:
        if not _separate_output(text, change, seq, groups):
            return []
    elif not _clear_scope(text, name, topic, tail):
        return []
    phrase = _object_pattern(name, topic)
    if not phrase:
        return []
    # "from the plan" describes the withdrawal, not an object or location.
    # Do not let that framing license a shortened title.
    listed = _DELIST.fullmatch(text)
    description = _description(name) if (direct or listed) and not change.output else None
    found = []
    for n in range(seq - 1, 0, -1):
        # Only a recent turn can be withdrawn. Once one matches, an older
        # live namesake still vetoes it, even across a long gap.
        if not found and seq - n > _WINDOW:
            break
        if n not in groups or not any(r["state"] == "active" or (r.get("replaced_by") or 0) >= seq
                                      for r in groups[n]):
            continue
        if found and len(groups[n]) == 1 and groups[n][0].get("reported_done"):
            # A confirmed closure predating this new request is not a rival.
            continue
        if (_whole_restoration(groups[n]) and any(_covers(name, sources[i]["body"], False)
                                                  for i in groups[n][0]["restores"])):
            # The undo and the request it reinstated are one candidate.
            continue
        body = sources[n]["body"].strip()
        source = body.casefold().replace("’", "'")
        if not name.isascii():
            source = source.replace("的", "").replace(" ", "")
        match = phrase.search(source)
        # The original direct-command grammar also supports descriptive
        # names whose words occur in a different order in the request.
        if not match:
            if not description:
                continue
            a, b = description.groups()
            anchors = (a, b) if name.isascii() else (a[1:], b[:-1])
            if not all(word in source for word in anchors):
                continue
            if len(body) > 360:
                return []
            if not _match(name if listed else direct, [(n, body)], False):
                continue
            if not _described_request(description, source):
                return []
        if (found or n == remaining or groups[n][0]["body"] != body
                or not _standalone(groups[n], body.removeprefix("另外"))
                or _GUARD.search(source) or _DOUBT.search(source) or _UNCERTAIN.search(source)):
            return []
        if match:
            if phrase.search(source, match.end()):
                return []
            if change.output:
                if not _output_request(source, match, change):
                    return []
            elif not _requested_object(source, match, topic, name.isascii(), direct and not listed):
                return []
        found.append(n)
    return found


def _retire(group, turn, key):
    for row in group:
        row.update(state="retired", replaced_by=turn, repeated=False)
        row[key] = turn


def _reactivate(row):
    for field in ("cancelled_by", "replaced_by", "repeated"):
        row.pop(field, None)
    row["state"] = "active"


# A control owns its own sentence, never the next one. If a new imperative
# shares a span with it, keep the entire suffix, including its qualifiers.
_JOIN = re.compile(r" and +|[，,；;] *(?:and )?", re.I)
_DEPENDENT = re.compile(
    r"\b(?:it|its|them|their|that|this|those|same|one|ones|existing)\b|"
    r"它|这个|那个|原来|原先|同一个", re.I)


def _parts(text):
    if cut := _JOIN.search(text):
        return text[:cut.start()].rstrip(), text[cut.end():]
    return text.rstrip("。.!！"), ""


def _independent(text):
    if _DEPENDENT.search(text):
        return False
    core = text.casefold().rstrip("。.!！")
    return bool(_task(core) or _ACTION.match(core)
                or re.match(r"(?:now |instead )?(?:use|start|update|prepare|refactor)\b|新增|增加|编写|做", core))


def _repeat_command(text, intent):
    """Isolate an exact cancellation, possibly followed by a distinct task."""
    core, tail = _parts(text.casefold())
    if intent and (intent[0] != "drop" or intent[2]):
        return None
    if tail and (not intent or not _independent(tail) or _DOUBT.search(tail)
                 or _PARTIAL.search(tail) or _mentions(_name(intent[1]), tail)):
        return None
    if len(core) > 160 or re.search(r" (?:for now|yet)$|^请?(?:暂时|先)", core):
        return None
    core = core.removesuffix(" again").removeprefix("再次")
    command = _command(core)
    if not command and intent and _DROP.fullmatch(core):
        return re.sub(r"^(?:the |a |an |our )", "", intent[1]), core
    if not command or command[0] != "cancel" or not isinstance(command[1], str):
        return None
    return command[1], core


def _separate_rule(row):
    # A standalone prohibition is a sibling. A qualification on the
    # reversal ("only on mobile", "if approved") is not.
    text = row["body"].strip().casefold()
    return (not _CUE.search(text) and not _DEPENDENT.search(text) and not _PARTIAL.search(text)
            and text.startswith(("never ", "do not ", "don't ", "always ", "no ", "stay offline",
                                 "work offline", "全程", "禁止", "请勿", "不要", "保持离线")))


def _controls(text, group):
    """Read the whole turn for vetoes; resolve only positively identified controls."""
    intent = _intent(text)
    first = group[0]["body"]
    if len(group) == 1:
        return intent, _repeat_command(first, intent)
    if _QUOTED.search(text):
        return None, None
    if any(_RESTORE.search(r["body"]) for r in group):
        if all(_separate_rule(r) or not _UNCERTAIN.search(r["body"]) for r in group):
            return ("restore", text, False), None
        return None, None
    if not all(_separate_rule(r) or _independent(r["body"]) or _repeat_command(r["body"], None)
               for r in group[1:]):
        return intent, None
    # A separate "Never ..." may have vetoed the *whole* text above.
    # Only the affirmative first sentence can supply a cancellation.
    if not intent and all(_separate_rule(r) for r in group[1:]):
        intent = _intent(first)
        if not intent and (command := _repeat_command(first, None)):
            intent = ("drop", command[0].split(":")[-1], False)
    return intent, _repeat_command(first, intent) if intent else None


def _name(text):
    return _title(re.sub(r"^(?:the |a |an |our )", "", text.casefold()))


_WORD_CHAR = re.compile(r"[\w-]")


def _mentions(name, text):
    if " @ " in name:
        return name in _titles(text)
    if not name.isascii():
        return name in text
    # Literal token boundaries, without compiling a pattern per user title.
    i = text.find(name)
    while i >= 0:
        end = i + len(name)
        if not ((i and _WORD_CHAR.fullmatch(text[i - 1]))
                or (end < len(text) and _WORD_CHAR.fullmatch(text[end]))):
            return True
        i = text.find(name, i + 1)
    return False


def _titles(body):
    task = _task(body.casefold().rstrip("。.!！"))
    return tuple(_title(t) for t in task[1]) if task else ()


# A mention may veto a match even when its enclosing task is too complex
# to withdraw. Index literal words (characters for unsegmented text) locally.
_ANCHOR = re.compile(r"[a-z0-9_-]+|[\u4e00-\u9fff]")


def _competitors(rows):
    index = defaultdict(list)
    for row in rows:
        if row["turn_only"] or row["slot"]:
            continue
        body = row["body"].casefold()
        head, tail = _parts(body) if len(body) <= 360 else (body, "")
        if tail and (_RESTORE.match(head) or _repeat_command(head, None)):
            # Joined requests exist before their excerpt is materialized.
            entry = row["seq"], None, tail
        elif _ACTION.match(body) or (row["category"] == "goal" and not _CUE.search(body)):
            entry = row["seq"], row, body
        else:
            continue
        for key in set(_ANCHOR.findall(entry[2])):
            index[key].append(entry)
    return index


def _competing_request(index, name, seq, exclude):
    name = _name(name.split(":")[-1])
    word = _ANCHOR.search(name)
    if not word:
        return True
    for n, row, body in index.get(word[0], ()):
        if n >= seq:
            break
        if n in exclude or (row and row.get("reported_done")):
            continue
        if row and row["state"] != "active" and (row.get("replaced_by") or 0) < seq:
            continue
        if _mentions(name, body):
            return True
    return False


def _reverse(controls, turn):
    for row, tail in controls:
        _retire([row], turn, "reversed_by")
        if tail:
            row["_followup"] = tail


def _retire_undo(group, turn, groups):
    """A paused or retired task no longer needs its prior restart instruction."""
    marker = next((r for r in group if r.get("restores") and r["state"] == "active"), None)
    if not marker or any(groups[n][0]["state"] == "active" and not groups[n][0].get("paused_by")
                         and groups[n][0].get("restored_by") == marker["seq"]
                         for n in marker["restores"]):
        return
    request = _restoration(group)
    if request and request.controls[0][0] is marker:
        _reverse(request.controls, turn)


def _keep_followups(rows, groups, affected, counts):
    """Materialize exact suffixes once. Keep old spans for historical receipts."""
    added = False
    for seq in affected:
        group = groups[seq]
        for i in range(len(group) - 1, -1, -1):
            row = group[i]
            if tail := row.pop("_followup", None):
                group.insert(i + 1, dict(seq=seq, source_id=row["source_id"],
                                         start=row["stop"] - len(tail), stop=row["stop"],
                                         body=tail, kind=row["kind"], slot=None, value=None,
                                         turn_only=False, scope=row["scope"], category="change", state="active"))
                counts[seq] += 1
                added = True
    if added:
        rows[:] = [row for group in groups.values() for row in group]


# A replacement can identify a setting by both its owner and its previous
# result. The trigger belongs to that result only in a single assignment.
_RESET = re.compile(
    r"([\u4e00-\u9fff]{3,12})[这那][条项](?:整个|彻底)(?:取消|撤掉)吧?[，,。] *"
    r"([\u4e00-\u9fff]{1,10}(?:框|栏|页|列表|面板|窗口|菜单|视图|按钮))"
    r"(?:改成|改为|换成)(?:只在)?([\u4e00-\u9fff]{2,24})[。！]?")
_LIST_EDIT = re.compile(
    r"([\u4e00-\u9fff]{2,12})(?:这块|这部分|方面)我?(?:改主意了|调整如下)[：:]\r?\n"
    r"[-*] *(?:取消|撤掉)(只看|只显示|只展示)([\u4e00-\u9fff]{2,12})的(筛选器?|按钮|选项|开关|视图)"
    r"。?\r?\n[-*] *([\u4e00-\u9fff]{2,36})。?(?:\r?\n([\u4e00-\u9fff]{2,12})保留。?)?")
_MIXED = re.compile(
    r"和|与|及|并|或|同时|另外|还要|然后|顺便|其余|仅|部分|除外|也要|再|先|未|没|才|后|"
    r"改回|恢复|照旧|照做|依然|仍|转述|翻译|有人|他说|修复|失败|出错|报错|崩溃|故障|删除")


def _unsafe_selection(text):
    return any(pattern.search(text) for pattern in (_MIXED, _PROTECT, _GUARD, _DOUBT, _UNCERTAIN))


def _selection_request(text):
    """Return a competing-name pattern and a stricter whole-request pattern."""
    if m := _RESET.fullmatch(text):
        value, owner, new = m.groups()
        if value in new or _unsafe_selection(" ".join(m.groups())):
            return None
        return value, rf"(?:把|将){owner}(?:改成|改为)(?:用户([\u4e00-\u9fff]{{2,12}})就)?{value}"
    if m := _LIST_EDIT.fullmatch(text):
        topic, display, short, control, rest, retained = m.groups("")
        # In a bulleted revision the heading can supply a shortened subject.
        # Only a requested UI control can be removed, never a visibility rule.
        if (not topic.startswith(short) or control in rest + retained or short in retained
                or re.search(r"原|旧|那|这|它|该|前者", retained)
                or _unsafe_selection(" ".join((topic, rest, retained)))):
            return None
        return control, (rf"(?:(?:给|为|在)([\u4e00-\u9fff]{{1,10}}))?"
                         rf"(?:加|添加|增加|做)一?个{display}{topic}的{control}")
    return None


def _selection_target(request, seq, groups, sources):
    """One recent, ordinary request. Older or mixed namesakes veto the link."""
    anchor, pattern = request
    found = None
    for n in range(seq - 1, 0, -1):
        if not found and seq - n > _WINDOW:
            break
        if n not in groups or anchor not in sources[n]["body"]:
            continue
        group = groups[n]
        if not any(r["state"] == "active" or (r.get("replaced_by") or 0) >= seq for r in group):
            continue
        row = group[0]
        body = sources[n]["body"].strip()
        core = body.removeprefix("另外").rstrip("。！")
        match = re.fullmatch(pattern, core)
        if (found or len(group) != 1 or row["body"] != body or row["state"] != "active"
                or row["category"] not in ("goal", "change") or row["slot"] or row["turn_only"]
                or any(row.get(k) for k in ("paused_by", "review_turns", "subject", "restored_by"))
                or not match or _unsafe_selection(match[1] or "") or _PROTECT.search(core)
                or _GUARD.search(core) or _UNCERTAIN.search(core)):
            return None
        found = n
    return found


# Parse positive instructions as whole clauses. A shared noun elsewhere in the
# prompt cannot supply a missing target, or turn reported speech into an undo.
_Undo = namedtuple("_Undo", "name change controls reference kept ordered")
_BARE = re.compile(r"(?:let['’]s )?(?:undo|reverse) (?:the|that) cancellation|撤回刚才的取消", re.I)
_REFERENCE = re.compile(
    rf"i take back (?:the |that |my )?cancellation of (?:the |our )?({_NAME})|"
    r"我?(?:收回|撤回)(?:删掉?|取消|撤掉|砍掉)([\w-]{2,24})那句话", re.I)
_RETAINED = re.compile(r"之前说只(?:交付?|做|提供|输出)([\w-]{2,24})那条作废了")
_ALONGSIDE = re.compile(rf"\balongside (?:the |our )?({_NAME})[.!]?$", re.I)
_KEEP = re.compile(r"([\w-]{2,24}?)(?:仍然|继续|还)?留着")
_NAMED = re.compile(
    rf"(?:please )?(?:(?:restore|reinstate|bring back) (?:my |the |that )?"
    rf"(?:original|previous|exact|canceled|cancelled) |undo (?:the |that )?cancellation of )"
    rf"({_NAME})(?: exactly)?(?: as (?:before|(?:i|we) (?:first |originally )?"
    r"(?:specified|described|requested)(?: it)?)| with (?:the |its )?(?:behaviou?r|details) "
    r"(?:i|we) (?:described|specified) (?:earlier|previously))?|"
    r"请?恢复(?:最初|原来|第一版|原先)的?([\w-]{2,36})|"
    r"([\w-]{2,36}?)(?:按|依照)我?(?:最开始|原来|第一版|之前|最初)(?:提|说)?的?(?:那套)?"
    r"(?:完整)?(?:要求|操作细节|细节|说明|方案)(?:原样)?恢复", re.I)
_CHANGE_NAME = re.compile(rf"(?:undo|reverse|revert) (?:the |that |my )?({_NAME}) change", re.I)
_POLICY_UNDO = re.compile(
    r"我?(?:撤回|收回)([\w-]{3,24}?)的(?:更改|改动|修改)[，,] *"
    r"([\w-]{2,24}?)(?:时|的时候|下)?还是恢复(?:第一版|原来|最初)(?:流程|方案|设置|"
    r"那?两(?:级|步|段|项)([\w-]{2,8}?)(?:[，,] *(?:先后)?顺序也?按原来的)?)")
_TWO_PART = re.compile(r"two-(?:part|stage|step|level) (.+)")
_ORDER = re.compile(r" in (?:its|the) original order$", re.I)
_SEQUENCE = re.compile(
    r"[^,;.!]+[,;] *(?:and )?then [^,;.!]+[.!]?|"
    r"(?:[^，,。]+[，,] *)?[^，,。]*先[^，,。]+[，,] *再[^，,。]+[。！]?", re.I)
_VALUE = re.compile(r"直接((?:开|看|用|显示|采用)[\w-]{2,24})[。！]?")
_REQUEST_SUFFIX = re.compile(r"(?:这个需求|这项任务)$")


def _restoration(group):
    """Identify one undo and its exact spans, including a paired clarification."""
    controls = []
    name = change = reference = kept = ordered = None
    for row in group:
        body = row["body"].strip()
        text = body.rstrip("。.!！")
        if policy := _POLICY_UNDO.fullmatch(text):
            if controls:
                return None
            change, name, ordered = policy.groups()
            controls.append((row, ""))
            continue
        if prior := _REFERENCE.fullmatch(text) or _RETAINED.fullmatch(text):
            if controls:
                return None
            if prior.re is _REFERENCE:
                reference = _name(prior[1] or prior[2])
            else:
                kept = prior[1]
            controls.append((row, ""))
            continue
        head, tail = _parts(body)
        # A restatement of the surviving output is part of the scope edit
        # only when the withdrawal itself identified that other goal.
        if not tail and (suffix := _ALONGSIDE.search(head)):
            head, tail = head[:suffix.start()].rstrip(), suffix[0]
        if tail and (other := _KEEP.fullmatch(head) or _ALONGSIDE.fullmatch(tail)):
            if kept and kept != other[1]:
                return None
            kept = other[1]
            if other.re is _KEEP:
                head = tail.rstrip("。.!！")
            tail = ""
            if not _NAMED.fullmatch(head):
                return None
        if change:
            head = _ORDER.sub("", head)
        if match := _NAMED.fullmatch(head):
            if name:
                return None
            name = next(part for part in match.groups() if part)
        elif match := _CHANGE_NAME.fullmatch(head):
            if controls:
                return None
            change = match[1]
        elif not _BARE.fullmatch(head):
            if _RESTORE.search(text):
                return None
            if _independent(text) or _separate_rule(row):
                continue
            return None
        elif controls:
            return None
        if tail and (not _independent(tail) or _RESTORE.search(tail)
                     or (name and _mentions(_name(name), tail.casefold()))):
            return None
        controls.append((row, tail))
    if not controls or ((reference or kept) and not name):
        return None
    # A standalone "undo the X change" must identify X itself. In a paired
    # "undo B, restore A" both ends must be corroborated independently.
    return _Undo(_name(name or change or ""), change if name else None, controls, reference, kept, ordered)


def _whole_restoration(group):
    """Only pure undo instructions are redundant with their restored source."""
    if group[0].get("restores"):
        undo = _restoration(group)
        if undo and len(undo.controls) == len(group) and not any(tail for _, tail in undo.controls):
            return undo
    return None


def _described_object(name, body):
    """Verify a long request's object before reusing its withdrawal title."""
    if (not name or _titles(body) or _GUARD.search(body) or _DOUBT.search(body)
            or _UNCERTAIN.search(body)):
        return None
    source = body.casefold()
    phrase = _object_pattern(name, "")
    if phrase and (match := phrase.search(source)) and _requested_object(source, match, "", name.isascii(), True):
        return name
    if name.isascii():
        parts = _description(name)
        return parts[2] if parts and _described_request(parts, source) else None
    clauses = re.split("[，,] *", source)
    if len(clauses) >= 2 and (prefix := _CN_REQUEST.match(clauses[0])):
        noun = clauses[0][prefix.end():]
        action = name.removesuffix(noun)
        if (len(noun) >= 2 and name.endswith(noun) and len(action) >= 2
                and clauses[1].startswith(action[0]) and _covers(action, clauses[1], False)):
            return noun
    return None


def _matches_change(change, ordered, old, control, value):
    """Validate the new value separately from the old subject and any sibling."""
    change = change.casefold()
    if _mentions(change, old.casefold()):
        return False
    row, tail = control
    edit = row["body"].removesuffix(tail).casefold()
    if ordered and not _SEQUENCE.fullmatch(old):
        return False
    if value:
        return value == change and (not ordered or ordered in _parts(edit)[0])
    swap = _REPLACE.match(edit)
    if not swap or (ordered and ordered != swap[1]):
        return False
    new = edit[swap.end():]
    return _mentions(change, new) and not _GUARD.search(new) and not risky(new)


class _Cancellations:
    """Replay-local links. Only exact old titles can win a named restoration."""
    def __init__(self):
        self.links = {}
        self.titles = defaultdict(set)

    def add(self, seq, subject, earlier, groups, *, whole=False, remaining=None):
        group = groups[seq]
        value = None
        if whole:
            controls = [(r, "") for r in group]
        else:
            head, tail = _parts(group[0]["body"])
            if tail and not _independent(tail):
                # A changed setting can be reversed only as an explicit pair.
                value = _VALUE.fullmatch(tail)
                if (not value or not _POLICY_SUBJECT.fullmatch(head.removesuffix("不要了"))
                        or _GUARD.search(tail) or risky(tail)
                        or _DOUBT.search(tail) or re.search(r"并|和|与|再|然后|另外|以及|同时", tail)):
                    return
                tail = ""
            controls = [(group[0], tail)]
        titles = _titles(groups[earlier[0]][0]["body"]) if len(earlier) == 1 else ()
        if not titles and _covers(subject, " ".join(groups[n][0]["body"] for n in earlier), False):
            titles = (_name(_REQUEST_SUFFIX.sub("", subject)),)
        self.links[seq] = earlier, controls, titles, remaining, value and value[1]
        for title in titles:
            self.titles[title].add(seq)

    def take(self, request, seq, groups, sources, rivals):
        name, change, parts, reference, kept, ordered = request
        bare = _BARE.fullmatch(_parts(parts[0][0]["body"].strip())[0])
        if reference and len(reference) > len(name):
            name, reference = reference, name
        if change and not self.titles.get(name) and (pair := _TWO_PART.fullmatch(name)):
            name = ordered = pair[1]
        if name:
            matches = self.titles.get(name, ())
            if len(matches) != 1:
                return None
            undo = next(iter(matches))
        else:
            undo = seq - 1
        if undo not in self.links:
            return None
        earlier, controls, titles, remaining, value = self.links[undo]
        if ((remaining and not name) or (value and not change)
                or any(row["state"] != "active" for row, _ in controls)
                or (not name and any(_CUE.search(r["body"]) for r in groups[undo][1:]))
                or any(r.get("cancelled_by") != undo for n in earlier for r in groups[n])
                or any(_competing_request(rivals, title, seq, earlier) for title in titles)
                or any(_PROTECT.search(r["body"].replace("不要了", "")) for r, _ in controls)):
            return None
        if kept:
            if not remaining or groups[remaining][0]["state"] != "active" or groups[remaining][0].get("paused_by"):
                return None
            reduction = _clear_change(sources[undo]["body"].strip())
            limit = reduction and _REMAINDER.fullmatch(reduction.tail)
            if not limit or not _mentions(kept.casefold(), limit[1] or limit[2]):
                return None
            if _competing_request(rivals, limit[1] or limit[2], seq, [remaining, undo]):
                return None
        old = sources[earlier[0]]["body"].strip()
        if change and (len(earlier) != 1 or not _matches_change(change, ordered, old, controls[0], value)):
            return None
        if any(not _titles(sources[n]["body"].strip()) and risky(sources[n]["body"]) for n in earlier):
            return None
        # An adjacent bare undo can carry forward an already proven title.
        # It cannot select an earlier named link across intervening turns.
        title = name or (titles[0] if len(titles) == 1 else "")
        obj = _described_object(title, old) if len(earlier) == 1 else None
        # A shorter clarification may veto a link. It can never win one.
        if reference and reference not in (name, obj):
            return None
        names = titles
        if obj and obj != title:
            if self.titles.get(obj) or _competing_request(rivals, obj, seq, earlier):
                return None
            names = (*titles, obj)
        # A bare undo is adjacent only. A named clarification can cross
        # chatter, but must not contradict a more recent control.
        for n in range(seq - 1, undo, -1):
            for r in groups.get(n, ()):
                if bare and (n in self.links or r["category"] == "change"):
                    return None
                if (r["state"] == "active" and not r["turn_only"]
                        and (r["category"] in ("change", "rule") or _CUE.search(r["body"]))
                        and any(_mentions(title, r["body"].casefold()) for title in names)):
                    return None
        del self.links[undo]
        for key in titles:
            self.titles[key].remove(undo)
        return undo, earlier, controls, (title, obj) if obj else None


def _retry_target(row):
    """Release a first-pass claim for a replay that must reproduce it."""
    _reactivate(row)
    row.pop("paused_by", None)
    row.pop("closed_by_user", None)


def redirects(rows, sources, counts=None, controls=None):
    """Link a high-confidence change or undo without editing source text."""
    if not any(_CUE.search(s["body"]) for s in sources.values() if len(s["body"]) <= 360):
        return
    if counts is None:
        counts = Counter(row["seq"] for row in rows)
    controls = controls or {}
    # A short edit can claim a goal before a preceding compound change
    # and its undo are replayed. Preserve that exact first-pass claim
    # unless replay on copies confirms the same transition on the same goal.
    pending = {}
    next_undo = None
    for i in range(len(rows) - 1, -1, -1):
        row = rows[i]
        n = row["seq"]
        edits = controls.get(n, ())
        end = row.get("cancelled_by") or row.get("closed_by_user")
        if not end and edits:
            end = row.get("replaced_by") or edits[-1]
        # The first edit must be local to its goal. Once linked, its undo
        # can arrive much later, including after arbitrarily many continuations.
        if (end and next_undo and next_undo < end
                and end - n >= 3 and _standalone([{**row, "state": "active", "paused_by": None}], row["body"])):
            # Pausing twice replaces one marker with another. Releasing
            # just the final claim would leave the earlier pause hidden.
            later = {turn for turn in edits if turn > next_undo}
            pending[i] = later, {(n, turn) for turn in later | {end}}
        if len(row["body"]) <= 360 and _RESTORE.search(row["body"]):
            next_undo = n
    if pending:
        positions = {r["seq"]: i for i, r in enumerate(rows) if counts[r["seq"]] == 1}

        def release(items, index, markers):
            _retry_target(items[index])
            for turn in markers:
                _reactivate(items[positions[turn]])

        trial = [r.copy() for r in rows]
        for i, (markers, _) in pending.items():
            release(trial, i, markers)
        confirmed = _replay(trial, sources, counts.copy())
        for i, (markers, claims) in pending.items():
            if claims <= confirmed:
                release(rows, i, markers)
    _replay(rows, sources, counts)


class _Reopened(HoldState):
    """Carry a verified withdrawal title through subsequent exact controls."""
    def __init__(self):
        super().__init__()
        self.descriptions = {}

    def update(self, row, sources, counts, description=None):
        super().update(row, sources, counts)
        n = row["seq"]
        if description:
            self.descriptions[n] = description
            self.targets.setdefault(description[0], {})[id(row)] = row
        elif row["state"] != "active" and (prior := self.descriptions.pop(n, None)):
            bucket = self.targets[prior[0]]
            del bucket[id(row)]
            if not bucket:
                del self.targets[prior[0]]

    def competing(self, rivals, name, seq, n):
        return any(_competing_request(rivals, title, seq, [n])
                   for title in self.descriptions.get(n, (name,)))

    def reported(self, text, seq, rivals):
        """Only verb-neutral completion reports can use a descriptive title."""
        from .completions import _ACTIONS, _report

        if report := _report(text):
            name, verb, _ = report
            if (verb if verb.isascii() else verb[0]) in _ACTIONS:
                return None
        elif (subject := completion_subject(text)) and not subject[1]:
            name = subject[0]
        else:
            return None
        target = self.target(name, "complete", text)
        if (target and not target.get("paused_by") and target["seq"] in self.descriptions
                and not self.competing(rivals, name, seq, target["seq"])):
            return target
        return None

    def repeated_drop(self, text, intent):
        if listed := _DELIST.fullmatch(text.casefold()):
            name = listed[1]
        elif intent and intent[0] == "drop" and _CN_DROP.fullmatch(text.rstrip("。！!")):
            name = _REQUEST_SUFFIX.sub("", intent[1])
        else:
            return None
        target = self.target(name, "cancel", text)
        if target and target["seq"] in self.descriptions:
            return name, text
        return None


def _reopened_status(text, group, restored, rivals, rows, sources, counts):
    """Apply the same control grammar to a goal hidden during the exact pass."""
    from .completions import _intact, completed_after_restore

    row = group[0]
    seq = row["seq"]
    if len(group) > 2 or not _intact(group, sources[seq]):
        return None
    raw = text.casefold().rstrip("。.!！")
    command = _command(raw) if len(group) == 1 and len(raw) <= 160 else None
    if command:
        kind, name = command
        if kind not in ("pause", "resume") or not isinstance(name, str):
            return None
        target = restored.target(name, kind, raw)
        if (not target or (kind == "resume" and not target.get("paused_by"))
                or restored.competing(rivals, name, seq, target["seq"])):
            return None
        replaced = hold_transition((), row, sources, counts, restored)
        if replaced is None:
            return None
        for prior in replaced:
            prior.update(state="retired", replaced_by=seq, repeated=False)
        return target

    def previous():
        markers = {id(marker) for marker in restored.markers.values()}
        for old in rows:
            if old["seq"] >= seq:
                break
            if (old["state"] == "active" and not old.get("restores")
                    and id(old) not in markers):
                yield old

    target = completed_after_restore(text, previous(), restored)
    if not target and restored.descriptions and len(group) == 1:
        target = restored.reported(text, seq, rivals)
    if not target:
        return None
    n = target["seq"]
    if (counts[n] != 1 or sources[n]["body"].strip() != target["body"]
            or any(_competing_request(rivals, name, seq, [n]) for name in _titles(target["body"]))):
        return None
    _retire([target], seq, "closed_by_user")
    row["reported_done"] = n
    for part in group:
        part["category"] = "change"
    return target


def _replay(rows, sources, counts):
    groups = defaultdict(list)
    for r in rows:
        groups[r["seq"]].append(r)
    # An exact matcher has first claim on an edit. Applying a second,
    # approximate match to what remains could retire an unrelated sibling.
    resolved = {r["replaced_by"] for r in rows if r.get("replaced_by")}
    history = deque(maxlen=_WINDOW)
    links = _Cancellations()
    rivals = _competitors(rows)
    affected = set()
    cancelled = defaultdict(list)
    restored = _Reopened()
    confirmed = set()

    def supersede(target, seq):
        """Close just the control, preserving any independent instruction."""
        undo = target.get("restored_by")
        if not undo:
            return
        n = target["seq"]
        confirmed.add((n, seq))
        affected.add(undo)
        _retire_undo(groups[undo], seq, groups)
        if target["state"] != "active":
            if marker := restored.markers.pop(n, None):
                marker.update(state="retired", replaced_by=seq, repeated=False)
            target.pop("paused_by", None)
            restored.update(target, sources, counts)

    for r in rows:
        if r.get("cancelled_by"):
            cancelled[r["cancelled_by"]].append(r)
    for seq, group in groups.items():
        text = sources[seq]["body"].strip()
        if len(text) > 360 or not all(
            r["state"] == "active" and not r["turn_only"] and not r["slot"]
            and not r.get("paused_by") and not r.get("review_turns") for r in group
        ):
            continue
        cue = _CUE.search(text)
        intent, command = _controls(text, group) if cue else (None, None)
        if cue and restored.descriptions and len(group) == 1:
            command = restored.repeated_drop(text, intent) or command
        repeat = restored.target(command[0], "cancel", command[1]) if command else None
        if seq in resolved:
            if len(cancelled[seq]) == 1:
                old = cancelled[seq][0]
                if repeat or (command and _competing_request(rivals, command[0], seq, [old["seq"]])):
                    # The first pass saw only the newer namesake. With both
                    # requests live, neither is safe to cancel.
                    _reactivate(old)
                    if _standalone(groups[old["seq"]], old["body"]):
                        history.append((old["seq"], old["body"]))
                    continue
                if _standalone([{**old, "state": "active"}], old["body"]):
                    links.add(seq, old["body"], [old["seq"]], groups)
            continue
        if restored.targets and not repeat:
            changed = _reopened_status(text, group, restored, rivals, rows, sources, counts)
            if changed:
                supersede(changed, seq)
                continue
        clear = direct = remaining = None
        if repeat:
            if restored.competing(rivals, command[0], seq, repeat["seq"]):
                continue
            # Keep the exact title for a future named undo. With short
            # Chinese titles the request verb is not part of the name.
            intent = ("drop", command[0].split(":")[-1], False)
        elif cue:
            selection = _selection_request(text)
            if selection:
                old = _selection_target(selection, seq, groups, sources)
                if old:
                    _retire(groups[old], seq, "cancelled_by")
                    # A bare undo cannot erase the replacement and its siblings.
                    group[0]["category"] = "change"
                continue
            clear = _clear_change(text)
            if clear:
                if intent and intent[0] == "drop":
                    direct = intent[1]
                    remaining = _remaining_goal(clear, seq, groups, sources)
                intent = ("drop", clear.name, False)
        if not intent:
            if _standalone(group, text) and (not re.search(r"\d+\D+\d+", text) or _ACTION.match(text)):
                history.append((seq, text))
            continue
        kind, target, together = intent
        if kind == "restore":
            request = _restoration(group)
            if not request or any(_PROTECT.search(r["body"]) for r, _ in request.controls):
                continue
            link = links.take(request, seq, groups, sources, rivals)
            if not link:
                continue
            undo, earlier, controls, description = link
            _reverse(controls, seq)
            affected.add(undo)
            marker = request.controls[0][0]
            for n in earlier:
                for old in groups[n]:
                    _reactivate(old)
                    old.update(restored_by=seq, prior_cancellation=undo)
                    restored.update(old, sources, counts, description)
                marker.setdefault("restores", []).append(n)
                if not any(i == n for i, _ in history):
                    history.append((n, sources[n]["body"]))
        else:
            if repeat:
                earlier = [repeat["seq"]]
            elif clear:
                earlier = _clear_match(clear, direct, remaining, seq, groups, sources)
            else:
                # Do not let an ambiguous tail rejected by the exact parser
                # fall through to loose overlap with an older goal.
                if kind == "drop" and not command:
                    head, tail = _parts(group[0]["body"])
                    if (tail or len(group) > 1) and _repeat_command(head, None):
                        continue
                options = ((n, body) for n, body in history if groups[n][0]["state"] == "active")
                if command and kind == "drop":
                    title = _name(command[0].split(":")[-1])
                    exact = [n for n, body in options if title in _titles(body)]
                    if len(exact) != 1 or _competing_request(rivals, title, seq, exact):
                        continue
                    earlier = exact
                else:
                    earlier = _match(target, options, together)
                # A loose overlap is insufficient to override a valid undo.
                if kind == "drop" and any(groups[n][0].get("restored_by") for n in earlier):
                    continue
            if not earlier:
                continue
            if kind == "done":
                if len(earlier) != 1 or _PROTECT.search(text):
                    continue
                _retire(groups[earlier[0]], seq, "closed_by_user")
                group[0]["reported_done"] = earlier[0]
                supersede(groups[earlier[0]][0], seq)
            else:
                for n in earlier:
                    _retire(groups[n], seq, "cancelled_by")
                    supersede(groups[n][0], seq)
                # Reversing a scope reduction requires naming the excluded
                # deliverable. An independent follow-up never becomes an undo link.
                if (not clear or remaining or
                        (not clear.tail and all(r["category"] in ("goal", "change") for r in group))):
                    links.add(seq, target, earlier, groups, whole=bool(clear), remaining=remaining)
                # A later cancellation can name the new task in an explicit
                # replacement. Match only that task, never the old subject.
                rest = re.split(r"[。.!！] *|[，,] *(?=改做|改为|换个)", text, maxsplit=1)
                if not clear and len(rest) == 2 and rest[1] and not _PROTECT.search(text) and re.match(
                        r"(?:compare|switch to|instead |new task|now |现在|换个|改做|改为)", rest[1], re.I):
                    history.append((seq, rest[1]))
        for r in group:
            if r["category"] == "goal":
                r["category"] = "change"
    if affected:
        _keep_followups(rows, groups, affected, counts)
    return confirmed
