# Evaluation results — 2026-12-16

The evidence below separates storage, selector behavior, host hook delivery, and model outcomes. No current result establishes improved real task completion or a breakthrough. All new host probes use an isolated temporary project, an isolated `CODEX_HOME`, and a loopback scripted Responses provider; they make no paid or external model calls.

## 0.2.0 plugin and inspector

The [design fixtures](../docs/PLUGIN-BASELINE.zh-CN.md) were authored while investigating the selector. They are visible regression tests. The comparison counts missing complete user sources and presence of a source designated for retirement in the final handoff, regardless of what a model might do. “Old” is 8481ae2. The simple replay control knows which prompts are continuations and filters expired excerpts.

| Synthetic slice | Selector | Missing sources | Cases including a retired source | Sum of final UTF-8 bytes |
| --- | --- | ---: | ---: | ---: |
| 15 short conversations, 2 extra continuations | Old | 9 / 21 | 6 / 15 | 3,866 |
| Same | 0.2.0 | 0 / 21 | 0 / 15 | 3,437 |
| 10 multi-goal conversations, 2 extra continuations | Old | 19 / 32 | 3 / 10 | 2,473 |
| Same | Simple replay | 0 / 32 | 4 / 10 | 2,944 |
| Same | 0.2.0 | 0 / 32 | 0 / 10 | 2,899 |

The sixteenth short case has no substantive message and yields an empty handoff. Run the code blocks in the linked baseline document against either checkout with both JSON files available. The tests do not score all semantics in the review notes. There is no independent holdout or demonstrated model behavior advantage.

In the 1,000-turn synthetic pressure case, 36 of 101 substantive sources fit at 3,600 bytes (3,572 bytes used). With a 900-byte limit, seven fit, including the first global restriction. An early build with repeated category tags fit 30 at the default cap. The final brief omits a redundant default label. The page API separately supports bounded inspection of all active spans. The latest 20-sample Windows subprocess run observed p95 of 121.7 ms for restoration and 110.4 ms for submission. These timings include interpreter startup and exclude the host and model. They are not throughput guarantees.

A local Codex CLI 0.180.0-alpha.5.1 check using `python evaluation/plugin_smoke.py` installed the generated plugin in a temporary home, trusted its two generated hooks in that home, and exercised six synthetic prompts, manual compaction and a continuation. One Relay block arrived at the scripted provider, including the persistent restriction, filter task and new JSON requirement, without the earlier CSV directive. The separate project-hook lifecycle probes observed two manual and two automatic compactions. Automatic usage was simulated and the attempted tool calls were blocked by the host. This is a delivery test only.

The inspector was exercised in Chromium at widths from 320 to 1,440 pixels with the disposable demo. Browser checks covered filters, search, detail views, new input, simulated compaction, session changes, reset, mobile navigation and theme switching. The Python tests cover origin, access key, project isolation, read-only inspection, installed hook paths and pagination. The package was separately installed and removed in a temporary Windows environment. No live Claude Code test has been performed.

## Earlier 0.1.0 structural checks

Forty-five standard-library tests pass. They cover ledger capture and recovery, correction and scope behavior, turn-only expiry and retry recovery, quote/code filtering, project/session isolation, installer behavior, hook parsing, and the experimental dependency guard. `compileall` also passes.

## Scoped conversational revisions

`scoped_revision_probe.py` compares the working tree with pinned pre-change commit `c98cf0232e5a88c0e1ad9f6c6f95775377c8978e` on four hand-written development cases. The candidate preserves separate `backend/` and `frontend/` package-manager rules, keeps a project default beside a directory override, removes narrower rules after a later project-wide correction, and abstains on an ambiguous compound scope. The baseline mishandles three of those four cases. The candidate pack is 122–143 UTF-8 bytes larger in the first two cases. This is a small self-comparison, not a holdout, model-behavior test, or comparison with another product. Full inputs and outputs are in `scoped_revision_probe_results.json`.

## Dependency-preserving selection

The offline probe runs the pinned `claude-jev` selector with a controlled backend across 45 generated layouts and budgets. Among 27 cases where a complete call/result pair fits, the upstream selector retained 9 pairs and produced 36 orphan results. The experimental guard retained all 27 feasible pairs, produced no orphan results, and stayed within the source-content byte budget. It explicitly left six roots unavailable or omitted when the mandatory pinned set could not be repaired.

These are selector-mechanism results on development fixtures, not agent task success. They do not show that the guard is novel: dependency closure is established work, including in Entroly. The probe verifies five upstream source blobs at commit `3eb26b8829a6780795851fbd520fcdad36086010`; it is not a full audit of that project. See `jev_dependency_probe_results.json` and `research/2026-12-16/sources.json`.

## Codex manual compaction

Codex CLI 0.177.4 emitted two paired `PreCompact`/`PostCompact` cycles and two `SessionStart(compact)` events in each of the native, pinned-baseline, and candidate arms. The provider was local and always returned `WIRE_OK`. At the compact boundary, the prior-turn identity did not match the most recent submitted-prompt identity in this fixture. The baseline restored the old turn-only English rule; the candidate restored the persistent Chinese rule and did not replay that temporary override.

