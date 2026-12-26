# Coding at the default budget · 默认预算下的长会话

The [first coding test](../protocol.md) tied a recent-message window on
perfect solutions. It exposed two cases where Relay omitted an updated
choice that the recent window kept. We therefore plan a second exercise.
Keep the published v0.8.0 code unchanged. Freeze this plan before reading
the new cases and collecting implementations.

Four fresh contexts of the same assistant family each write three new
synthetic programming conversations. Each author is asked for 32–50 user
messages per task, about 3,800–7,600 raw UTF-8 bytes, a starter with an
explicit JSON interface, a short plausible session summary and 5–7 hidden
examples. Each author writes one complete summary, one missing a decision
and one retaining an obsolete choice. There is no required position for
that decision. Keep variations in length and report them. Previous tasks
and the plugin are hidden from the authors.

Use the [same implementation and scoring rules](../protocol.md). Keep
eight new implementation contexts, one submission for each of 12 tasks
per context. Each task has two attempts in each condition. Each writer
gets a task only once and has no score feedback. Use `262613` to shuffle
task IDs and `262710 + r` for display order, with the same round-robin
assignment. The new conditions are as follows.

1. Summary plus starter.
2. Same, plus the most recent complete messages in 3,600 bytes.
3. Same starter and summary, plus the standard adaptive handoff with
   3,600 base bytes, no extra review and no feedback.
4. Same as 3, with compact formatting enabled. Check exact restoration
   before showing these inputs to any implementer.

Primary measure is the number of implementations that pass every example.
Report individual examples, input bytes, repeat consistency, gains and
losses. Count compression costs on the added packet only. This exercise
cannot measure live host behavior or infer user success rates. No answers
from the shorter exercise are reused.

首轮代码验收里，按整道题通过计，Relay 与只带最近几轮原话打平。这次换成长会话，
固定 3,600 字节默认预算。四组分别只看摘要、同时看最近原话、同时看标准交接、
同时看紧凑交接。每题每组各交两份代码，交卷者不知道标签和测试。先保存所有
实现，再执行隐藏样例。每组四份摘要准确，四份漏掉一项决定，四份保留一个旧值。
这是人为安排的压力测试。
