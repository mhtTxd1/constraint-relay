"""Match explicit user holds to whole, single goals. No permission inference."""
from __future__ import annotations

import re


_LIMIT = 160
_NAME = r"[\w-]+?(?: [\w-]+?){0,6}?"
_CUE = re.compile(
    r"暂停|暂缓|稍后再做|放一放|取消|撤销|停止|别|先不|不要|暂时?不|禁止|请勿|不得|不准|继续|恢复|回到|方案|"
    r"\b(?:pause|postpone|hold|cancel|stop|resume|continue|return|back|never|no|not|don['’]t)\b")
_CONTROL = re.compile(
    r"请?(?:先|暂时|现在|全程|整个项目|绝对)?(?:(?:暂停(?:一下)?|暂缓|pause |postpone |hold (?:off on )?)|"
    r"(?P<cancel>取消|撤销|停止|cancel |stop )|"
    r"(?P<stop>先?别|先不|不要再?|暂时?不|禁止|请勿|不得|不准|do not |don['’]t |never |no )|"
    r"(?P<resume>继续处理|继续做|继续|恢复|回到|resume |continue |return to |go back to ))"
    rf" *(?:work on |working on )?(?:the )?(?P<name>{_NAME})(?: for now| yet|吧|了)?")
_POST = re.compile(rf"(?:请?先?(?:把|将) *)?(?P<name>{_NAME}) *(?:先|暂时)?(?:暂停|暂缓|稍后再做|放一放)")
_PUT = re.compile(rf"put (?:the )?(?P<name>{_NAME}) on hold(?: for now)?")
_TASK = re.compile(
    r"(?:请?先?(?:帮我)?(?:完成|开发|实现|设计|构建|创建|编写|撰写|写|生成|整理|添加|制作|准备|"
    r"分析|排查|优化|修复|修改|改|做|更新|重构|补充|暂时记录) *|"
    r"(?:please )?(?:build|develop|design|create|implement|finish|complete|write|draft|prepare|"
    r"generate|update|add|work on|fix|investigate|refactor|optimize|do) (?:the |an? |our )?)"
    rf"({_NAME})")
# Never interpret a repeated qualifier or a coordination as a task name.
_UNSAFE = re.compile(
    r"和|与|及|并|或|再|同时|然后|还要|如果|假如|若|是否|不|没|未|除非|只|仅|等|之后|之前|后再|"
    r"必须|规则|约束|限制|权限|许可|授权|审批|批准|确认|同意|允许|要求|禁止|暂停|继续|恢复|取消|保留|"
    r"保持|保护|锁定|严禁|禁用|务必|始终|避免|保密|所有|全部|这个|那个|^(?:任务|工作|它)$|"
    r"\b(?:and|or|plus|then|also|but|with|while|before|after|if|unless|when|once|until|without|"
    r"only|pending|provided|subject to|except|no|not|never|must|should|may|can|please|keep|avoid|"
    r"protect|preserve|prevent|require|forbid|prohibit|disallow|retain|ensure|read-only|"
    r"rules?|requirements?|permissions?|approvals?|approved?|sign-off|confirmation|authorization|"
    r"policy|constraints?|restrictions?|pause|resume|cancel|it|this|that|all|everything|both)\b")
_VERBS = {"发布": "publish", "推送": "push", "部署": "deploy", "提交": "commit"}
_ACTION = re.compile(
    r"(?:请?(?:先|现在|马上|立即|直接|立刻)?就?(?:(?:把|将)(?P<object>[\w-]{1,24}))?"
    r"(?P<zh>发布|推送|部署|提交) *(?P<rest>[\w./-]+(?: [\w./-]+)?)?|"
    r"(?:please )?(?:now )?(?:git )?(?P<en>publish|push|deploy|commit)"
    r"(?: (?:the )?(?P<target>[\w./-]+(?: [\w./-]+){0,5}?))?(?: now| immediately)?)")
_NOUN = {"publishing": "publish", "publication": "publish", "pushing": "push",
         "deployment": "deploy", "deploying": "deploy", "committing": "commit"}
_GERUND = {"writing": "write", "drafting": "draft", "building": "build", "creating": "create",
           "implementing": "implement", "developing": "develop", "designing": "design"}
_MENTION = re.compile(r"发布|推送|部署|提交|\b(?:publish\w*|push\w*|deploy\w*|commit\w*)\b")
# A Chinese action verb is also a common noun modifier ("发布页面显示异常").
# Require a bounded object or destination, not an arbitrary trailing sentence.
_OBJECT = re.compile(
    r"(?:[\w-]{0,20}(?:页|网站|站点|应用|插件|项目|软件|程序|代码|包|版本|新版|改动|变更|更新|补丁|"
    r"内容|文件|文档|报告|服务|前端|后端|模块|分支|镜像|产品|公告|仓库)|[a-z0-9_./-]{1,40})?"
    r"(?: *(?:到|至) *[\w./-]{1,32})?")
