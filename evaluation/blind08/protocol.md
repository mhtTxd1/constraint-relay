# Constraint Relay 0.8 · preregistered local replay

The artifacts below are synthetic, written separately from the selection code.
This protocol is committed **before the maintainer opens or runs the four sets**.
The release candidate will be identified by a separate commit after implementation.
The reference release is v0.7.0, `a69cf0e51e7e614aedc3601cf11b9367562dbf6f`.
Freeze the first results, including failures. Label any later changes and
repeat measurements as development work. These are demonstrations on small
constructed samples. They cannot supply a reliability guarantee for users.

## Files

SHA-256 uses UTF-8 with CRLF converted to LF. Keep the identifiers and all
cases. Note any invalid reference explicitly, keep the raw result, and label
any rescoring.

| File | Intended exercise | SHA-256 |
| --- | --- | --- |
| field-context.json | 30 dialogues, two checkpoints each | `392138b46fd139ce69a0eb4eb75feeda49c5646ebe36009b0c606377ca4741e9` |
| field-questions.json | 24 two-fact questions | `d9ccb41ea932e95d3783b032443350536ea036238db73e41bf7683c77401472b` |
| quiet-questions.json | 48 follow-ups where silence is preferred | `71247ddbb778113778c552e02358c3643c90d784b2d46f92c1c20664a071865f` |
| single-blind.json | 80 explicit questions, 40 recoverable | `55a9d84e501b30775b0bb43bc4eee5da1e520465d6d1f505e575d3c46897d345` |

## Primary outcomes

1. Replay `field-context` with the same Codex-style local ledger and the
   `context_holdout.py` judge for both releases. Use the authored budget first,
   then 3,600 bytes as a secondary check. No extra review. A strict pass
   requires the specified goals and limits, no stale turn, detached action,
   invalid quote or overrun. Report paired gains and losses, missing targets,
   stale targets, guard gaps and strict sessions. A quote proves availability,
   not whether a model will follow it.
2. Replay `field-questions` with a **900-byte stress budget**, one compaction
   followed by the actual user prompt. Score the number of questions with
   both designated sources fully present before and after any supplemental
   retrieval. Also count individual sources, unexpected supplementary turns,
   questions with only unexpected hits and measured payload bytes. A source
   must match the original turn after concatenating its in-order top-level
   quotes and trimming surrounding whitespace. Count a partial quote as a miss.
   The primary comparison is new host review versus previous host review.
   Secondary checks use a 3,600-byte base and the controls below.
3. On `quiet-questions`, add any later user messages after compaction and
   count any supplementary reply to the final prompt as unwanted. On
   `single-blind`, use the same 12 synthetic restrictions and 900-byte
   budget as `explicit_questions.py`. Report exact hits, misses, wrong
   returns, unwanted replies and silence separately. Run both releases
   with review off and on. Never count silence as a correct answer to a
   recoverable question. Verify whether the source was already in the packet.

## Reader exercise

Use fresh, separate assistant contexts. Give each reader one input per scenario
without filenames, reference answers, outcomes or variant labels. The visible
format and verification hints can reveal aspects of the intervention. All
readers belong to the same assistant family. This is a small comprehension
check, not a multi-provider or live harness trial.

Use these six conditions in order, all with adaptive selection and the standard
format except condition 5.

1. v0.7.0, host review, 900 bytes.
2. Candidate, review off, 900 bytes.
3. Candidate, host review, 900 bytes.
4. Candidate, review off, 1,412 bytes.
5. Candidate, host review, 900 bytes, compact format.
6. Candidate, review off, 900 plus the rounded mean payload increase of
   condition 3 over 2, clipped to [0, 512]. This sets an approximate budget
   control without consulting answers. Compare the *realized* costs too.

Use Python's seeded shuffle with 8026 for scenario allocation. Cycle through
conditions by (shuffled position + zero-based reader index) modulo six.
Shuffle the display order for each reader with seed 8126 plus the index.
Request short answers with turn citations or a clear abstention. Archive the
raw answers against anonymous item numbers before grading. Verify that the
compact packets decode to the same selected quotes, annotations, budget
charge and follow-up text as standard packets. Report actual UTF-8 bytes of
the two transport bodies, excluding the display newline. Estimate input tokens
using cached o200k_base, excluding the user's question and all host framing.

Shuffle answers for two separate graders. Give graders the question, the
rubric and response with no condition labels. Grade each fact as supported
and correct, abstained or wrong. Credit it in the strict score only when
both graders say correct and the answer cites the expected source for that fact.
Also report both-fact answers, disagreements and wrong guesses. Keep reader
answers distinct from the automatic source metric. For repeatability store
the packet hashes, grading decisions and totals. The replay code makes no
model requests. Recomputing a grade from a fresh model response is stochastic.

## 中文说明

四组数据都是另行编写的合成对话。本文件在维护者首次查看或运行它们之前提交。
先固定候选代码，再开封。保留首次结果，此后根据样本进行的修正单独报告。
首要指标为原定预算下交接是否完整、900 字节压力场景下两项所需原话是否齐全、
不该补充时是否保持静默，以及明确追问的正确返回和误返数量。另测 3,600 字节预算。
六组阅读条件分别是旧版开启核对、新版关闭、新版开启、新版关闭但多给 512 字节、
新版开启并用紧凑格式，以及新版关闭且按平均额外用量调整预算。
阅读者看不到条件标签及答案。两位独立评分者均认可且引对来源，才计为严格命中。
同系列助手的阅读结果、引文是否出现和真实工作中能否按要求执行是三个不同的问题。
