"""Match explicit user holds to whole, single goals. No permission inference."""
from __future__ import annotations

import re

from .progress import _OPTION, _task, _title


_LIMIT = 160
_NAME = r"[\w-]+?(?: [\w-]+?){0,9}?"
_CUE = re.compile(
    r"暂停|暂缓|稍后再做|放一放|取消|撤销|撤回|收回|停止|别|先不|不要|暂时?不|禁止|请勿|不得|不准|继续|恢复|回到|方案|"
    r"\b(?:pause|postpone|hold|cancel|stop|resume|continue|return|back|never|no|not|don['’]t|"
    r"drop|withdraw|revoke|rescind|retract|withdrawing|revoking)\b")
_CONTROL = re.compile(
    r"请?(?:先|暂时|现在|全程|整个项目|绝对)?(?:(?:暂停(?:一下)?|暂缓|pause |postpone |hold (?:off on )?)|"
    r"(?P<cancel>(?:我(?:们)?)?(?:取消|撤销|撤回)(?:刚才|之前)?|停止|"
    r"(?:i )?(?:cancel|drop|withdraw|retract) (?:the |my |our )?request (?:for|to) |(?:i )?cancel |stop )|"
    r"(?P<stop>先?别|先不|不要再?|暂时?不|禁止|请勿|不得|不准|do not |don['’]t |never |no )|"
    r"(?P<resume>继续处理|继续做|继续|恢复|回到|resume |continue |return to |go back to ))"
    rf" *(?:work on |working on )?(?P<article>the |an? |our )?(?P<name>{_NAME})(?: for now| yet|吧|了)?")
_POST = re.compile(rf"(?:请?先?(?:把|将) *)?(?P<name>{_NAME}) *(?:先|暂时)?(?:暂停|暂缓|稍后再做|放一放)")
_PUT = re.compile(rf"put (?:the )?(?P<name>{_NAME}) on hold(?: for now)?")
_WITHDRAW = re.compile(
    r"(?:(?:(?:(?:i|we) )?(?:withdraw|revoke|rescind) |i(?: am|['’]m) (?:withdrawing|revoking) )"
    r"(?:my |our |your |the )?(?:prior |previous )?|you no longer have )"
    r"(?:permission|approval|authorization|consent) (?:for you )?to (.+)|"
    r"(?:我(?:们)?|请)?(?:撤回|收回|撤销)(?:刚才|之前|先前)?(?:对)?(.+?)的(?:授权|许可|权限)", re.I)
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
_VERBS = {"发布": "publish", "推送": "push", "部署": "deploy", "提交": "commit", "上传": "upload"}
_ACTION = re.compile(
    r"(?:请?(?:先|现在|马上|立即|直接|立刻)?就?(?:(?:把|将)(?P<object>[\w-]{1,24}))?"
    r"(?P<zh>发布|推送|部署|提交|上传) *(?P<rest>[\w./-]+(?: [\w./-]+)?)?|"
    r"(?:please )?(?:now )?(?:git )?(?P<en>publish|push|deploy|commit|upload)"
    r"(?: (?P<article>the )?(?P<target>[\w./-]+(?: [\w./-]+){0,5}?))?(?: now| immediately)?)", re.I)
_NOUN = {"publishing": "publish", "publication": "publish", "pushing": "push",
         "deployment": "deploy", "deploying": "deploy", "committing": "commit", "uploading": "upload"}
_GERUND = {"writing": "write", "drafting": "draft", "building": "build", "creating": "create",
           "implementing": "implement", "developing": "develop", "designing": "design", "adding": "add"}
_MENTION = re.compile(r"发布|推送|部署|提交|上传|\b(?:publish\w*|push\w*|deploy\w*|commit\w*|upload\w*)\b")
# A Chinese action verb is also a common noun modifier ("发布页面显示异常").
# Require a bounded object or destination, not an arbitrary trailing sentence.
_OBJECT = re.compile(
    r"(?:[\w-]{0,20}(?:页|网站|站点|应用|插件|项目|软件|程序|代码|包|版本|新版|改动|变更|更新|补丁|"
    r"内容|文件|文档|报告|服务|前端|后端|模块|分支|镜像|产品|公告|仓库)|[a-z0-9_./-]{1,40})?"
    r"(?: *(?:到|至) *[\w./-]{1,32})?")
_NON_ACTION = re.compile(
    r"说明|计划|方案|流程|清单|脚本|检查|按钮|通知|日志|命令|指南|策略|(?<!当)[前后](?!端)|时|"
    r"明天|今晚|下周|需|应该|记录|修复|优化|修改|改成|删除|通过|获批|再|请|别|安全|条件|进度|状态|已|失败|"
    r"\b(?:notes?|plan|script|checklist|instructions?|guide|notifications?|messages?|button|"
    r"command|is|are|was|requires?|disabled|enabled|fails?|failed|today|later|tomorrow|tonight|"
    r"next|on|in|at|by|as|for|via|using|under|following|upon|except|safety|security|controls?|limits?|"
    r"progress|status|stalled|errors?|speed|completed|succeeded)\b")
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
    verb = (match["en"] or _VERBS[match["zh"]]).casefold()
    scope = (match["object"] or "") + (match["rest"] or match["target"] or "")
    target = scope.casefold()
    if target in ("now", "immediately", "一下"):
        return verb, ""
    if match["zh"] and not _OBJECT.fullmatch(target):
        return None
    if (match["en"] and " " in target and not match["article"]
            and not target.startswith("to ") and " to " not in target):
        return None
    if _UNSAFE.search(target) or _MENTION.search(target) or _NON_ACTION.search(target):
        return None
    return verb, scope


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
    name = re.sub(r"^(发布|部署|推送|提交|上传)(?:任务|操作|工作)$", r"\1", match["name"].strip())
    if kind == "cancel":
        name = re.sub(r"(?:这个|这项|的)需求$", "", name)
    elif kind in ("pause", "resume"):
        name = name.removesuffix("的工作")
    if len(name) > 64 or _UNSAFE.search(name):
        return None
    verb, space, rest = name.partition(" ")
    action = _action(_NOUN.get(verb, verb) + space + rest)
    if action:
        return kind, action
    if kind == "stop" or _MENTION.search(name):
        return None
    name = _GERUND.get(verb, verb) + space + rest
    # "Cancel writing the guide" must not match "Design the guide".
    if match.re is _CONTROL and not match["article"] and (task := _task(name)):
        return kind, task[0] + ":" + task[1][0]
    return kind, name


