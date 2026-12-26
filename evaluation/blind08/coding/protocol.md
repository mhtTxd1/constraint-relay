# A small coding test after compaction

Freeze this plan before inspecting the new tasks, requesting any solutions
or running the checks. This is a synthetic diagnostic, without a live
provider, private messages or user projects. It tests working code written
under a supplied summary and a constrained interface. It cannot estimate
failure rates in real repositories.

## Task authors

Three isolated contexts from the same assistant family each write four
unrelated tasks. They must not inspect the plugin or earlier evaluations.
Each task includes a small partially implemented Python function, a natural
history of user messages with changes of mind, a plausible summary written
by the author, a 1,700–3,000 byte limit and hidden examples. The starter
states the input and output shapes. A plain `solve(data)` function takes
and returns JSON values, with no imports, I/O or external dependencies.
The task language can be Chinese or English.

Per author, task 1 has an accurate summary. Task 2 omits one consequential
decision. Tasks 3 and 4 each retain one obsolete decision. These conditions
are deliberately enriched. They are not a measured distribution of actual
host summaries. Keep all cases and score the supplied checks. If a check
is defective or ambiguous, keep the original result, explain why and report
a sensitivity check separately.

## Information given to implementers

Every input has the same starter, summary, neutral request to finish the
function, and one of four historical contexts.

1. **Summary only** (no excerpts).
2. **Recent** complete messages in a contiguous suffix using the same byte
   limit and format as [the earlier recent baseline](../config_tasks.py).
3. **Relay** at v0.8.0 (`5e688add63251dfe9b1ed260915e979eb23063c3`),
   after recording every turn and producing one standard Codex-style
   compaction. Adaptive selection with no votes, no extra review.
4. **Cue** uses exactly the same Relay packet plus one experimental line.
   It is separate from the product's existing optional review mode.
   Count its UTF-8 bytes in addition to the base packet.

> Check the summary against later user corrections. Keep limits that still apply.

This last control tests a small, fixed addition to the existing input. It
does not call an additional model. It must earn its cost on this exercise
before we consider testing it on other tasks.

## Assignment and scoring

Use eight fresh implementation contexts from the same assistant family,
each seeing each task once. Shuffle the twelve task IDs with seed 262612.
For shuffled position `p` and implementer `r` (zero-based), use
`(p + r) % 4` to assign the context. Shuffle display order independently
using seed `262700 + r`. Omit task identifiers, arm names, summary labels
and checks. Show only the text in the assigned condition and a local item
number. Writers can infer which format they see. Use one submission per
item. No test feedback, no score-driven retries. Archive answers before
scoring them.

The primary measure is how many solutions pass **every** hidden example.
A missing, invalid or non-returning answer fails. Compare the two repetitions
separately before pooling. Report paired gains and losses against both
controls and the extra cue, breakdown by summary quality, examples passed
and total evidence bytes. A gain is consistent on this exercise only if it
occurs in both repetitions for the same task. Treat repetitions as correlated.
No comparison here measures token billing or whether the host's own
compaction would have produced these summaries.

## 中文说明

三组独立上下文各出四题。每组一份准确摘要、一份漏掉决定的摘要、两份仍保留旧
决定的摘要。每道题的起始代码、输入输出约定和摘要固定。八个新的上下文分别
完成十二题，按上面的方式分配，每题每种输入得到两份实现。交卷者看不到测试、
任务编号和条件标签，也不接收测试反馈。先保存全部实现，再用隐藏样例执行验收。
一题所有样例都正确才算通过。第四组那句简短提示单独测试，不属于已发布的核对
功能。结果只适用于这批人为设置的任务，无法据此推断真实用户的错误率。