_NON_ACTION = re.compile(
    r"说明|计划|方案|流程|清单|脚本|检查|按钮|通知|日志|命令|指南|策略|(?<!当)[前后](?!端)|时|"
    r"明天|今晚|下周|需|应该|记录|修复|优化|修改|改成|删除|通过|获批|再|请|别|"
    r"\b(?:notes?|plan|script|checklist|instructions?|guide|notifications?|messages?|button|"
    r"command|is|are|was|requires?|disabled|enabled|fails?|failed|today|later|tomorrow|tonight|"
    r"next|on|in|at|by|as|for|via|using|under|following|upon|except)\b")
# "Do not publish until I approve" stops the operation now. By contrast,
# "cancel publish if ..." makes the cancellation itself conditional.
_APPROVAL = re.compile(
    r" (?:until|unless|without) (?:i (?:explicitly )?(?:approve|confirm|say so|give approval)"
    r"|(?:my )?(?:explicit )?(?:approval|permission|confirmation)|(?:explicitly )?(?:approved|confirmed)"
    r"|(?:the |all )?(?:tests|checks|builds) (?:pass|succeed))$")
_QUALIFIER = re.compile(
    r"如果|若|假如|假设|要是|仅当|只有|[只仅](?:限|在|对|针对|当)|对于|针对|除了|除外|例外|但是|不过|"
    r"^(?:到|至|对|在|to |on |in )|\b(?:if|when|provided|except|for|but|as long as|only in|"
    r"only to|only on|unless required)\b|[?？]")
_PLAN = re.compile(
    r"如果[\w-]{1,48}[，,] *(?:再|先|也|只|仅|暂时|就){1,3}"
    r"(?:给我?|提供|输出|准备|生成|制定|写)(?:一份|一个|个)?(发布|推送|部署|提交)的?方案")
_NEXT = re.compile(
    r"(?:先|优先|只继续|仅|只|先只|改为|改成)(?:做|完成|整理|检查|写|修复|给我看?|提供|保留|输出|"
    r"准备|生成|讨论|跑|看|分析|验证|等)[\w-]+|"
    r"(?:(?:just|only|instead|first) )?(?:write|prepare|show|keep|review|check|run|draft) [\w -]+")


def _action(text):
    """Only an imperative can supply an old operation, never a mention."""
    match = _ACTION.fullmatch(text)
    if not match:
        return None
    verb = match["en"] or _VERBS[match["zh"]]
    target = (match["object"] or "") + (match["rest"] or match["target"] or "")
    if target in ("now", "immediately", "一下"):
        target = ""
    if match["zh"] and not _OBJECT.fullmatch(target):
        return None
    if (target != "it" and _UNSAFE.search(target)) or _MENTION.search(target) or _NON_ACTION.search(target):
        return None
    return verb, target


def _command(text):
    plan = _PLAN.fullmatch(text)
    if plan:
        return "stop", (_VERBS[plan[1]], "")
    text = re.sub(r"^(?:(?:更正|不对|改为)[，,:： ]*|(?:actually|correction)[,:]? |please )", "", text)
    direct = _APPROVAL.sub("", text)
    match = _CONTROL.fullmatch(direct) or _POST.fullmatch(direct) or _PUT.fullmatch(direct)
    if not match:
        return None
    kind = next((k for k in ("cancel", "stop", "resume") if match.groupdict().get(k)), "pause")
    if direct != text and kind != "stop":
        return None
    name = re.sub(r"^(发布|部署|推送|提交)(?:任务|操作|工作)$", r"\1", match["name"].strip())
    if len(name) > 64 or _UNSAFE.search(name):
        return None
    verb, space, rest = name.partition(" ")
    action = _action(_NOUN.get(verb, verb) + space + rest)
    if action:
        return kind, action
    if kind == "stop" or _MENTION.search(name):
        return None
    return kind, _GERUND.get(verb, verb) + space + rest


def _matches(text, kind, name):
    task = _TASK.fullmatch(text)
    if _MENTION.search(text) or _UNSAFE.search(task[1] if task else text):
        return False
    if text == name or (task and task[1] == name):
        return True
    if task and re.sub(r"^(?:please |请?先?(?:帮我)?)", "", text) == name:
        return True
    # Short, explicitly delimited focus names are for deferral only.
    if kind != "cancel" and task:
        return (task[1] in (name + "布局", name + "超时问题")
                or text == "分析" + name.removesuffix("分析")
                or name.endswith("分析") and text == "分析" + name[:-2] + "速度")
    return False


