"""Match user-reported completion of a single deliverable. No execution or verification."""
from __future__ import annotations

import re


# A 64-character subject plus any supported framing fits comfortably.
_MAX_PHRASE = 160
_ZH = r"[\u4e00-\u9fffA-Za-z0-9]{2,32}?"
_EN = r"[a-z][a-z0-9-]*(?: [a-z][a-z0-9-]*){0,5}?"
_ZH_DONE = re.compile(
    rf"(?:我们的)?({_ZH})(?:已经|已)(做完|写好|写完|完成|做好)了?(?:[，,]不用再做了?)?[。！!]?"
)
_EN_DONE = re.compile(
    rf"(?:(?:the|our) ({_EN}) (is (?:already )?(?:done|complete|finished|written)|"
    rf"has (?:already )?been (?:completed|finished|written))|"
    rf"((?:(?:i|we) )?(?:already )?(?:finished|completed|wrote)|"
    rf"(?:i|we)(?: have|['’]ve) (?:already )?(?:finished|completed|written)) "
    rf"(?:the|our) ({_EN}))(?:, (?:so )?no need to (?:redo it|do it again))?[.!]?"
)
# Only discard fixed framing words. Keep the full deliverable in either word order.
_ZH_TASK = re.compile(
    rf"请?先?(?:帮我(?:们)?)?(?:(开发|实现|创建|制作|完成|编写|撰写|写好|写完|写|做好|做完|设计|构建)"
    rf"(?:我们的)?({_ZH})|把(?:我们的)?({_ZH})(写好|写完|做好|做完|完成))[。！!]?"
)
_EN_TASK = re.compile(
    rf"(?:first,? (?:please )?|please (?:first,? )?)?"
    rf"(write|draft|build|create|implement|develop|design|complete|finish|do|perform|run)"
    rf" (?:the |a |an |our )?({_EN})(?: first)?[.!]?"
)

# Reject coordination even when the entire compound phrase is repeated verbatim.
_UNSAFE = re.compile(
    r"和|与|跟|及|并|或|再|同时|然后|还要|外加|如果|假如|若|是否|不|没|未|除非|禁止|必须|获批|"
    r"取消|撤销|暂停|放弃|停止|规则|约束|权限|许可|授权|审批|批准|确认|同意|检查|验证|测试|审核|验收|"
    r"部署|发布|推送|提交|所有|全部|这个|那个|这件|任务$|工作$|^它|"
    r"\b(?:and|or|plus|as well as|then|also|but|with|while|before|after|if|unless|when|once|until|without|"
    r"only|pending|provided|subject to|"
    r"no|not|never|must|should|may|can|cancel\w*|abort\w*|stop\w*|skip\w*|"
    r"rules?|permissions?|approvals?|approved?|sign[ -]?off|confirmation|authorization|polic(?:y|ies)|constraints?|"
    r"checks?|tests?|testing|verification|validation|review|audit|deploy\w*|publish\w*|push|commit|"
    r"it|this|that|all|everything|both|tasks?|work|job|thing)\b"
)


def completion_target(text: str, previous: list[dict]) -> dict | None:
    """Return the original active goal only for an unambiguous whole-task report."""
    text = text.strip()
    if len(text) > _MAX_PHRASE:
        return None
    text = text.casefold()
    zh = _ZH_DONE.fullmatch(text)
    if zh:
        subject = zh[1]
        written = zh[2].startswith("写")
    elif en := _EN_DONE.fullmatch(text):
        subject = en[1] or en[4]
        written = (en[2] or en[3]).endswith(("written", "wrote"))
    else:
        return None
    if len(subject) > 64 or _UNSAFE.search(subject):
        return None

    target = None
    for row in previous:
        if (row.get("category") != "goal" or row.get("slot") or row.get("paused_by")
                or row.get("turn_only") or row.get("state", "active") != "active"):
            continue
        body = row["body"].strip()
        if len(body) > _MAX_PHRASE:
            continue
        task = (_ZH_TASK if zh else _EN_TASK).fullmatch(body.casefold())
        if not task:
            continue
        verb, name = (task[4], task[3]) if zh and task[3] else (task[1], task[2])
        if name != subject:
            continue
        if target is not None:
            return None
        if written and verb not in ("写", "写好", "写完", "编写", "撰写", "完成", "write", "draft", "complete"):
            return None
        target = row
    return target
