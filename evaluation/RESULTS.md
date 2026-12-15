# Evaluation results — 2026-12-16

The evidence below separates storage, selector behavior, host hook delivery, and model outcomes. No current result establishes improved real task completion or a breakthrough. All new host probes use an isolated temporary project, an isolated `CODEX_HOME`, and a loopback scripted Responses provider; they make no paid or external model calls.

## Structural checks

Forty standard-library tests pass. They cover ledger capture and recovery, correction and scope behavior, turn-only expiry and retry recovery, quote/code filtering, project/session isolation, installer behavior, hook parsing, and the experimental dependency guard. `compileall` also passes.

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