def _keys(text):
    """Index exact names only. An omitted destination still needs a unique object."""
    action = _action(text)
    if action:
        verb, scope = action
        yield verb, ""
        if scope:
            yield verb, scope.casefold()
            # Preserve case in explicitly named permissions (branches, paths).
            yield "withdraw", verb, scope
            parts = re.split(r" to |到|至", scope, flags=re.I)
            if len(parts) == 2 and all(parts):
                yield "withdraw", verb, parts[0]
        return
    text = text.casefold()
    task = _task(text)
    if not task:
        # A literal format assignment may be put on hold, never cancelled.
        if (not text.isascii() and re.fullmatch(r"[\w-]+(?:导出|输出|格式)(?:为|使用|采用) *[a-z0-9]+", text)
                and not _MENTION.search(text) and not _UNSAFE.search(text)):
            yield "focus:" + text
        return
    verb, titles = task
    yield verb + ":" + titles[0]
    for name in titles:
        yield name
        if verb in ("加", "加上", "增加", "添加") and (option := _OPTION.fullmatch(name)):
            yield "request:" + option[1]
    # Existing short focus names are for deferral only.
    if len(titles) == 1:
        name = titles[0]
        for suffix in ("布局", "超时问题"):
            if name.endswith(suffix):
                yield "focus:" + name[:-len(suffix)]
        if verb == "分析":
            yield "focus:" + name + "分析"
            if name.endswith("速度"):
                yield "focus:" + name[:-2] + "分析"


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
    if first and _NEXT.fullmatch(parts[1]) and not _QUALIFIER.search(parts[1]):
        return [first]
    if withdrawal or (first and isinstance(first[1], tuple) and first[0] == "pause"
                      and re.fullmatch(r"等我(?:明确)?(?:确认|同意|批准)", parts[1])):
        return [first]
    if second and re.fullmatch(r"先(?:做|完成|整理|检查|写|修复)[\w-]+", parts[0]):
        return [second]
    if second and second[0] == "resume" and re.fullmatch(r"[\w-]+(?:已经|已)(?:处理|完成|结束)", parts[0]):
        return [second]
    return []


class HoldState:
    """Local to one replay. Paused duplicates still count toward ambiguity."""
    def __init__(self):
        self.markers = {}
        self.targets = {}
        self.controls = {}

    def update(self, row, sources, counts):
        # Every retirement path must invalidate this index, including an
        # unrelated edit or task closure. No routing hints enter the ledger.
        if (row["category"] != "goal" or row["slot"] or row["turn_only"]
                or len(row["body"]) > _LIMIT):
            return
        seq = row["seq"]
        # A matching clause in a larger turn competes for the name, but
        # cannot be withdrawn separately from its surrounding conditions.
        whole = counts[seq] == 1 and sources[seq]["body"].strip() == row["body"]
        for key in set(_keys(row["body"].rstrip("。.!！"))):
            if row["state"] == "active":
                self.targets.setdefault(key, {})[id(row)] = row if whole else None
            else:
                bucket = self.targets[key]
                del bucket[id(row)]
                if not bucket:
                    del self.targets[key]

    def target(self, name, kind, text):
        keys = [name]
        if kind == "withdraw" and name[1]:
            keys = [("withdraw", *name)]
        elif isinstance(name, str):
            located = _title(name)
            if located != name:
                keys.append(located)
            if kind in ("pause", "resume"):
                keys.append("focus:" + name)
            elif kind == "cancel" and text.endswith("需求"):
                keys.append("request:" + name)
        found = None
        for key in keys:
            bucket = self.targets.get(key)
            if not bucket:
                continue
            if len(bucket) != 1 or found is not None:
                return None
            found = next(iter(bucket.values()))
            if found is None:
                return None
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
    raw = source.strip().rstrip("。.!！")
    text = raw.casefold()
    if source[:row["start"]].strip() or not _CUE.search(text):
        return None
    whole = counts[seq] == 1 and source.strip() == row["body"]
    withdrawal = _WITHDRAW.fullmatch(raw) if whole else None
    if withdrawal:
        action = _action(withdrawal[1] or withdrawal[2])
        if not action:
            return []
        row["category"] = "rule"
        command = "withdraw", action
    else:
        command = _command(text) if whole else None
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
    resolved = [(holds.target(name, kind, text), kind, name)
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
            # Only a standalone cancellation of ordinary work can be undone.
            # Never create a path to restart a stopped operation or a grant.
            if kind == "cancel" and command and isinstance(name, str) and not target.get("paused_by"):
                target["cancelled_by"] = seq
            old.append(target)
        elif kind == "pause":
            target["paused_by"] = seq
        else:
            old.extend(_end_detour(active, target.pop("paused_by"), text))
        if command and row["category"] == "change" and target not in old:
            holds.markers[target["seq"]] = row
            # Keep provenance for the second pass, including a superseded
            # pause whose resume later turns out to follow a restoration.
            holds.controls.setdefault(target["seq"], []).append(seq)
    return old
