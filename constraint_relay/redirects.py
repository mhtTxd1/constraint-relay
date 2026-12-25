"""Reconcile explicit course changes across a few related turns.

These are derived links. A match never updates the original ledger, and
undo can only follow a link to an ordinary, non-operational deliverable.
"""
from collections import defaultdict, deque
import re

# First isolate the withdrawn part of a request. Never match words in the
# *new* task against earlier instructions (e.g. "ditch A and put B there").
_CUE = re.compile(
    r"\b(?:cancel|cancellation|withdraw|ditch|drop|discard|forget|kill|scrap|remove|"
    r"abandon|undo|reinstate|restore|replace|reverse|cross|throw|take|bring)\b|"
    r"砍|取消|撤|划掉|删掉|作废|不用|不要了|放弃|恢复|收回", re.I)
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
    r"^(?:please )?(?:(?:i |let's )?(?:take back|reverse|undo|revert) (?:the |that |my )?(?:cancellation|[\w -]{2,48} change)|"
    r"(?:reinstate|restore|bring back) (?:the |that |my )?(?:original|previous|exact|cancelled|canceled)\b)|"
    r"^(?:我(?:们)?(?:之前)?(?:收回|撤回)|撤回).{1,38}(?:改动|那句话|取消|撤销)|"
    r"(?:按|还是|依照).{0,24}(?:原样|最开始|第一版|原来|之前).{0,16}恢复|恢复(?:最初|原来|第一版|原先)", re.I)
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
_ALL = re.compile(r"\band (?:its|all|the associated)\b|including|altogether|连同|一并|一起|和.+?都|以及", re.I)
_CUT = re.compile(r"[。！？!；;，,]|\.(?: |$)|\s+and\s+(?:add|create|make|do|put|use|switch|start|replace|work|leave|build|fix|show|keep|write)\b", re.I)
_PARTIAL = re.compile(r"\b(?:only|except|but|part of|just|one of|rather than)\b|局部|部分|只有|只(?:把|改|删|撤|取消)|其余|以外|除外|别的|仅|暂不", re.I)
_NEGATED = re.compile(r"不(?:要|用|必|再)?(?:把|去|继续)?(?:删|砍|取消|撤|放弃|恢复)|没(?:有)?(?:把|去)?(?:删|砍|取消|撤|放弃|恢复)|不用取消")
_WINDOW = 128


def _intent(text):
    """Require either a direct control or an explicit correction plus new scope."""
    if len(text) > 360 or not _CUE.search(text):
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
    if m := re.fullmatch(r"(.{2,18}?)(?:时|的时候|下)[那这][套个种].{0,12}(?:方法|方案|做法|流程|设置|逻辑)", target):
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


def _match(target, options, together, undo=False):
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
    if not undo and not _covers(target, " ".join(m[1] for m in matches), together):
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
            or (re.search(r"\band\b", source, re.I)
                and not re.search(r"\b(?:that|which) [^.]+\band [a-z]+s\b", source, re.I))
            or re.search(r"^[^，,。]*[与和、]", source)
            or _SECOND_GOAL.search(source) or re.search(r"[?？\x60<>]", source)):
        return False
    return all(r["state"] == "active" and r["category"] == "goal"
               and not any(r.get(k) for k in ("slot", "turn_only", "paused_by", "review_turns",
                                               "subject", "conflict_with_turn")) for r in group)


def _retire(group, turn, key):
    for row in group:
        row.update(state="retired", replaced_by=turn, repeated=False)
        row[key] = turn



_UNDO_NAME = re.compile(
    r"(?:cancellation of |(?:bring back|restore|reinstate) (?:my |the |that )?"
    r"(?:original |previous |exact |canceled |cancelled )?)"
    r"([a-z0-9-]+(?: [a-z0-9-]+){0,8}?)(?= (?:exactly|as |with |in |alongside)|[,.!]|$)|"
    r"(?:恢复(?:最初|原来|第一版|原先)的?)([\w-]{2,36})(?:[。！!，,]|$)", re.I)


