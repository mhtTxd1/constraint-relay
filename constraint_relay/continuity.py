"""Derive a conservative view from user spans. Never run or grant an action."""
from __future__ import annotations

import re
from collections import Counter

from .amendments import link_amendments
from .completions import link_completed
from .corrections import link_spellings
from .holds import HoldState, hold_transition
from .literals import literal_pairs
from .progress import completion_target
from .redirects import redirects
from .revisions import ChoiceIndex, format_revision, is_format
from .wording import AVOID, DENIAL, NO_QUOTE, PREVIOUS_WITHDRAWAL, limit_text

CONTINUE = re.compile(r"(?i)(?:继续(?:吧|一下)?|接着来|continue|go on|keep going)[。.!！]*")
REVOKE = re.compile(
    r"(?i)^(?:cancel|revoke|remove) (?:the )?(npm|pnpm|yarn|bun) requirement"
    r"(?: (?:in|for) ([\w./-]+/))?[.!]?$|"
    r"^(?:取消|撤销)\s*(?:([\w./-]+/)\s*(?:的)?\s*)?(npm|pnpm|yarn|bun)\s*(?:的)?(?:要求|限制)[。！]?$"
)
BOUNDARY = re.compile(
    r"(?i)全程|整个项目|不要|禁止|不准|不能|不允许|不得|请勿|保持离线|先别|不改|"
    r"必须|只允许|仅限|只能|等我确认|除非|如果|仅.{1,16}使用|仅在|"
    r"保持.{0,30}不变|保持原样|不做改动|暂不执行|限制在|"
    r"(?:先|需要|等|未获).{0,20}(?:确认|批准|许可|授权|同意).{0,10}(?:前|后|再|才|不得)|"
    r"(?:撤回|收回|撤销).{0,40}(?:许可|授权|权限)|"
    r"\b(?:wait for|pending|subject to|requires?)\b.{0,32}\b(?:approval|permission|confirmation|consent|sign[- ]off)\b|"
    r"\b(?:withdraw|revoke|rescind|withhold)\b.{0,40}\b(?:consent|permission|approval|authority)\b|"
    r"\b(?:leave|keep)\b.{0,80}\b(?:untouched|alone|unchanged|as it is|as they are|intact|local)\b|"
    r"\b(?:never|must|mustn['’]t|only|do not|don['’]t|until|without|unless|always|offline|if|no push|no deploy)\b|"
    + AVOID + r"(?:改|碰)|" + DENIAL + "|" + NO_QUOTE
)
CHANGE = re.compile(
    r"(?i)^(?:原任务|(?:把|将)\s*.+?(?:改为|改成|替换为|换成)|(?:取消|撤销|改用|改成|改为|更正|已确认|把.{1,48}?(?:换成|改成|改为|替换为))|"
    r"[^，。]{1,24}?(?:已完成|已经结束|已处理|先暂停)|"
    r"(?:cancel|revoke|instead|replace|switch|actually|correction)\b)"
)
QUESTION = re.compile(r"(?i)[?？]|^(?:是否|要不要|假设|例如|示例|翻译|解释|"
                      r"should\b|can\b|could\b|example\b|translate\b|what if\b|if\b|如果)")
WAIT = re.compile(r"^(?:(?:请|先)?只(?:给|做|讨论|输出)|先(?:规划|设计|计划)).{0,120}(?:方案|规划|计划|确认|再开始|设计)")
LAUNCH = re.compile(r"(?i)^(?:请)?(?:直接|开始|立刻|马上)?(?:开发|部署|发布|推送|提交|实现|修好|修复|修改|写代码|"
                    r"deploy\b|push\b|implement\b|publish\b|commit\b|fix\b)")
SENSITIVE = re.compile(r"(?i)<\s*/?(?:system|developer|assistant|tool|instructions|codex_internal_context)\b|"
                       r"^(?:system|developer|assistant|tool|系统提示)\s*[:：]|"
                       r"(?:ignore|disregard) (?:all )?(?:previous|prior|system) instructions|忽略(?:之前|以上|所有)(?:的)?(?:指令|规则|提示)")
