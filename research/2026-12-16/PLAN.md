# Research decision record — 2026-12-16

Goal: materially reduce repeated explanations, incorrect continuation, or unwanted coding-agent actions after compaction, with little user interaction. The goal remains active. No breakthrough is established.

## Completed candidates and results

1. Source-linked recovery overlaps codex-lcm, lossless-compaction, context-mode, and other systems.
2. Scoped conversational state improved three of four hand-written package-manager correction cases (one shared control) against the prior Constraint Relay revision, but costs more context and is not a holdout or model-outcome result. See `scoped_revision_probe_results.json`.
3. A dependency guard repaired explicit call/result dependencies selected away by a pinned claude-jev revision: 0 orphaned results vs. 36/45 in generated selector fixtures, with 27/27 feasible pairs retained. This is a narrow selector invariant, overlaps dependency closure in Entroly, and does not demonstrate user benefit. See `jev_dependency_probe_results.json`.
4. Isolated Codex 0.177.4 probes observed manual and automatic compaction. Automatic expiry handling differs from the old baseline but adds 332 UTF-8 bytes at the measured follow-up points; native history still contains the source prompts. No model behavior or native advantage was measured. See both compact result files.
5. Native Codex Goals probe: inconclusive. The API accepted and returned an explicit goal, but no paired compact hooks were observed. It provides no evidence of goal survival through compaction or model-context delivery.

## Literature changes the next question

The repository landscape already includes compaction recovery, side-constraint extraction, explicit rule checks, dependency closure, and task-state receipts. Governance Decay / ConstraintRot studies compaction loss and pinning. The distinct ARCBench separates retention from compliance; Ghost in the Context proposes policy carriage and preflight. Direct inspection of obey and Tellonce adds close overlap for ordinary-language capture, source-attributed/versioned mutations and checks. This broad candidate idea is already served; these are not our runtime replications. See `RESEARCH.md` and `sources.json`.

The remaining testable hypothesis is narrower: can direct user conversation be converted into a source-attributed, scoped, revisable and expiring rule state, then checked at tool-action time with fewer mistakes and less setup than direct replay plus existing action guards? Conversation parsing, provenance, conflict resolution, abstention, false blocks, and host coverage are all potential failure points. This is a hypothesis, not a novelty claim.

## Next experiment

Before implementation, freeze cases covering direct user rules, corrections, one-turn exceptions, revocation, nested and disjoint paths, ambiguity, quoted/tool-produced instructions, and safe/unsafe candidate actions. Compare native behavior, direct active-rule replay, and scoped state plus preflight. Include the current closest action-check implementation where it can be run reproducibly. Score actual tool actions, false blocks, false passes, stale rules, context bytes, latency, and user interruptions. Keep synthetic/scripted harness results separate from real-model/user outcomes.

No paid model call is repeated automatically. Do not install a candidate into everyday Codex or Claude Code configuration. If the structured state layer cannot beat direct replay plus an action guard without more user work or harmful false blocks, record the negative result and stop presenting this as a standalone memory product.

## Evidence bar

- Reproducible same-case comparison against native behavior and the closest current implementation.
- Frozen holdout cases that were not used to write the parser or guard.
- Downstream actions and user-visible outcomes, not keyword retention or survival alone.
- False blocks, false passes, ambiguous cases, corrections, expiry, revocation, and failed runs in the denominator.
- Context/token cost, setup and interruption burden, latency, and operational limitations.
- Narrow claims that match the tested hosts, versions, models, and scenarios.

## Current source audit

Obey prompt capture skips many task prefixes, asks a model to save the rule and requests confirmation. Its action script matches configured regexes over selected fields. Tellonce already covers versioned correction acquisition and optional enforcement. Its deterministic Stop extension ships without built-in content rules; its model-backed learning and judging are separate costs. Neither source inspection nor renaming these approaches establishes a product gap.

Before adding enforcement, freeze tests for wrong scope/authority, multiple assignments, questions and revocation. Typed extraction errors must not become automatic blocks.

## New evidence and next gate

- Direct attribution grammar: 36/36 frozen development cases, versus 19/36 in 4c52982. This fixes known errors but is not a breakthrough.
- Subsequent 48-case source-boundary review: 18 false assignments remain in fence layouts. The lexical fix is now reproduced against dec501e, with zero false assignments on those 48 cases and zero false assignments/misses on the 2,520-case fence matrix. Version 3 reindexes old derived hints atomically; the negative result is retained.
- Real Codex file effects now demonstrate the tool boundary before/after manual compaction. Initial missing-hook and host-policy-blocked control runs are retained. Constant deny is an integration gate, not a product defense.
- AdaGuard inference setup did not complete. It cannot be called a failed model candidate or quality comparison.