The native requests in this short fixture still contained the original user prompts. Therefore this demonstrates a candidate-versus-old-baseline lifecycle difference, not a benefit over native Codex and not a change in model behavior.

## Codex automatic compaction

Each arm exercised two automatic compactions, with paired pre/post hooks and `SessionStart(compact)` each time. Synthetic usage forced the threshold; the provider returned fixed text and two tool-call attempts, which Codex blocked under the isolated host policy. Those attempts are not scored as task outcomes.

Within the same active user turn, the baseline and candidate both restore the temporary English instruction. On the following user turn, the baseline continues to restore that expired instruction and omits the persistent Chinese setting. The candidate adds an expiry notice and restores the persistent setting. At those two checkpoints the candidate added 332 more UTF-8 context bytes than the baseline (568 vs. 236; 630 vs. 298). Old relay messages and original prompts remain in host history, so the notice is countercontext rather than deletion. The short native requests also retained the original prompts, which prevents a claim of superiority to native behavior.

The detailed event and request summaries are in `codex_compact_lifecycle_results.json` and `codex_auto_compact_results.json`. Neither probe measures whether a real model obeys the restored rule, avoids a bad edit, or saves user effort.

## Native Codex Goals probe: inconclusive

`codex_native_goal_probe.py` now requires paired manual `PreCompact` and `PostCompact` hooks before labeling a compact as exercised. The recorded run did not observe those events. `thread/goal/get` returned the goal after the compact request, but that reads host goal state and cannot prove a compact occurred or that a later model request contained the goal. The result file is explicitly marked `inconclusive_no_compact_lifecycle_observed`; it is not evidence for native goal survival across compaction.

## Earlier evidence and limits

The original six-case literal-evidence comparison and one exploratory real-model smoke run remain historical pilot results. The latter was one run per arm, used an earlier context wording, and is not a benchmark. It must not be presented as evidence of a reliable user benefit. The present work also does not evaluate Claude Code live, held-out everyday tasks, competing tools end to end, tokenization/cache cost, interruption burden, or user trust.

The next candidate should address the observed gap between retaining a rule and acting in accordance with it. Evaluate it against current rule-preservation and tool-action defenses, include stale or ambiguous rules and false blocks, and use frozen holdout tasks. Do not repeat paid real-model calls automatically.

## Conservative source attribution: improvement with new counterexamples

The 36 author-written extraction cases were committed in 4c52982 before parser changes. Expectations concern active typed assignments, not all quoted source text. The fixture hash uses canonical sorted-key UTF-8 JSON so it does not depend on checkout line endings. Against 4c52982, the candidate improves exact cases from 19/36 to 36/36, false typed assignments from 14 to zero, and missed assignments from three to zero. These are development assertions, not independent holdout, action, model-compliance or user-benefit measurements. Labels were corrected to active-ledger semantics before parser implementation; the final frozen labels are in that public commit.

The implementation accepts a small direct-imperative grammar, keeps unrecognized clauses as historical quotations, separates clear independent directives, and preserves exact source spans. An atomic versioned migration rebuilds existing derived hints from their original stored sources. A forced interruption test verifies rollback while leaving raw sources and identity unchanged.

A subsequent 48-case source-boundary challenge found 18 false typed assignments in nested or malformed fence-close layouts, despite the 36/36 result. This is an author-written adversarial review, not an independent holdout. The negative result is retained in source_boundaries_before_results.json. The fence fix reduces those 18 to zero on the same 48 challenges. An additional 2,520-case fence-geometry matrix includes valid closing-fence controls: the pinned pre-fix revision has 940 false typed assignments and zero misses; the candidate has neither in that matrix. These are authored lexical properties, not natural-language policy accuracy, full CommonMark conformance, an independent holdout or model outcomes. No broad extraction guarantee or automatic-enforcement readiness is established.

## Actual Codex tool-boundary integration

A fixed harmless writer in an isolated Codex 0.177.4 thread wrote its temporary file before and after manual compaction in the allow arm. In the constant-deny arm, PreToolUse fired twice, neither file write happened, and the denial marker reached subsequent provider requests. Exec commands appeared as the normalized hook tool name Bash. The hook was registered before runtime hook discovery. This demonstrates an effective tool boundary only; it does not evaluate policy extraction, selective decisions, false blocks, model obedience or product advantage. The scripted provider makes zero paid or external model calls.

The first setup saw no tool hooks; a second setup saw hooks but native policy blocked the allow control. Both failed/inconclusive runs are retained beside the final result. Treating either failed control as successful protection would be invalid. The successful fixture uses danger-full-access only in its isolated thread with a fixed temporary-file writer.

## Local guard-model exploration did not reach inference

AdaGuard is additional prior art for user-supplied policy checks. Source modules and the public model manifest were inspected. The isolated runtime setup hit a download timeout and a second setup was cancelled before inference; no weights were downloaded. No model-quality, latency or comparative result is available. See local_guard_setup_results.json.

## Scoped action checks: candidate rejected