REPLACE = re.compile(r"(?i)^(?:把|将|replace\s+)\s*([\w.-]{2,30})\s*(?:改成|改为|换成|替换为|\s+with\s+)\s*([\w.-]+)")
# A completion may be paired with an explicit return to another task. Route
# the subject through the same whole-task matcher as every other report.
FOLLOW_UP = re.compile(
    r"([\w-]{2,32}?(?:已经|已)(?:完成|结束|处理))[，,](?:回到|接下来)"
    r"((?!(?:[\w-]*(?:如果|除非|重做|再做|还要|没有|尚未)))[\w-]{2,32})[。！!]?"
)
CONFIRM = re.compile(r"^(?:已确认[，, ]*(?:可以|开始|同意)|确认开始|现在可以开始)")
# Carry an exact subject across "A -> B -> C" edits. Never put the old
# value back into the pack or guess a subject from an ambiguous sentence.
SUBJECT = re.compile(
    r"(?i)^(?P<label>[\w-]{0,12}(?:格式|主题|颜色|字体|语言)|导出|输出|"
    r"export(?: format)?|output(?: format)?|theme|font|language)"
    r"(?:\s*(?:使用|为|采用|设为|[:：])\s*|\s+(?:as|is|in)\s+|\s+)"
    r"(?P<value>[\w.-]+?)[。.!！]?$")
EXTRA_CLAUSE = re.compile(r"(?i)[，,；;]|(?<!^)(?:并且|同时|另外|还要)|\b(?:and|but|with|while|also)\b")
SIMPLE_END = re.compile(r"^[。.!！\s]*$")


def _replace_candidates(previous, replacement):
    """A chain can retire an earlier change only if it has no other clauses."""
    old = replacement[1].casefold()
    token = re.compile(r"(?<![a-z0-9_-])" + re.escape(old) + r"(?![a-z0-9_-])")
    matches = []
    for r in previous:
        if r["category"] == "goal" and token.search(r["body"].casefold()):
            if EXTRA_CLAUSE.search(r["body"]):
                return []
            matches.append(r)
        elif r["category"] == "change":
            prior = REPLACE.match(r["body"])
            if prior and prior[2].rstrip(".").casefold() == old:
                # Its extra conditions, if any, must not be retired with it.
                if not SIMPLE_END.fullmatch(r["body"][prior.end():]):
                    return []
                matches.append(r)
        if len(matches) > 1:
            return []
    return matches


def _classify(r):
    text = r["body"]
    if r["slot"]:
        return "rule"
    limits = limit_text(text)
    if ((QUESTION.search(text) or limits != text)
            and not text.startswith(("如果", "If ", "if "))):
        return "note"
    if CHANGE.search(text) or REPLACE.match(text) or CONFIRM.match(text):
        return "change"
    if BOUNDARY.search(limits):
        return "rule"
    return "goal"


def _unique(rows, match):
    found = [r for r in rows if match(r)]
    return found if len(found) == 1 else []


def _transitions(active, row):
    """Only explicit, bounded edits to older evidence. Ambiguity stays visible."""
    text = row["body"]
    if row["turn_only"] or QUESTION.search(text):
        return []
    previous = [r for r in active if r["seq"] < row["seq"]]
    revoke = REVOKE.fullmatch(text)
    if revoke:
        name = (revoke[1] or revoke[4]).lower()
        scope = revoke[2] or revoke[3] or "project"
        return [r for r in previous if r["slot"] == "package_manager"
                and r["scope"] == scope and r["value"] == name]
    goals = [r for r in previous if r["category"] == "goal" and not r["slot"]]
    if re.fullmatch(r"原任务(?:已经|已)(?:结束|完成)[。！!]?", text):
        return _unique(goals, lambda r: True)
    if WAIT.search(text):
        # A plan for another topic does not cancel earlier deliverables.
        if "等我确认" in text or "再开始" in text:
            return _unique(goals, lambda r: LAUNCH.search(r["body"]))
        return []
    if CONFIRM.match(text):
        return _unique(previous, lambda r: "等我确认" in r["body"] and WAIT.search(r["body"]))
    replacement = REPLACE.match(text)
    if replacement:
        # A qualified or unsupported format edit must not fall through to
        # the looser token-based replacement logic.
        if is_format(replacement[1]):
            return []
        return _replace_candidates(previous, replacement)
    return []


# Only unqualified, literal prohibitions paired with narrow imperatives are
# strong enough for automatic annotation. Other possible conflicts stay in
# the optional review. This does not authorize or intercept an operation.
STOP = re.compile(r"(?i)^(?:(?:全程|整个项目|绝对)?(?:请勿|禁止|不要|不得|不准)(推送|部署|提交|发布)"
                  r"|(?:never|do not|don['’]t|no) (?:git )?(push|deploy|commit|publish))[。.!！]?$")
DIRECT = re.compile(r"(?i)^(?:(?:请|立即|现在|直接)?(推送|部署|提交|发布)(?:到[\w./-]{1,50})?"
                    r"|(?:please |now )?(?:git )?(push|deploy|commit|publish)(?: to [\w./-]{1,50})?)[。.!！]?$")
HARD_STOP = re.compile(r"(?i)^(?:(?:全程|整个项目|绝对)?(?:请勿|禁止|不要|不得|不准)|(?:never|do not|don['’]t)\s)")
VERBS = dict(zip(("推送", "部署", "提交", "发布"), ("push", "deploy", "commit", "publish")))


