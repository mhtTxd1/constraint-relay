"""Ground a bare spelling follow-up in the preceding user's identity clause."""
import re


_NAME = r"[a-z0-9]+(?:-[a-z0-9]+)*"
_HANDLE = re.compile(_NAME, re.ASCII | re.I)
_SITE = r"git(?:hub|lab)?"
_COMMIT = rf"(?:when committing(?: to {_SITE})?|for (?:{_SITE} )?commits?),? "
_ROLE = rf"(?:{_SITE} )?(?:commit author|(?:commit )?(?:identity|username|account|handle))"
_IDENTITY = re.compile(
    rf"{_COMMIT}(?:please )?use ({_NAME}) as (?:the )?author|"
    rf"(?:{_COMMIT})?(?:please )?"
    rf"(?:use ({_NAME}) as (?:the |my |our )?{_ROLE}|use (?:the |my |our )?{_ROLE} ({_NAME})|"
    rf"commit as ({_NAME}))|(?:my |the )?{_ROLE} is ({_NAME})|"
    rf"请?(?:(?:在 *)?{_SITE} *)?(?:提交(?:代码)?(?:的时候|时)? *)?(?:使用|用) *({_NAME}) *(?:的|这个)?身份|"
    rf"(?:我的?)?(?:{_SITE} *)?(?:提交)?(?:用户名|账号|帐号|身份) *(?:是|为|用|[:：]) *({_NAME})",
    re.ASCII | re.I)
_BREAK = re.compile(r"[。！!;；]|\.(?= |$)|然后|接着|(?:,? (?:and |then |and then ))", re.I)
_INDIRECT = re.compile(
    r"[^a-z0-9 ,，.。!！:：;；\u4e00-\u9fff-]|"
    r"\b(?:never|no|not|if|unless|maybe|example|quote|said|says|translate|explain|suppose)\b|"
    r"不|禁止|别|无权|没|如果|假设|假如|除非|例如|举例|示例|引用|说|翻译|解释|是否",
    re.ASCII | re.I)


def link_spellings(active, sources, counts):
    """Annotate, never replace. Only inspect an adjacent, still complete turn."""
    for i, row in enumerate(active):
        name = row["body"]
        if (not i or not 3 <= len(name) <= 39 or not _HANDLE.fullmatch(name)
                or row["category"] != "goal" or row.get("paused_by") or row["turn_only"]):
            continue
        seq = row["seq"]
        prior = seq - 1
        if active[i - 1]["seq"] != prior or sources[seq]["body"].strip() != name:
            continue
        text = sources[prior]["body"].strip()
        if len(text) > 512 or name.lower() not in text.lower() or _INDIRECT.search(text):
            continue
        start = i - counts[prior]
        if start < 0 or active[start]["seq"] != prior or any(
                r["turn_only"] or r.get("paused_by") or r.get("review_turns")
                or r["category"] == "note" for r in active[start:i]):
            continue
        matches = []
        for clause in _BREAK.split(text):
            match = _IDENTITY.fullmatch(clause.strip(" ，,"))
            if match and match[match.lastindex].lower() == name.lower():
                matches.append(match[match.lastindex])
        # A second mention outside an identity clause could be code or a path.
        if len(matches) != text.lower().count(name.lower()) or not any(m != name for m in matches):
            continue
        row.update(category="change", priority=max(110, row["priority"]), review_turns=[prior])
        if len(matches) == 1:
            row["corrects_turn"] = prior