The offline file-effect probe uses four arms: fixed attempted actions with no added guard, full-source replay, stored Relay state, and the pinned unmodified obey hook with a static manually configured project regex. The 12 authored development cases give 7, 11, 11 and 6 correct decisions. Replay and state both falsely block explicit revocation. The no-guard arm writes all five forbidden lockfiles. There are no failed or unavailable executions.

Six later authored shell challenges reverse that apparent promise. Replay and state each get one correct decision, three false blocks and two false passes; both forbidden mutations actually create lockfiles. Quotes, comments and --prefix target changes cause false blocks; flags before the verb and aliases bypass the checker. The no-guard and static obey configurations get four and two correct decisions. These are authored counterexamples, not an independent holdout or everyday accuracy estimates.

Replay and stored state never disagree in either suite. There is no demonstrated decision-quality gain from the state layer. The checker stays evaluation-only. Full failures, comparison boundaries and reproduction are in research/2026-12-16/ACTION_GUARD_DECISION.md and both scoped_action result JSON files. This is not a compaction/model-outcome experiment or a ranking of complete products.

The separate Codex boundary rerun confirms hook cwd is the actual requested frontend/backend directory before/after manual compaction; extra transcript recovery is unnecessary. This disproves a possible integration gap. The --prefix challenge also shows that execution cwd alone cannot determine the actual mutation target.

## Native skill freshness: proposed Codex gap not reproduced

Three isolated native Codex 0.177.4 arms exercise an unchanged skill, a changed skill, and a changed skill with forced registry reload. Each observes one paired manual compact and its compact SessionStart. The initial explicit invocation delivers V1 exactly once. After compaction, the ordinary continuation contains neither exact skill-body marker. Explicit reinvocation delivers V1 for the unchanged control and V2 for both changed arms; registry reload is unnecessary in this fixture.

This does not reproduce the reported Claude stale-skill replay in Codex and does not show a benefit for another refresh adapter. The provider returns a fixed WIRE_OK summary, so these are host-request observations, not model behavior, general skill guarantees, or proof that skill meaning was lost. Claude is untested. See codex_skill_freshness_results.json and research/2026-12-16/NEXT_NATIVE_REPRODUCTION.md. The separate execution-evidence hypothesis was tested afterward; see the following section.

## Execution evidence after compaction: generic receipt adapter rejected

`codex_execution_evidence_probe.py` ran eight isolated Codex CLI 0.177.4 cases through manual or synthetic-usage automatic compaction. Every case observed one PreCompact, PostCompact, and SessionStart(compact) event and an actual local fixture check. The provider deliberately emitted faithful, omitted, or empty summaries; those modes are fault injections, not measured model behavior or prevalence. The temporary transcript retained the original receipt in every case.

Faithful summaries kept the original `PASS` receipt in the first request after compaction, including when the checked input had changed or been removed. The direct local recheck returned PASS for unchanged input, FAIL after a relevant edit, PASS after an unrelated edit, and MISSING after deletion. Omitted summaries removed the receipt from the compacted request; an empty summary left an older assistant reply visible. These observations show why retained success is historical evidence, not current verification. They do not establish that a real model would make a stale claim or repeat work.

`codex_execution_evidence_lcm_compare.py` replayed seven actual Codex hook payloads per case into `codex-lcm` pinned at `f0a3a92c4f11ae63b51989856472f24d0206321a`. In five cases, postcompact recovery hook output and the documented `lcm_pack_context` response did not contain the exact receipt; the pack response also lacked a PASS/FAIL/MISSING status word. A programmed follow-up `lcm_get_session` found the historical receipt in 8,648 UTF-8 bytes. The LCM hook output was not wired into the Codex request; a model did not select tools; raw session lookup is a forensic extra after the standard recovery path. This does not establish an LCM product failure.

The native provider path and the pinned retrieval path did not establish a user-visible advantage for a new adapter. Directly rerunning the fixture check determined current status. No model quality, task completion, setup burden, token cost, or everyday behavior was measured. Keep this as a negative candidate result and continue the research goal. Full case data and the protocol are in `research/2026-12-16/codex_execution_evidence_results.json`, `codex_execution_evidence_lcm_results.json`, and `EXECUTION_EVIDENCE_PROTOCOL.md`.

## Local model behavior screen: protocol frozen, no outcomes yet

The next screen compares native compact, current Relay, exact replay of prior user turns, and native full history on five action-level development tasks. It scores actual file changes, package-manager stub calls, test outcomes, language, stale claims, tool calls, and local inference cost. The cases and adjudication rules were frozen before downloading model weights.

Preflight pinned Codex CLI 0.177.4, Qwen3.8-27B Q4_K_M, and llama.cpp b13346's Windows CUDA pre-release asset; the machine has an RTX 5070 Ti with 16 GB GPU memory and 186.29 GiB free on the target volume. No model weights have been downloaded, no inference has run, and no behavior result exists. Setup success, speed, and context fit remain unverified. This development screen cannot establish a breakthrough. See `research/2026-12-16/LOCAL_MODEL_SCREEN_PROTOCOL.md`, the frozen fixture, and `research/2026-12-16/local_model_preflight.json`.