def _redirect(text):
    """Only a tightly framed change of focus can carry a hold across clauses."""
    parts = re.split(r" *(?:[，,。；;]|\.(?= )) *| and (?=pause |resume |continue )", text)
    if len(parts) < 2:
        return []
    first = _command(parts[0])
    # A complete prohibition can precede a reason, an approval gate or
    # separate follow-up work. Keep the entire turn and never strip a scope
    # or a condition on whether the withdrawal itself applies.
    withdrawal = first and isinstance(first[1], tuple) and first[0] in ("stop", "cancel")
    if withdrawal and any(not part or _QUALIFIER.search(part) for part in parts[1:]):
        return []
    if len(parts) != 2:
        return [first] if withdrawal else []
    second = _command(parts[1])
    if first and second:
        return [first, second] if first[1] != second[1] else []
    if first and _NEXT.fullmatch(parts[1]):
        return [first]
    if withdrawal or (first and isinstance(first[1], tuple) and first[0] == "pause"
                      and re.fullmatch(r"等我(?:明确)?(?:确认|同意|批准)", parts[1])):
        return [first]
    if second and re.fullmatch(r"先(?:做|完成|整理|检查|写|修复)[\w-]+", parts[0]):
        return [second]
    if second and second[0] == "resume" and re.fullmatch(r"[\w-]+(?:已经|已)(?:处理|完成|结束)", parts[0]):
        return [second]
    return []


def _eligible(row, sources, counts):
    seq = row["seq"]
    return (row["category"] == "goal" and not row["slot"] and not row["turn_only"]
            and counts[seq] == 1 and len(row["body"]) <= _LIMIT
            and sources[seq]["body"].strip() == row["body"])


class HoldState:
    """Local to one replay. Index whole operations by verb and exact scope."""
    def __init__(self):
        self.markers = {}
        self.operations = {}

    def update(self, row, sources, counts):
        # Every retirement path must invalidate this index, including an
        # unrelated edit or task closure. No routing hints enter the ledger.
        if not _eligible(row, sources, counts):
            return
        action = _action(row["body"].casefold().rstrip("。.!！"))
        if not action:
            return
        verb, scope = action
        for key in ((verb, ""), action) if scope else (action,):
            if row["state"] == "active":
                self.operations.setdefault(key, {})[row["seq"]] = row
            else:
                bucket = self.operations[key]
                del bucket[row["seq"]]
                if not bucket:
                    del self.operations[key]

    def operation(self, name):
        bucket = self.operations.get(name)
        return next(iter(bucket.values())) if bucket and len(bucket) == 1 else None


def _target(active, sources, counts, kind, name, holds):
    """A duplicate goal is ambiguous even if only one copy is paused."""
    if isinstance(name, tuple):
        return holds.operation(name)
    found = None
    for r in active:
        if not _eligible(r, sources, counts):
            continue
        if _matches(r["body"].casefold().rstrip("。.!！"), kind, name):
            if found is not None:
                return None
            found = r
    return found


def _end_detour(active, held, text):
    # A paired detour can end only when the user also explicitly closes its
    # other task. Keep all other mixed turns intact.
    done = re.fullmatch(r"([\w-]{2,24})问题已处理[，,]回到[\w-]+", text)
    if not done or _UNSAFE.search(done[1]):
        return []
    return [r for r in active if r["seq"] == held and r["category"] == "change"
            and re.fullmatch(r"[\w-]+先暂停[，,]优先检查" + re.escape(done[1]) + r"失败[。！]?", r["body"])]


def hold_transition(active, row, sources, counts, holds):
    """Return superseded rows, or None for a different kind of edit."""
    seq = row["seq"]
    source = sources[seq]["body"]
    if len(source) > _LIMIT or row["category"] == "note" or row["turn_only"] or counts[seq] > 2:
        return None
    text = source.strip().casefold().rstrip("。.!！")
    if source[:row["start"]].strip() or not _CUE.search(text):
        return None
    command = _command(text) if counts[seq] == 1 and source.strip() == row["body"] else None
    commands = [command] if command else _redirect(text)
    if not commands:
        return None
    if command and command[0] == "resume" and isinstance(command[1], tuple):
        # Do not let a bare restart outrank the withdrawal at a tight budget.
        if row["category"] != "rule":
            row["category"] = "note"
        return []
    if row["category"] == "goal":
        row["category"] = "change"
    resolved = [(_target(active, sources, counts, kind, name, holds), kind, name)
                for kind, name in commands if kind != "resume" or not isinstance(name, tuple)]
    if len(resolved) == 2 and resolved[0][0] is resolved[1][0]:
        return []  # Two different phrasings point at the same task.
    old = []
    for target, kind, name in resolved:
        if target is None or (kind == "resume" and not target.get("paused_by")):
            continue
        prior = holds.markers.pop(target["seq"], None)
        if prior and prior["state"] == "active":
            old.append(prior)
        if kind in ("cancel", "stop") or isinstance(name, tuple):
            # A stopped operation stays in recall, never in a resumable goal.
            old.append(target)
        elif kind == "pause":
            target["paused_by"] = seq
        else:
            old.extend(_end_detour(active, target.pop("paused_by"), text))
        if command and row["category"] == "change" and target not in old:
            holds.markers[target["seq"]] = row
    return old
