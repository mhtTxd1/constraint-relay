"""Match user-reported completion of a single deliverable. No execution or verification."""
from __future__ import annotations

import re


# A 64-character subject plus any supported framing fits comfortably.
_MAX_PHRASE = 160
_ZH = r"[\u4e00-\u9fffA-Za-z0-9]{2,32}?"
_EN = r"[a-z][a-z0-9-]*(?: [a-z][a-z0-9-]*){0,8}?"
_ZH_RESULT = r"做完|写好|写完|完成|做好"
_ZH_DONE = re.compile(
    rf"(?:(?:我们的)?({_ZH})(?:我(?:们)?)?(?:已经|已)({_ZH_RESULT}|处理|结束)了?|"
    rf"我(?:们)?(?:已经|已)({_ZH_RESULT})了?(?:我们的)?({_ZH}))"
    r"(?:[，,]不用再做了?)?[。！!]?"
)
_EN_DONE = re.compile(
    rf"(?:(?:the|our) ({_EN}) (is (?:already )?(?:done|complete|finished|written)|"
    rf"has (?:already )?been (?:completed|finished|written))|"
    rf"((?:(?:i|we) )?(?:already )?(?:finished|completed|wrote)|"
    rf"(?:i|we)(?: have|['’]ve) (?:already )?(?:finished|completed|written)) "
    rf"(?:the|our) ({_EN}))(?:, (?:so )?no need to (?:redo it|do it again))?[.!]?"
)
# Parse the original request once per lookup, using the same titles for
# cancellation, deferral and completion. Never match an arbitrary substring.
_ZH_PREFIX = r"请?先?(?:帮我(?:们)?)?"
_ZH_ADD = re.compile(
    rf"{_ZH_PREFIX}再?(?:(?:给|为|在)({_ZH}))?(增加|添加|加上|加)(?:一个|一项|个)?({_ZH})"
)
_ZH_TASK = re.compile(
    rf"{_ZH_PREFIX}(?:(开发|实现|创建|制作|完成|编写|撰写|写好|写完|写|做好|做完|设计|构建|"
    rf"生成|整理|准备|分析|排查|优化|修复|修改|改|做|更新|重构|补充|暂时记录)"
    rf" *(?:我们的)?({_ZH})|把(?:我们的)?({_ZH})(写好|写完|做好|做完|完成))"
)
_EN_TASK = re.compile(
    rf"(?:first,? (?:please )?|please (?:first,? )?)?"
    rf"(write|draft|build|create|implement|develop|design|complete|finish|do|perform|run|"
    rf"prepare|generate|update|add|work on|fix|investigate|refactor|optimize)"
    rf" (?:the |a |an |our )?({_EN})(?: first)?"
)
_LOCATION = re.compile(r" (?:to|in|on|for) (?:the )?")
_OPTION = re.compile(r"([\w-]{3,32})的(?:选项|功能)")

# Reject coordination even when the entire compound phrase is repeated verbatim.
_UNSAFE = re.compile(
    r"和|与|跟|及|并|或|再|同时|然后|还要|外加|如果|假如|若|是否|不|没|未|除非|禁止|必须|获批|"
    r"取消|撤销|暂停|放弃|停止|规则|约束|权限|许可|授权|审批|批准|确认|同意|检查|验证|测试|审核|验收|"
    r"部署|发布|推送|提交|上传|所有|全部|这个|那个|这件|任务$|工作$|^它|"
    r"限制|要求|条件|安全|隐私|保留|保护|保持|避免|允许|强制|等|只|仅|之前|之后|前提|否则|"
    r"上限|下限|限流|防护|备份|脱敏|鉴权|锁定|严禁|禁用|务必|始终|保密|继续|恢复|"
    r"\b(?:and|or|plus|as well as|then|also|but|with|while|before|after|if|unless|when|once|until|without|"
    r"only|pending|provided|subject to|except|otherwise|requires?|requirements?|restrictions?|"
    r"safety|security|privacy|guards?|guardrails?|safeguards?|limits?|backups?|consent|read-only|"
    r"mandatory|required|protect|preserve|prevent|avoid|keep|leave|ensure|always|please|"
    r"forbid|prohibit|disallow|retain|pause|resume|"
    r"no|not|never|must|should|may|can|cancel\w*|abort\w*|stop\w*|skip\w*|"
    r"rules?|permissions?|approvals?|approved?|sign[ -]?off|confirmation|authorization|polic(?:y|ies)|constraints?|"
    r"checks?|tests?|testing|verification|validation|review|audit|deploy\w*|publish\w*|push\w*|commit\w*|upload\w*|"
    r"it|this|that|all|everything|both|tasks?|work|job|thing)\b"
)