def _undo_target(text, links, groups, sources, seq):
    # A bare undo is intentionally limited to the immediately preceding edit.
    if re.fullmatch(r"(?:undo (?:the|that) cancellation|撤回刚才的取消)[.!。！]?", text):
        return seq - 1 if seq - 1 in links else None
    changes = ((n, body) for n, (body, _) in links.items()
               if all(r["state"] == "active" for r in groups[n]))
    found = _match(text, changes, False, undo=True)
    if len(found) != 1:
        return None
    undo = found[0]
    name = _UNDO_NAME.search(text)
    if name:
        named = name[1] or name[2]
        earlier = " ".join(sources[n]["body"] for n in links[undo][1])
        if not _covers(named, earlier, False):
            # A two-part undo can identify both ends explicitly: undo B,
            # restore A. Require separate, literal anchors in the update and
            # the old source. This never applies to stopped operations.
            change = re.match(
                r"^(?:undo (?:the |that )?([a-z0-9-]{4,40}) change\.|"
                r"(?:我)?(?:撤回|收回)([\w-]{3,24}?)的(?:更改|改动|修改)[，,。])", text)
            if not change:
                return None
            value = change[1] or change[2]
            subject = links[undo][0]
            if not (value in sources[undo]["body"].casefold()
                    and value not in earlier.casefold()
                    and subject in text and _covers(subject, earlier, False)):
                return None
    return undo


def redirects(rows, sources):
    """Link a high-confidence change or undo without editing source text."""
    if not any(_CUE.search(s["body"]) for s in sources.values() if len(s["body"]) <= 360):
        return
    groups = defaultdict(list)
    for r in rows:
        groups[r["seq"]].append(r)
    # An exact matcher has first claim on an edit. Applying a second,
    # approximate match to what remains could retire an unrelated sibling.
    resolved = {r["replaced_by"] for r in rows if r.get("replaced_by")}
    history = deque(maxlen=_WINDOW)
    links = {}
    cancelled = defaultdict(list)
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
        if seq in resolved:
            if len(cancelled[seq]) == 1:
                old = cancelled[seq][0]
                if _standalone([{**old, "state": "active"}], old["body"]):
                    links[seq] = (old["body"], [old["seq"]])
            continue
        intent = _intent(text)
        if not intent:
            if _standalone(group, text) and (not re.search(r"\d+\D+\d+", text) or _ACTION.match(text)):
                history.append((seq, text))
            continue
        kind, target, together = intent
        if kind == "restore":
            undo = _undo_target(target, links, groups, sources, seq)
            if undo is None or _PROTECT.search(text):
                continue
            name, earlier = links[undo]
            if any(n > undo and (_terms(name) & _terms(body)) for n, body in history):
                continue
            if _PROTECT.search(sources[undo]["body"].replace("不要了", "")):
                continue
            if any(any(r.get("cancelled_by") != undo for r in groups[n]) for n in earlier):
                continue
            del links[undo]
            _retire(groups[undo], seq, "reversed_by")
            for n in earlier:
                for old in groups[n]:
                    for field in ("cancelled_by", "replaced_by", "repeated"):
                        old.pop(field, None)
                    old.update(state="active", restored_by=seq, prior_cancellation=undo)
                group[0].setdefault("restores", []).append(n)
                if not any(i == n for i, _ in history):
                    history.append((n, sources[n]["body"]))
        else:
            options = ((n, body) for n, body in history if groups[n][0]["state"] == "active")
            earlier = _match(target, options, together)
            if not earlier:
                continue
            if kind == "done":
                if len(earlier) != 1 or _PROTECT.search(text):
                    continue
                _retire(groups[earlier[0]], seq, "closed_by_user")
                group[0]["reported_done"] = earlier[0]
            else:
                for n in earlier:
                    _retire(groups[n], seq, "cancelled_by")
                links[seq] = (target, earlier)
                # A later cancellation can name the new task in an explicit
                # replacement. Match only that task, never the old subject.
                rest = re.split(r"[。.!！] *|[，,] *(?=改做|改为|换个)", text, maxsplit=1)
                if len(rest) == 2 and rest[1] and not _PROTECT.search(text) and re.match(
                        r"(?:compare|switch to|instead |new task|now |现在|换个|改做|改为)", rest[1], re.I):
                    history.append((seq, rest[1]))
        for r in group:
            if r["category"] == "goal":
                r["category"] = "change"
