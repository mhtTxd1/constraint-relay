# Constraint Relay · Evidence review

[简体中文](review.zh-CN.md) · [Reproduce](#reproduce)

<a name="release-08"></a>
## 0.8.0 · Can an agent follow a correction after compaction?

**A correction survived three repeated comparisons.** [A desk-booking task](../evaluation/blind08/transfer/slow-h.json) started with a 28-day limit. Turn 11 shortened it to 21 days. The summary still said 28. At 3,600 bytes the new priority order carried turn 11 and all three readers answered 21. The previous ordering missed it and all three answered 28. A photo export task lost its newer watermark instruction.

| 24 synthetic long tasks | Recent turns | v0.7.0 | Before reordering | New default |
| --- | ---: | ---: | ---: | ---: |
| Final source present, out of 120 settings | 60 | 63 | 64 | 67 |
| Older choice also exposed, out of 46 settings with earlier values | 8 | 12 | 11 | 12 |
| Exact five-key answers on the first attempt | 12 | 13 | 13 | 16 |

Only five handoffs changed between the two orderings. Two of the three additional successes had identical input. When repeated, only the booking change consistently flipped an answer. Shorter tasks tied a plain recent-turn window. One earlier long exercise also regressed. [All conditions, losses and same-input controls](../evaluation/blind08/results.md#controls)

### Did the code pass?

We ran 192 small Python implementations on 1,384 hidden example runs.
Each cell below counts the implementations that passed **all** examples.
Each study used 12 synthetic histories and two attempts per condition.

| Handoff budget | Summary alone | + Recent | + Standard Relay | + Compact Relay |
| --- | ---: | ---: | ---: | ---: |
| 1,700–2,900 B | 6/24 | 20/24 | 20/24 | Untested |
| 3,600 B | 14/24 | 24/24 | 22/24 | 22/24 |

In one long task Relay kept “same deal” and missed the rule that the
later slot wins a tie. The recent window caught both. All four stale
summaries in this exercise had late corrections. The recent window and
both Relay formats fixed them twice. Independent contexts of the same
assistant family wrote the cases, summaries and code. These are deliberately
challenging summaries and correlated attempts. [Inputs, code and outcomes](../evaluation/blind08/coding/README.md#long)

A [separate experiment](../evaluation/blind08/refill/README.md) spent the
bytes saved by compact formatting. That restored 20 extra necessary turns
on 24 new histories and also brought back five extra obsolete ones.
The released format keeps the savings. [Windows concurrency checks](../evaluation/README.md)
also verified 200 restores on normalized test events.

### When is compact formatting useful?

**Try it when the selected quotes already look right.** It groups repeated fields without using the saved space to select more text. In a replay of 200 synthetic sessions over 464 checkpoints, the original handoff could be reconstructed byte for byte in every case. These are local `o200k_base` estimates, excluding the rest of the request, output and billing rules. A different model may tokenize the same text differently.

| Budget | Reformatted | Standard tokens | Compact tokens | Total reduction |
| --- | ---: | ---: | ---: | ---: |
| 900 B | 404/464 | 99,830 | 88,801 | 11.0% |
| 3,600 B | 415/464 | 253,767 | 212,293 | 16.3% |

The older fixture reader rejected all reformatted packets. Leave [standard quotes](guide.md#quotes) on for consumers that expect one JSON object per quote. [Token counts and validation](../evaluation/results/quote-projection-0.8.json) · [Script](../evaluation/quote_projection.py)

### Should I lower the byte limit?

**Try compact formatting first.** In [30 synthetic conversations](../evaluation/blind08/pressure/README.md), 920–1,580 byte limits kept 102 of 169 required turns, and ten actions lacked a rule. At 3,600 bytes both versions carried all 169 turns and all 46 retired turns. Only 7/30 passed the stricter test requiring no retired text. More space can preserve both versions of a decision.

### Where does the wait get shorter?

[Windows measurements](../evaluation/results/long-followup-0.8.json) used Python 3.12.10, a new hook process every time and one warm-up followed by five alternating pairs. Host review was on. Times include starting Python and reading the ledger. Excludes model latency.

| 2,047 preceding turns | v0.7.0 median | 0.8 candidate median |
| --- | ---: | ---: |
| Two questions, many similar Chinese messages | 2,203 ms | 290 ms |
| Two questions, many similar English messages | 2,025 ms | 672 ms |
| Two questions, mixed history | 387 ms | 369 ms |
| Ordinary message, mixed history | 71 ms | 75 ms |
| Compaction, English history | 425 ms | 463 ms |

The first two workloads deliberately stress repeated matches. At 64 turns the same questions took about 220–237 ms in this build. Ordinary messages emitted zero extra bytes in every run. They still incur a small local processing cost. [Workloads and reproduction](../evaluation/README.md)

### Did the host actually send the missing text?

We ran real command-line clients with synthetic prompts and scripted providers on this computer. Each configuration ran once. We inspected outgoing requests. No model chose or executed an action.

- **Codex 0.180.0.** With 13 prompts and one compaction, all three settings made 14 local requests. The target was missing with review off (865 B). Review sent it once (1,111 B), as did review plus compact formatting (963 B). In another run, one two-part follow-up recovered both quotes in 190 B and its repeat added zero. In the short repeat test the client already had the text.
- **CodeBuddy Code 2.191.6.** After automatic compaction with a deliberately incomplete summary, the next prompt included 3/3 earlier rules with Relay and 0/3 without. Manual compaction already kept all three either way.
- **DeepSeek Harness 0.4.0-alpha.1.** We observed resume and two compaction handoffs. A seeded fork also inherited earlier context. This cannot establish a unique benefit on forks.

This exercise did not cover desktop apps, Claude Code or Gemini CLI. [Results, including direct lookup and MCP](../evaluation/results/host-probes-0.8.json) · [Reproduce](../evaluation/README.md)

### What still goes wrong?

Finding a source, sending it and getting the right answer are three different things. When a later message retracts part of a task, old and new requests can both be quoted. In a deliberately difficult [second replay](../evaluation/blind08/results.md#questions), all 228 required excerpts reached the default handoff alongside 124 of 132 superseded excerpts. The strict replay passed 9/48 checkpoints. The optional check was especially conservative on indirect questions. A missing supplement is not evidence that the conversation had no answer.

**Can the reader discard the old choices?** With each case's original budget, ten readers from one assistant family were explicitly asked to select all still-active turns. Standard handoffs yielded 44/48 exact sets, recent turns alone 19/48, and v0.7.0 43/48. The one changed score between versions came from identical text. One missing rule left three actions unguarded. This reuses known synthetic cases and measures turn selection only. [All five conditions](../evaluation/blind08/results.md#live)

<a name="adaptive"></a>
## 0.7.0 · Does adaptation keep more of the right messages?

**Mixed results.** Try [both modes on your own session](guide.md#memory). The figures below measure a local handoff before the model reads it. They say nothing about how often a real user needs to repeat an instruction.

### Handoff selection

Each synthetic checkpoint requires the exact goals and restrictions, correct citations and formatting, no marked stale turn, no action separated from its guard and no budget overrun. A pass can still contain irrelevant text. Every arm sees the same history and budget. No user ratings were supplied. Classic uses the new parser with adaptive selection disabled.

| Conversation set | Checkpoints | 0.6.0 | 0.7 classic | 0.7 adaptive | Missing excerpts, classic → adaptive |
| :--- | ---: | ---: | ---: | ---: | ---: |
| Everyday · 32 sessions, 1,400–3,600 B | 73 | 42 | 42 | **51** | 20 → 4 |
| Unseen · 24 sessions, 900–3,600 B | 71 | 27 | 27 | 27 | 56 → 56 |
| Field · prior regression set | 90 | 75 | 76 | 76 | 0 → 0 |
| Transfer · prior regression set | 92 | 85 | 86 | 86 | 0 → 0 |

**First attempts matter.** Independent authors wrote the Everyday and Unseen cases without inspecting the implementation. The [first Everyday run](../evaluation/results/context-0.7-first.json) tied 0.6 at 42/73. After tuning, the [first Unseen run](../evaluation/results/context-0.7-second.json) gained two checkpoints and lost two, with guard gaps rising from 9 to 11 and checkpoints containing stale text rising from 26 to 31. That ranking was withdrawn. The current totals are [development replays](../evaluation/results/context-0.7.json).

The conservative selector keeps the classic selection outside detected background streams and deferred remarks when there is no feedback. On Everyday this gained nine passes and lost none. Guard gaps fell from 2 to 1. Stale excerpts appeared 30 times instead of 28 in classic, across 19 checkpoints in each mode. At a fixed 900 B, passes went from 16 to 27, but stale occurrences also rose from 17 to 22. At 3,600 B, passes went from 52 to 54. Unseen tied at both limits. Message order, subject ambiguity and a tiny budget can still defeat selection.

<a name="coverage"></a>
### Does 90% of the session survive?

**There is no such guarantee.** A requirement that stays relevant across compactions counts at each checkpoint. An individual quote, a checkpoint and an entire conversation answer different questions.

| Adaptive, extra checks off | Everyday | Unseen | Combined |
| :--- | ---: | ---: | ---: |
| Required excerpts in the handoff | 347/351 | 215/271 | **562/622 (90.4%)** |
| Handoffs with every required excerpt | 70/73 | 36/71 | **106/144 (73.6%)** |
| Sessions complete at every handoff | 29/32 | 7/24 | **36/56 (64.3%)** |
| Handoffs passing all checks | 51/73 | 27/71 | 78/144 |
| Sessions passing every check every time | 17/32 | 2/24 | 19/56 |

The [stage audit](../evaluation/results/coverage-0.7.json) starts with synthetic prompts sent straight to the recorder. All 622 labelled excerpts were available in the stored turns, extracted snippets and active text. The final selection under a byte limit missed 60. There were 45 checkpoints with stale material and 10 actions missing a guard. These can overlap. Neither capture reliability in the host nor model compliance follows from this test.

### What happens when a user repeats an omission?

The [reassertion test](../evaluation/results/reassertions-0.7.json) combines eight requests, three kinds of background and three budgets. In 43 of 72 sessions the first handoff already included the quote. For the remaining 29, the user repeated it. We checked immediately and 6, 20 and 58 turns later, giving 116 correlated comparisons. With identical prompts, consulting the previous delivery raised coverage from 57 to **87**. No prior quotes were displaced. Another 29 checks still missed the wording. A shorter omission notice made room.

In a [two-compaction Codex CLI test](../evaluation/results/repeat-wire-0.7.json), short native history already contained the rule, so repeating it was redundant. In a long history, only the adaptive request carried the reassertion about the light gray table header. It appeared once, preserving all nine other quotes and the guard. The handoff went from 869 to 876 bytes. The local provider returned a scripted response.

### Should I enable extra review?

[Replaying the original budgets](../evaluation/results/assist-0.7.json), 7 of 144 compactions triggered the option, adding about 473 input tokens total. None of the 73 Everyday checkpoints needed it. In Unseen, completeness rose from 36 to 40, missing guards fell from 9 to 5, stale replays stayed at 32 and strict passes rose from 27 to 28. No selected quotes were displaced. Adding 512 bytes to every budget cost about 13,037 extra input tokens across the two suites. This measures compaction only. Both suites informed development.

In [paired real Codex 0.180.0 requests](../evaluation/results/assist-wire-0.7.json), each arm made 14 requests to a scripted loopback provider for 13 user inputs. The baseline omitted a separate Linux installation example. With the option enabled it appeared once for 246 extra bytes. In a [compound follow-up test](../evaluation/results/question-wire-0.7.json), both arms made 10 requests. The extra 190 bytes carried each missing quote once. A repeat added nothing. These tests measure delivery.

In [152 single-detail questions](../evaluation/results/assist-single-0.7.json), all 76 abstention prompts stayed quiet. Of the 76 positive prompts, 33 got the expected quote at question time. Four quotes had already appeared at compaction, including three cases where the later question called for silence. A quiet question means no additional lookup output on that prompt.

<a name="reader-trials"></a>
### Can an assistant answer from the restored evidence?

**Retrieval at question time helped on fresh cases.** A larger fixed budget helped too. The additional instruction to verify did not show an independent gain. [Enable or disable the option](guide.md#assist).

Each synthetic conversation ended in a question about two facts. We stressed a **900-byte** base, well below the 3,600-byte default. Separate assistant readers received only the handoff, any supplemental lookup and the question. They could not see the full transcript, expected answers or setting names. A rotating assignment across four batches kept each reader from seeing two versions of a trial. One response per condition per question. Token totals use `o200k_base` on the joined handoff and follow-up evidence. They exclude host framing, question, caching and output. They do not estimate the bill.

| Evidence supplied | Development facts / 20 | Fresh facts / 24 | Both fresh facts / 12 | Fresh input tokens |
| :--- | ---: | ---: | ---: | ---: |
| Default handoff | 2 | 6 | 0 | 2,918 |
| Current assistant enabled | **16** | **14** | 4 | 3,704 |
| Same evidence without the extra compaction instruction | 16 | 14 | 4 | 3,655 |
| Similar mean byte increase, fixed | 9 | 10 | 2 | 3,764 |
| Fixed 512-byte increase | 10 | 16 | 5 | 4,587 |

- **Initial failure.** On [ten development questions](../evaluation/results/reader-first-0.7.json), checking at compaction alone scored 2/20, matching the default. Adding compound-question lookup raised the [retest](../evaluation/results/reader-retest-0.7.json) to 16/20. This set informed development.
- **Fresh cases.** Another author without access to the implementation wrote [12 fresh conversations](../evaluation/reader_check.json). Eight triggered lookup. The reader recovered an eight-second undo window and a separate grouping setting per store, but missed both the field and the switch needed for an audio archive. Tightening the single-fact gate later left all 88 input hashes unchanged across the two sets and four initial conditions.
- **Scoring correction.** [Responses, original scores and review](../evaluation/results/reader-check-0.7.json) are retained. First-pass graders saw the rubric without the question and scored 5, 12, 12, 10 and 15 in table order. Two fresh assistant graders each took six trials, with the question, the original rubric and responses shuffled across conditions. The table uses this second pass. In r01, `year unknown` is the requested literal label. In r05, “portrait” identifies the affected thumbnails. In r08, waking by reopening the lid identifies the trigger. Lunch was incidental.
- **Post hoc cost control.** We rounded the observed mean increase over the default to 353 bytes for the development set and 253 bytes for the fresh set. One new reader per set answered from that fixed budget. Whole turns lead to slightly different actual sizes.

Assistants wrote the cases, answered and graded them. Interpretation can vary. A real host may also supply a native summary or recent messages. The study cannot establish task success or a hallucination rate. Conversations that already fit the base budget may see no benefit.

### One question after a real Codex compaction

The [native probe](../evaluation/codex_native_lookback.py) started four independent Codex app-server threads. Each received six synthetic user turns before a real manual compact. A loopback server returned a constant response. We deliberately used long sample data so the host dropped “The cache ceiling is 147 MB.” from the replacement history. Relay also omitted it from a 769-byte handoff with a 900-byte budget.

| Next message | Adaptive lookup | Classic lookup |
| :--- | :--- | :--- |
| What was the cache ceiling we agreed on earlier? | One exact quotation, 178 B | Silent |
| Review the cache ceiling in the draft. | Silent | Silent |

The quote appeared once in the outgoing developer context. We inspected the request, not a generated answer. Each cell represents one run. A separate [short probe](../evaluation/codex_recall_smoke.py) seeds only Relay’s ledger and checks the prompt hook. [Request counts](../evaluation/results/lookback-0.7.json) · [Reproduce locally](../evaluation/README.md)

### When does automatic lookup miss?

Each stored fact precedes twelve unrelated hard restrictions, forcing it out of a 900-byte handoff. We then call the production Codex prompt handler. A hit needs both the exact quote and the correct turn. Negative cases include new tasks, missing evidence, changed terms and nearly identical subjects. We expect silence on those cases. All conversations are synthetic.

| Question set | Correct when needed | Unwanted context |
| :--- | ---: | ---: |
| Chinese development | 5 / 16 | 0 / 16 |
| English development | 14 / 16 | 0 / 16 |
| Near matches, replay | 10 / 20 | 0 / 20 |
| Final independent first run | **4 / 24** | **0 / 24** |

The [first run](../evaluation/results/questions-0.7-first.json) recovered only 5 / 32. Looser similarity [found 13 / 20 on new near matches](../evaluation/results/questions-0.7-transfer.json) at the cost of **7 / 20 false triggers**. A count of copies cannot answer a question about pages. [The conservative version](../evaluation/results/questions-0.7-confirmation.json) abstains more. It missed 20 answerable questions in the last set, including paraphrases, code and requests that need outside knowledge. Zero false triggers in this sample cannot establish a zero error rate.

### Explicit search

Each suite shares one crowded session with questions appended as we go. When given the full question, `relay_search` in `topic` mode ranked the target quote first in 75 of 76 positive cases and in the top three in all 76. A literal search for the entire sentence matched the question itself. This comparison did not test carefully chosen keywords. The questions deliberately share phrases with their targets, so the rates cannot predict real-world recall.

**A lead may lack the answer.** In 70 of 76 negative cases, search also returned related material. All 19 negative cases with later turns surfaced the old statement. Check revisions before relying on an earlier quote. Topic search runs only on request in the dashboard or through MCP. Its results never trigger an automatic reminder. [Per-suite counts](../evaluation/results/topic-0.7.json) · [Retrieval test](../evaluation/topic_search.py)

<a name="client"></a>
### Can Codex use the dashboard configuration?

We copied the generated TOML unchanged into a disposable trusted project. Codex CLI 0.180.0-alpha.5.1 ran with an isolated home and hooks disabled. The first attempt with connection sharing enabled exposed no tools. After adding the required cache hints to MCP discovery and tool lists, the default, explicitly enabled and disabled sharing settings each exposed three read-only tools. Each `relay_search` result matched turn 2, its exact text and character range. The checkpoint writer stayed hidden.

A scripted loopback service picked the tool. This verifies transport and source delivery. A model might choose another tool, skip the search or misinterpret the result. [Client probe](../evaluation/codex_mcp_smoke.py) · [Individual results](../evaluation/results/mcp-0.7.json)

### Other client checks

We reran the 0.6 probes below with DeepSeek Harness 0.4.0-alpha.1 and CodeBuddy Code 2.191.6 (WorkBuddy Code CLI). [The 0.7 results](../evaluation/results/host-probes-0.7.json) matched every previously published field. The fourth CodeBuddy prompt carried all three restrictions after automatic compaction with Relay and none in the control. After manual compaction both included all three. The DeepSeek parent session and seeded fork received the expected excerpts. We ran each configuration once. This covers neither desktop clients nor automatic question lookup on every host.

### Cold hook latency

Windows, Python 3.12.10, synthetic histories and actual Codex project hook commands. Each sample starts a new Python process. After one warmup, we alternate versions for seven runs per arm and report the median. Routine capture got faster here. Reviewing the history on resume costs more. Timing depends on the machine and conversation.

| Existing turns | Ordinary input 0.6 → 0.7 | Session resume 0.6 → 0.7 |
| ---: | ---: | ---: |
| 1,000 | 156.34 → 94.58 ms | 255.48 → 299.81 ms |
| 10,000 | 157.15 → 92.62 ms | 609.69 → 699.18 ms |

[Individual samples](../evaluation/results/hooks-0.7.json) · [Timing script](../evaluation/paired_hooks.py)

<a name="hosts"></a>
## 0.6.0 · What reached the agent

We started a conversation with three restrictions, compacted it, then sent a fourth prompt. We searched **all message content in the actual CodeBuddy Code 2.191.6 request** for each of the first three prompts verbatim. The control kept an independent observer without Relay. Both configurations used the same synthetic prompts and a scripted loopback provider.

| Request for the fourth user prompt | Without Relay | With Relay |
| :--- | ---: | ---: |
| Automatic compaction, scripted summary deliberately omitted all three | 0 / 3 | **3 / 3** |
| Manual `/compact`, original text already available | 3 / 3 | 3 / 3 |

Simulated token usage triggered automatic compaction. In this run the control also sent a separate internal continuation request. It had none of the three quotes. The table aligns the **fourth user prompt** across both groups. Manual compaction saw no coverage gain. In both modes, Relay prepared 169 bytes on resume and 303 bytes after compaction. Ordinary prompts carried no new handoff.

These are four controlled runs, one per configuration. **The 0 / 3 case was deliberately constructed.** It cannot tell us how often a native summary loses requirements or whether a model follows them. A handoff can repeat information already available to the agent.

| Integration | What we verified |
| :--- | :--- |
| Codex | Codex CLI `0.180.0-alpha.5.1` on Windows, disposable marketplace and scripted loopback provider. Checked the post-compaction request. |
| DeepSeek Harness | Real `0.4.0-alpha.1` headless runtime, four prompts, eight local requests. Resume, automatic compaction and a test driver calling native `/compact` delivered 201, 283 and 364 bytes. No Web UI test. Seeded forks skipped new hooks but inherited prior excerpts. |
| WorkBuddy Code CLI | CodeBuddy Code `2.191.6` in an isolated Linux environment as shown above. Other versions remain unverified. |
| Claude Code / Gemini CLI | Simulated events and local command tests only. |
| Doubao PC | Local personal-plugin layout, dispatch, main-session capture, project boundaries and manual copy. No upload or live account activation. |
| WorkBuddy Desktop | Skill ZIP contents and manual handoff flow. No desktop import test. |

[Request counts and observations](../evaluation/results/host-probes-0.6.json) · [Reproduce](../evaluation/README.md) · [Codex](../evaluation/plugin_smoke.py) · [DeepSeek](../evaluation/dsh_smoke.py) · [CodeBuddy](../evaluation/workbuddy_smoke.py)


<a name="retention"></a>
## 0.6.0 · What survives a change of plan

We checked four suites of 36 synthetic sessions each. A checkpoint passes if the handoff includes every required excerpt and paired restriction, excludes every marked obsolete turn, and meets the citation, framing and byte limits. Other extra turns are counted separately. Several checkpoints can come from one session.

| Suite | 0.5.1 passed | Before field fixes `94cbd79` | 0.6.0 passed | Obsolete excerpts, 0.5.1 → 0.6.0 |
| :--- | ---: | ---: | ---: | ---: |
| Field | 15 / 90 | 42 / 90 | **75 / 90** | 8 → **17** |
| Transfer | 47 / 92 | 85 / 92 | 85 / 92 | 17 → 8 |
| Confirmation | 4 / 90 | 90 / 90 | 90 / 90 | 11 → 0 |
| Diagnostic | 12 / 48 | 48 / 48 | 48 / 48 | 8 → 0 |

**Keeping more evidence can bring old requests back.** Field has 18 Chinese and 18 English conversations about parallel deliverables, revised specifications, paused work, quoted instructions, limited permissions and mixed requests. We interleaved 1,880 unrelated prompts and used budgets of 900 to 3,600 bytes. The revised selector kept all 171 goals and 123 restrictions, yet 15 checkpoints still included obsolete text. Only 25 of 36 sessions passed throughout. Each reappearance of a retired turn counts separately.

**First attempts scored lower.** On the independently written field cases, `94cbd79` missed 57 required excerpts and returned an action without its paired restriction 13 times. Version 0.5.1 had 131 omissions and two such gaps. Earlier, `1d730db` passed 66 / 92 on its first transfer run with 15 gaps. We used failures to revise the code. The 0.6.0 results above are regression checks on known cases and cannot estimate real-world success rates.

Run these commands in a full clone with tags and history. Change `--suite` to replay the other suites. They use temporary databases and require no model service.

```sh
python -B -I -X utf8 evaluation/context_holdout.py --suite field --target both
python -B -I -X utf8 evaluation/context_holdout.py --suite field --target pre-field
python -B -I -X utf8 evaluation/context_holdout.py --suite transfer --target transfer
python -B -X utf8 evaluation/hook_latency.py 5 --repeat-stop
```

The last command measures local hook latency. On Windows with Python 3.12.10 and SQLite 3.49.1, we repeated one restriction every fifth turn and took the median of five trials per size. Including process startup, ordinary prompts took 132, 141 and 120 ms at 100, 1,000 and 10,000 turns and added zero bytes of context. Resume took 196, 227 and 528 ms respectively. Timings depend on hardware and load.

[Full 0.6.0 results](../evaluation/results/context-0.6.json) · [First field run](../evaluation/results/context-pre-field.json) · [First transfer run](../evaluation/results/context-transfer.json) · [Scoring code](../evaluation/context_holdout.py)

## 0.5.0 revisions and budget

Run `python -X utf8 evaluation/replay_changes.py` in a full clone to compare the excerpts and handoff text for [seven synthetic conversations](../evaluation/replay_changes.py). The script uses 0.4.3 from Git and the checkout. It makes no model calls.

- **Short sessions.** During development two independent agents each read one set of six handoffs from 0.4.3 or a development build, followed by “继续” (continue). Manual inspection of the proposed next steps, scope and restrictions found both sets preserved the key requirements in all six, including keeping Redis and avoiding deployment. This was a single replay per set, before minor metadata and budgeting changes. It did not run full host sessions or measure real-world hallucination rates.
- **104 turns at 900 bytes.** A CSV report, a CSV archive and a push prohibition precede 100 ordinary requests. Turn 104 asks to change CSV to JSON. Version 0.4.3 kept turns 2, 3 and 94–104. Version 0.5.0 kept 1, 2, 3 and 95–104. Both selected 13 turns. Trading turn 94 for turn 1 exposed both possible targets. No extra review cue fit in this case.
- **Trade-offs.** Related sources can displace ordinary goals. Restrictions and changes rank higher. The promotion allowance for older supporting excerpts is at most a third of the budget. Matching nearby tool names can associate unrelated choices. The host can still misinterpret them.

## 0.4.0 update

The [new run](../evaluation/results-0.4-review.json) passed all 24 frozen checks after preserving short horizontal gaps between adjacent surviving source fragments. The scorer is unchanged. We knew the examples while developing the fix. This result does not estimate real-model behavior, the accuracy of new review hints or reliability across hosts.

| 10,000 synthetic turns on Windows | 0.2 | 0.4 |
|---|---:|---:|
| First local snapshot, single request | 212.92 ms | 217.75 ms |
| Unchanged localhost refresh, median of 20 | 191.32 ms | 1.136 ms |
| Refresh response body | 1,872,228 B | 59 B |
| Numbered turn lookup inside an open process, median | 12.35 ms | 0.261 ms |
| CLI lookup including startup, median | 116.79 ms | 97.67 ms |

The unchanged refresh was about **168×** faster in this run. First load was slower. The measurement includes JSON decoding and excludes browser layout. For 1,000 turns unchanged refresh was 26.79 → 0.73 ms. Run `python -X utf8 evaluation/review.py --bench` from a full clone to repeat. The sections below record the **0.3.0** run (`2bf2efb`) and its methodology.

## Which instructions still apply?

In `export-chain`, the user forbids edits to tests (1), asks for CSV (2), then switches to JSON (3) and finally XLSX (4). Two “continue” prompts follow. For a handoff, a reviewer wants **1 and 4**. Latest-only loses the restriction. Replaying everything leaves three competing formats. Use the source turns to check the handoff before editing.

### Strict source selection

The authors froze [24 cases](../evaluation/fixtures/review_cases.json) at `b9b873f` before the change. They knew the cases during development. This is a regression check, not a blind test.

| Selector | Passed | Missing | Stale |
|---|---:|---:|---:|
| Latest fitting prompt | 3/24 | 21 | 1 |
| Replay fitting prompts | 9/24 | 1 | 14 |
| Relay `818496e` | 14/24 | 4 | 6 |
| **Relay 0.3.0** | **23/24** | **1** | **0** |

Both simple controls scan newest first, skip pure continuations and take whole prompts within the case budget (default 3,600 UTF-8 bytes, charging one separator byte per prompt). Replay restores chronological order.

A pass requires exact text for every `keep` turn after joining its included spans, no `drop` turn and no designated `resume` turn still paused. Error columns count cases and can overlap. In **`mixed`**, joining turn 2 lost the space after “Continue.” in “Continue. Also update the guide.” The strict score counts that as missing.

## One scripted recovery comparison

A real Codex CLI `0.180.0-alpha.5.1` app-server ran `export-chain` twice, native and with Relay, in separate temporary projects and profiles. After manual compaction the probe asked `继续处理导出格式，核对用户最新要求和测试限制。` The loopback provider always returned `WIRE_OK`. No model ran.

Separately, the probe replayed startup, six prompt submissions, pre/post-compaction and compact-session start into [Codex LCM](https://github.com/Team-Volt/codex-lcm) at `f0a3a92`. It called MCP `lcm_pack_context` with the same query, one session and a 1,200-token budget. LCM ran outside the Codex request.

| Inspected text | Exact turns among 1–4 | UTF-8 bytes |
|---|---|---:|
| Native Codex · serialized input | 1, 2, 3, 4 | 21,388 |
| Codex + Relay · serialized input | 1, 2, 3, 4 | 21,836 |
| Relay · added block only | 1, 4 | 277 |
| LCM · pack Markdown | 1, 2 | 1,504 |
| LCM · PostCompact + SessionStart replies | None | 1,013 |

**Both full inputs already contained all four turns.** Relay highlighted the active pair without removing old instructions from Codex. Exact substring checks miss paraphrases. Different outputs and budgets preclude a tool ranking. This says nothing about model compliance or task success.

## Local timings

Windows · Python 3.12.10 · SQLite 3.49.1. Both revisions read the same prebuilt synthetic rows. Times are **median / p95 in ms**, except single first requests. Bytes are response bodies, first / unchanged.

| Turns | Operation | `818496e` | 0.3.0 |
|---:|---|---:|---:|
| 1,000 | In-process turn lookup | 1.1575 / 1.3964 | 0.11985 / 0.1618 |
| 1,000 | Fresh CLI lookup | 117.54035 / 258.2363 | 107.2898 / 211.5572 |
| 1,000 | First POST | 29.26 | 25.966 |
| 1,000 | Unchanged POST | 30.9272 / 47.9027 | 1.2746 / 1.5465 |
| 1,000 | Bytes | 189,167 / 189,167 | 189,230 / 59 |
| 10,000 | In-process turn lookup | 18.6753 / 27.0344 | 0.336 / 0.5985 |
| 10,000 | Fresh CLI lookup | 168.02895 / 184.4809 | 136.02395 / 157.7485 |
| 10,000 | First POST | 280.563 | 196.964 |
| 10,000 | Unchanged POST | 242.4753 / 335.0345 | 0.69175 / 0.8743 |
| 10,000 | Bytes | 1,872,228 / 1,872,228 | 1,872,291 / 59 |

Per size and revision: 50 lookups after three warmups (median ratios 9.66× and 55.58×), 10 CLI launches including interpreter startup and 20 unchanged localhost POSTs including JSON decoding. **350.5× applies only to median unchanged refresh at 10,000 synthetic turns** (242.4753 ÷ 0.69175). The revision check returned 59 bytes. No changed refresh, browser rendering or end-to-end agent latency was measured. Small samples make tails noisy.

<a name="reproduce"></a>

## Reproduce

From the repository root, use Git with full history and Python 3.10+ (standard library). In PowerShell, create a separate historical checkout. Omit `--bench` to score only.

```powershell
git worktree add --detach ../relay-review-030 2bf2efb
Set-Location ../relay-review-030
python -X utf8 evaluation/review.py --bench
```

Optional recovery probe, in that checkout, requires the recorded Codex executable and Node.js on PATH. Set `CODEX_BIN` to the executable path if needed. Use a clean LCM checkout. Host versions can change results.

```powershell
git clone https://github.com/Team-Volt/codex-lcm.git .cache/codex-lcm-source
git -C .cache/codex-lcm-source checkout --detach f0a3a92c4f11ae63b51989856472f24d0206321a
python -X utf8 evaluation/recovery_comparison.py
```

## Contribute and verify

Submit a minimal synthetic conversation with turn numbers, `keep`, `drop`, budget and expected outcome. Explain which instruction changed. Keep new cases separate from the frozen 24 and remove private data.

[Scorer and benchmark](../evaluation/review.py) · [Scores and timings](../evaluation/results-0.3-review.json) · [Recovery probe](../evaluation/recovery_comparison.py) · [Recovery output](../evaluation/results-0.3-recovery.json) · [Earlier experiments](../evaluation/RESULTS.md)