def _title(name):
    """Only an addition can vary its preposition. Keep the item and location."""
    parts = _LOCATION.split(name)
    if len(parts) == 2 and all(parts):
        return " @ ".join(parts)
    return name


def _task(text):
    """Return a verb and exact titles for a short, case-folded imperative."""
    if text.isascii():
        en = _EN_TASK.fullmatch(text)
        if not en:
            return None
        verb, name = en.groups()
    elif add := _ZH_ADD.fullmatch(text):
        scope, verb, name = add.groups()
        if _UNSAFE.search(name) or (scope and _UNSAFE.search(scope)):
            return None
        if not scope:
            return verb, (name,)
        titles = (scope + name, scope + "的" + name)
        # A named option can stand alone, provided it is unique across scopes.
        if _OPTION.fullmatch(name):
            titles += (name,)
        return verb, titles
    elif zh := _ZH_TASK.fullmatch(text):
        verb, name = (zh[4], zh[3]) if zh[3] else (zh[1], zh[2])
    else:
        return None
    if len(name) <= 64 and not _UNSAFE.search(name):
        return verb, (_title(name) if verb == "add" else name,)
    return None


def completion_subject(text: str) -> tuple[str, bool] | None:
    """Read a full report before looking up any task by name."""
    text = text.strip()
    if len(text) > _MAX_PHRASE:
        return None
    text = text.casefold()
    zh = _ZH_DONE.fullmatch(text)
    if zh:
        subject = zh[1] or zh[4]
        written = (zh[2] or zh[3]).startswith("写")
    elif en := _EN_DONE.fullmatch(text):
        subject = en[1] or en[4]
        written = (en[2] or en[3]).endswith(("written", "wrote"))
    else:
        return None
    return subject, written


def completion_target(text: str, previous: list[dict]) -> dict | None:
    """Return the original active goal only for an unambiguous whole-task report."""
    if result := completion_subject(text):
        return match_completion(*result, previous)
    return None


def match_completion(subject, written, previous):
    """Resolve an already parsed completion against the live task names."""
    if len(subject) > 64 or _UNSAFE.search(subject):
        return None

    addition = _title(subject)
    # An exact title does not establish uniqueness. A second request might
    # use the same name with a location, condition or alternative spelling.
    # Non-exact mentions can only veto a match, never win one.
    key = " ".join(addition.replace("-", " ").split())
    token = re.compile(r"(?<![a-z0-9])" + re.escape(key) + r"(?![a-z0-9])") if key.isascii() else None
    target = None
    last_source = None
    for row in previous:
        # A standalone report cannot retire one clause of a compound request.
        source = row.get("source_id")
        if target and source is not None and source == target.get("source_id"):
            return None
        same_source = source is not None and last_source == source
        last_source = source
        if (row.get("slot") or row.get("turn_only") or row.get("reported_done")
                or row.get("state", "active") != "active"):
            continue
        body = row["body"].strip().casefold()
        task = (_task(body.rstrip("。.!！"))
                if row.get("category") == "goal" and len(body) <= _MAX_PHRASE else None)
        if not task or (addition if task[0] == "add" else subject) not in task[1]:
            normalized = " ".join(body.replace("-", " ").split())
            if addition != subject:
                normalized = _LOCATION.sub(" @ ", normalized)
            if (token.search(normalized) if token else key in normalized):
                return None
            continue
        if target is not None or row.get("paused_by") or same_source or row.get("start", 0):
            return None
        if written and task[0] not in ("写", "写好", "写完", "编写", "撰写", "完成", "write", "draft", "complete"):
            return None
        target = row
    return target
