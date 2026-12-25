# Same input, different answers?

We ran the [transfer test](../protocol.md) and opened its answers. The new
ranking changed only five of 24 handoffs versus the frozen candidate at
3,600 bytes. The new condition returned three extra correct objects. **Two
of those three saw exactly the same evidence in both conditions.** A
difference in total scores can include variation between readers.

This is a diagnostic follow-up on known tasks. No new tuning, exclusions or
changes to earlier scores. Use all 24 transfer tasks and exactly the original
two standard handoffs, initial settings, supplied summaries, last messages,
instructions and scoring. Label a task changed only when its handoff strings
differ, even by one character. Hash and verify the original inputs first.

Use three pairs of new readers. Each pair sees all 24 cases once per reader,
in the same order within a pair. Shuffle the ordered task file list with
`random.Random(25481 + pair_index)`, zero based. Alternate the two
conditions with the candidate after the ranking change first for the
odd-numbered reader and second for the even-numbered reader. Each reader
sees 12 of each condition. Store the anonymous answers before scoring.

Report exact objects, paired gains and losses separately on changed and
unchanged items, per pair and summed. Retain field and collateral scores.
Identical cases give a check on reader variability. The other cases on a
reader sheet can affect its answers. Three attempts at one item are still
one task. No significance or real-user success claim.

## 中文说明

首轮新旧排序多答对的三题中，两题收到的原话完全相同。保留原分数，再让三对
独立上下文中的助手重复作答。每对看到相同顺序、相同初始配置、摘要和最后一条
要求，交接条件交替分配，互为对照。仅按交接原文是否变化分组，分别统计五题
和其余十九题的全对数、配对得失。其他题可能影响回答，三次作答也不等于三个
独立任务。本轮用于解释波动，沿用已公开的题目和原先的严格评分。