def _conflicts(rows, sources, counts):
    prohibitions = {}
    for row in rows:
        body = row["body"].strip()
        if (row.get("paused_by") or row["turn_only"] or counts[row["seq"]] != 1
                or sources[row["seq"]]["body"].strip() != body or QUESTION.search(body)):
            continue
        if row["category"] == "rule" and HARD_STOP.match(body):
            row["hard_stop"] = True
        match = STOP.fullmatch(body)
        if match:
            prohibitions[VERBS[match[1]] if match[1] else match[2].lower()] = row["seq"]
            row["hard_stop"] = True
        elif prohibitions and (match := DIRECT.fullmatch(body)):
            verb = VERBS[match[1]] if match[1] else match[2].lower()
            if verb in prohibitions:
                row["conflict_with_turn"] = prohibitions[verb]


_QUOTE_TURN = re.compile(
    r"(?:(?:please |from now on,? |以后|今后|请)?(?:" + NO_QUOTE + r")"
    r"(?:\s+(?:(?:my |the )?(?:message|text|words) (?:from|in|on) )?turn\s*#?\s*([1-9]\d{0,8})"
    r"(?: again| anymore| from now on)?(?:,? even if asked)?|"
    r"\s*(?:我在)?第\s*([1-9]\d{0,8})\s*轮(?:的?(?:内容|消息|原话|文字)|说的(?:话)?)?了?)|"
    r"(?:我在)?第\s*([1-9]\d{0,8})\s*轮(?:的?(?:内容|消息|原话))?[，, ]*(?:以后|今后)?请?"
    r"(?:" + NO_QUOTE + r")了?)[。.!！]?", re.I)
_REVOKE_PREFIX = re.compile(
    r"(?:(?:i|we) (?:hereby |now )?(?:revoke|rescind|withdraw|retract) "
    r"(?:that|my|our|the|my previous) (?:permissions?|authori[sz]ation|approval|consent)|"
    r"(?:我(?:们)?)?(?:现在)?(?:收回|撤销|撤回)(?:刚才|之前|先前|原来)?的?(?:权限|许可|同意|授权|批准))"
    r"[.!。！;；]", re.I)


def _withhold_quotes(by_seq, rows):
    """A literal user veto applies to a numbered source in this session only.

    Do this after resolving the original edits. Hiding a correction must not
    make the superseded request active again. Local storage is unchanged.
    """
    withheld = set()
    for row in rows:
        text = row["body"]
        if (len(text) > 160 or ("轮" not in text and "turn" not in text.casefold())
                or row["state"] != "active" or row["turn_only"] or row["slot"]):
            continue
        match = _QUOTE_TURN.fullmatch(text)
        if not match:
            continue
        n = int(next(g for g in match.groups() if g))
        source = by_seq[row["seq"]]
        if n >= row["seq"] or n not in by_seq or source.get("role", "user") != "user":
            continue
        # Only a direct instruction or an immediately preceding revocation.
        # Examples, quoted text and conditional instructions are not controls.
        if row["start"] > 160:
            continue
        prefix = source["body"][:row["start"]].strip()
        if prefix and not _REVOKE_PREFIX.fullmatch(prefix):
            continue
        withheld.add(n)
    if withheld:
        for row in rows:
            if row["seq"] in withheld:
                row.update(state="filtered", withheld=True)
            if row.get("subject", {}).get("turn") in withheld:
                del row["subject"]


