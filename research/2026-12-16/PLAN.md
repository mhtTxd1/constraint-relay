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