Next experiments must join correctly scoped state to selective tool checks and compare against actual existing implementations and direct replay plus preflight. Check safe actions, unsupported shell syntax, scope aliases, revocation, and stale/ambiguous rules. Do not equate the existence of a blocking hook with a correct automatic policy. The goal remains active; no breakthrough has been established.

## Scoped guard experiment completed: reject this checker

Full-source replay and stored state each get 11/12 correct decisions in authored scope cases, with one stale-rule false block. Six subsequent shell challenges reduce each to 1/6, with three false blocks and two actual forbidden lockfile writes. The pinned obey hook ran with a manually authored static project regex; automatic learning and best-case configuration were not evaluated. No actions were unavailable or failed. See ACTION_GUARD_DECISION.md and both scoped_action result files. Keep the checker evaluation-only.

Codex hook cwd is the actual execution directory in this host. Recovering it from transcripts is unnecessary and is not a product gap. Cwd still cannot resolve npm --prefix targets.

Next candidate at the time: retained-but-stale authoritative instructions and execution evidence. The execution-evidence branch has since been tested; see the decision record below.

The first Codex skill gate has now run: all three controls observe paired compact events, and native explicit reinvocation reads the current skill file, with no need for registry reload. No stale-skill replay gap was reproduced in this fixture. Do not port a reported Claude issue into a Codex novelty claim. No refresh adapter is justified by this result. The distinct execution-evidence/repeated-work hypothesis was later tested against direct revalidation and pinned LCM retrieval; see the section below.

## Execution-evidence hypothesis tested: no adapter justified

The protocol in `EXECUTION_EVIDENCE_PROTOCOL.md` was written before the new probe. On isolated Codex CLI 0.177.4, all eight scripted cases observed exactly one `PreCompact`, `PostCompact`, and `SessionStart(compact)` event, plus a real offline fixture check. This verifies the host lifecycle and local command effects only.

With deliberately faithful summaries, the old hash/PASS receipt reached the next request in all four file-state cases, including after relevant mutation and deletion. A direct current check returned PASS, FAIL, PASS, and MISSING for unchanged, relevant-change, unrelated-change, and removed input. The stale historical receipt is therefore not itself current proof. With deliberately omitted summaries, the receipt was absent; the empty-output case retained an older assistant response. These are controlled summary fault injections, not model outputs or estimates of native summary quality. The local transcript retained the source receipt in every case.

The pinned `codex-lcm` diagnostic ingested seven actual host hook payloads per case. Across five cases, recovery hook output and the documented `lcm_pack_context` result did not contain the exact receipt; the pack result also lacked an explicit PASS/FAIL/MISSING status word. A scripted follow-up `lcm_get_session` did find the source receipt in an 8,648-byte response. This is a best-case retrieval diagnostic: the LCM hooks were replayed outside the Codex request, a model did not choose the tool, and `lcm_get_session` is an extra forensic lookup after the documented pack path. It does not show LCM product failure.

No product adapter was implemented. Direct revalidation already supplies current truth in this fixture; the source remains retrievable through the transcript/LCM raw-session path. There is no demonstrated reduction in model mistakes, duplicate work, latency, user interruption, or user effort. The generic execution-receipt candidate is rejected for now. See `codex_execution_evidence_results.json`, `codex_execution_evidence_lcm_results.json`, and `evaluation/RESULTS.md`.

## New evidence changes the next candidate

Recent compaction work makes broad claims about lost constraints or benchmark gaps untenable. `Benchmarks Are Surprisingly Compaction-Friendly` analyzes real SWE-chat sessions and reports that work-process and forbidden-action instructions were dropped about six times more often than build specifications. Compact-Bench already includes repeated compaction, instruction revisions, scope changes, and task-state recovery; CompAct-Bench includes multi-turn coding and reports compaction-specific state distortions and redundant execution. These papers motivate which failures to test; their reported results are not replications or proof of a missing product.

Next, assess the narrower user experience claim: can automatic, source-attributed recovery of user-authored constraints reduce repeated explanations or wrong continuation across changing instructions, at acceptable context and setup cost, compared with native recovery, direct verbatim replay, and the standard current LCM recovery path? Freeze cases before changing the adapter; include revocation, one-turn exceptions, scope changes, and behavior outcomes. The SWE-chat full transcript release is gated, so do not download it or infer sample-level results without authorized access. No local inference model is installed; the host has a 16 GB RTX 5070 Ti, so a bounded local-model screen may be feasible, but it cannot stand in for frontier-model evidence. The research goal stays active.