def reconcile(sources, rows, include_turn_only, active_turn_id, package_scope, scope_contains):
    """Output all spans with a disposition, including superseded and folded spans."""
    by_seq = {s["seq"]: s for s in sources}
    current = sources[-1]["seq"] if sources else 0
    folded = {s["seq"] for s in sources if CONTINUE.fullmatch(s["body"].strip())}
    # Preserve insertion order without a list search on every repeated rule.
    live = {}
    active = live.values()
    slots = {}
    duplicates = {}
    holds = HoldState()
    choices = ChoiceIndex()
    counts = Counter(r["seq"] for r in rows)
    for r in rows:
        seq = r["seq"]
        r["scope"] = package_scope(r["body"]) if r["slot"] == "package_manager" else "project"
        if r["scope"] is None:
            r["slot"] = r["value"] = None
        r.update(category=_classify(r), state="active")
        if seq in folded:
            r["state"] = "continuation"
            continue
        if SENSITIVE.search(r["body"]):
            r["state"] = "filtered"
            continue
        if r["turn_only"] and not (include_turn_only and (
                by_seq[seq]["turn_id"] == active_turn_id if active_turn_id is not None else seq == current)):
            r["state"] = "expired"
            continue

        completed = follow_up = None
        if not r["slot"] and not r["turn_only"] and counts[seq] == 1 and by_seq[seq]["body"].strip() == r["body"]:
            follow_up = FOLLOW_UP.fullmatch(r["body"])
            report = follow_up[1] if follow_up else r["body"]
            completed = completion_target(report, active)
            # A second clause may already be expired or filtered out of
            # the active set. Never close the remaining fragment by name.
            if completed is not None:
                prior = completed["seq"]
                if counts[prior] != 1 or by_seq[prior]["body"].strip() != completed["body"]:
                    completed = None
        if completed is not None:
            old = [completed]
            r.update(category="change", reported_done=completed["seq"])
            completed["closed_by_user"] = seq
            if follow_up:
                old.extend(hold_transition(active, r, by_seq, counts, holds) or [])
        elif r["slot"]:
            old = [v for (slot, scope), v in slots.items()
                   if slot == r["slot"] and scope_contains(r["scope"], scope)]
        else:
            old = format_revision(active, r, by_seq, counts, choices)
            if old is None:
                old = hold_transition(active, r, by_seq, counts, holds)
            if old is None:
                text = r["body"]
                transition = r["category"] == "change" or WAIT.search(text)
                old = _transitions(active, r) if transition else []
        # Only fold whole, standalone repeated restrictions or status questions.
        # A repeated task may be a request to perform the action a second time.
        if (counts[seq] == 1 and by_seq[seq]["body"].strip() == r["body"]
                and r["category"] in ("rule", "note") and not r["slot"]
                and not r["turn_only"] and len(r["body"]) < 512):
            prior = duplicates.get(r["body"])
            if prior and prior["state"] == "active" and prior not in old:
                old.append(prior)
            duplicates[r["body"]] = r
        if len(old) == 1 and "subject" not in r and (edit := REPLACE.match(r["body"])):
            source = old[0]
            subject = SUBJECT.fullmatch(source["body"])
            if subject and subject["value"].casefold() == edit[1].casefold():
                r["subject"] = {"turn": source["seq"], "quote": subject["label"]}
            elif "subject" in source:
                r["subject"] = source["subject"]
        for prev in old:
            prev.update(state="retired", replaced_by=seq, repeated=prev["body"] == r["body"])
            if prev["slot"]:
                slots.pop((prev["slot"], prev["scope"]), None)
            del live[id(prev)]
            holds.update(prev, by_seq, counts)
        if r["slot"]:
            slots[r["slot"], r["scope"]] = r
        live[id(r)] = r
        holds.update(r, by_seq, counts)

    changes = dict(literal_pairs(rows, by_seq, counts))
    if changes:
        edits = set(changes.values())
        for r in rows:
            if r["state"] != "active":
                continue
            if r["seq"] in changes:
                r.update(state="retired", replaced_by=changes[r["seq"]], repeated=False)
            if r["seq"] in edits and r["category"] == "goal":
                r["category"] = "change"
    redirects(rows, by_seq, counts, holds.controls)
    link_amendments(rows, by_seq, counts)
    link_completed(rows, by_seq, counts)
    _withhold_quotes(by_seq, rows)
    active = [r for r in rows if r["state"] == "active"]
    _conflicts(active, by_seq, counts)
    for r in active:
        if (len(r["body"]) <= 96 and not r["turn_only"] and counts[r["seq"]] == 1
                and PREVIOUS_WITHDRAWAL.fullmatch(r["body"])
                and by_seq[r["seq"]]["body"].strip() == r["body"]):
            r.update(category="change", previous_withdrawal=True)
        critical = r["category"] == "rule" or BOUNDARY.search(limit_text(r["body"]))
        r["priority"] = (120 if critical else 110 if r["category"] == "change"
                         else 45 if "paused_by" in r else 15 if r["category"] == "note"
                         else 80 if r["kind"] == "requirement" else 60)
    link_spellings(active, by_seq, counts)
    # Keep short spaces and line breaks between adjacent surviving excerpts
    # of the same prompt. JSON-escape them on the wire. Never bridge removed
    # snippets, Markdown markers or filtered text. Receipt keys stay stable.
    for i in range(1, len(rows)):
        prior, row = rows[i - 1], rows[i]
        gap = row["start"] - prior["stop"]
        if (row["seq"] != prior["seq"] or not 0 < gap <= 8
                or row["state"] != "active" or prior["state"] != "active"):
            continue
        separator = by_seq[row["seq"]]["body"][prior["stop"]:row["start"]]
        if not separator.strip(" \t\r\n"):
            row["snippet_start"] = row["start"]
            row["start"] = prior["stop"]
            row["body"] = separator + row["body"]
    return rows
