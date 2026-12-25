"""Match user-reported completion of a single deliverable. No execution or verification."""
from __future__ import annotations

import re


_ZH = r"[\u4e00-\u9fffA-Za-z0-9]{2,32}?"
_EN = r"[a-z][a-z0-9-]*(?: [a-z][a-z0-9-]*){0,5}"
_ZH_DONE = re.compile(
    rf"({_ZH})(?:已经|已)(做完|写好|写完|完成|做好)了?(?:[，,]不用再做了?)?[。！!]?"
)
_EN_DONE = re.compile(
    rf"(?:the ({_EN}) (?:is done|is complete|has been completed)|"
    rf"(?:i (?:have )?)?(?:finished|completed) the ({_EN}))[.!]?"
)
_ZH_TASK = re.compile(rf"(?:请)?(开发|实现|创建|制作|完成|编写|撰写|写|设计|构建)({_ZH})[。！!]?")
_EN_TASK = re.compile(
    rf"(?:please )?(?:write|draft|build|create|implement|develop|design|complete|finish|do|perform|run)"
    rf" (?:the |a |an )?({_EN})[.!]?"
)

# Reject coordination even when the entire compound phrase is repeated verbatim.
_UNSAFE = re.compile(
    r"和|与|及|并|或|再|同时|然后|还要|以及|如果|假如|若|是否|不|没|未|除非|禁止|必须|"
    r"取消|撤销|暂停|放弃|停止|规则|约束|权限|许可|授权|审批|批准|检查|验证|测试|审核|"
    r"部署|发布|推送|提交|所有|全部|这个|那个|这件|任务$|工作$|^它|"
    r"\b(?:and|or|then|also|but|with|while|before|after|if|unless|when|until|without|"
    r"no|not|never|must|should|may|can|cancel\w*|abort\w*|stop\w*|skip\w*|"
    r"rules?|permissions?|approvals?|authorization|polic(?:y|ies)|constraints?|"
    r"checks?|tests?|testing|verification|validation|review|audit|deploy\w*|push|commit|"
    r"it|this|that|all|everything|both|tasks?|work|job|thing)\b"
)


def completion_target(text: str, previous: list[dict]) -> dict | None:
    """Return the original active goal only for an unambiguous whole-task report."""
    text = text.strip().casefold()
    zh = _ZH_DONE.fullmatch(text)
    if zh:
        subject = zh[1]
    elif en := _EN_DONE.fullmatch(text):
        subject = en[1] or en[2]
    else:
        return None
    if len(subject) > 64 or _UNSAFE.search(subject):
        return None

    target = None
    for row in previous:
        if (row.get("category") != "goal" or row.get("slot") or row.get("paused_by")
                or row.get("turn_only") or row.get("state", "active") != "active"):
            continue
        body = row["body"].strip().casefold()
        task = (_ZH_TASK if zh else _EN_TASK).fullmatch(body)
        if not task or task[2 if zh else 1] != subject:
            continue
        if target is not None:
            return None
        if zh and zh[2].startswith("写") and task[1] not in ("写", "编写", "撰写", "完成"):
            return None
        target = row
    return target
