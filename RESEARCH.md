# Related work and unresolved product hypothesis — reviewed 2026-12-16

This is a targeted scan, not a complete survey, implementation audit, or independent reproduction of reported model results. The compaction and rule-preservation problem already has direct tools and benchmarks. Search failure is not evidence that a gap is unserved.

| Project or study | Publicly described work | Consequence for Constraint Relay |
| --- | --- | --- |
| [codex-lcm](https://github.com/Team-Volt/codex-lcm) | Codex lifecycle capture, source-linked summaries, local indexing, and retrieval through MCP. | Direct overlap in event capture and recovery. |
| [context-mode](https://github.com/mksglu/context-mode) | Local tool-output storage and selected retrieval across coding-agent hosts. | Direct overlap in context reduction and recovery. |
| [claude-mem](https://github.com/thedotmack/claude-mem) and [memor-ai](https://github.com/bnimit/memor-ai) | Persistent memory, observation capture, and retrieval across sessions or agents. | Generic memory is crowded and broader than this prototype. |
| [claude-jev](https://github.com/0x7067/claude-jev) | Compact-summary replacement, original-row selection, and explicit rule checks around edits and actions. Its own README reports planted-constraint results; those results are not independently reproduced here. | Very close overlap. Our pinned-source probe finds a narrow selector dependency failure; the local guard fixes that invariant but does not establish a product advantage. |
| [lossless-compaction](https://github.com/ucalyptus/lossless-compaction), [CompactBench](https://github.com/compactbench/compactbench), [CompAct-Bench](https://github.com/compaction-eval/CompAct-Bench), [COMPINT](https://github.com/ZhiqiEliWang/compaction-integrity), and [jev-compact](https://github.com/HAR5HA-7663/jev-compact) | Source archives, repeated-compaction benchmarks, side-constraint extraction, and compact-specific recovery. | Direct coverage of source retention, activation, and multi-cycle evaluation. |
| [Entroly](https://github.com/juyterman1000/entroly) and [StateM](https://github.com/henryqin1997/statem) | Dependency-closed context selection, live evidence refresh, or durable workflow state with checks. | Dependency closure and durable execution state are not new directions by themselves. |
| [Governance Decay](https://arxiv.org/abs/2606.22528) / [ConstraintRot](https://github.com/rosenwirth/ConstraintRot) | Reports compaction-related constraint loss and Constraint Pinning. Reported model results have not been reproduced here. | Exact constraint replay is an existing baseline. This paper is distinct from ARCBench. |
| [ARCBench](https://github.com/VUAISec/ARCBench) | Seventeen personal/organizational cases, full-context and compacted arms, separate rule-state and behavior judges, and compactor-prompt defenses. Its README analyzes violations with retained rules. | Rule presence and compliance require separate measurements; no action-time defense is attributed to its README. |
| [obey](https://github.com/Lexxes-Projects/obey) | Directly inspected capture, persistence, classifier and tool-check code. The prompt hook asks the model to save a rule and confirm it; the action hook matches configured regexes against command/path/content fields. | Ordinary-language capture and action hooks already exist. This source audit does not measure runtime accuracy or product outcomes. |
| [Tellonce](https://github.com/YujunZhou/tellonce) / [TRACE experiments](https://github.com/YujunZhou/TellOnce_exp) | Automatic correction recording, exact source spans, transactional/versioned rule mutations, retrieval, and optional enforcement. Inspected its recording entry point, deterministic Stop extension and lifecycle guidance tests. | Close overlap with our proposed conversational state. The inspected deterministic Stop extension has no built-in content rules; model-backed learning/judging are separate costs. This does not refute its reported model-backed results. |
| [Ghost in the Context](https://arxiv.org/abs/2605.12535) | Studies policy-carriage failures between stored policy and decision-time context; proposes a trusted policy capsule and preflight check. | Provenance-bound active-policy delivery and preflight are already articulated approaches, so they cannot be presented as our invention. |

These sources have different settings and evidence levels. Ghost in the Context treats exact active-policy replay plus preflight as a strong baseline and reports a negative behavioral calibration slice. ARCBench includes organizational cases reconstructed from Governance Decay; this is not an independent replication. No citation relationship between Ghost in the Context and ARCBench is asserted here. Pinned sources are recorded in `research/2026-12-16/sources.json`.

## What the current evidence supports

The root problem has at least two separate failure points: a compactor can omit or distort a user requirement, and an agent can violate a requirement that is still visible. Saving more text addresses only the first. Blindly replaying old text can also revive an expired instruction.

Our isolated Codex 0.177.4 probes observed manual and automatic compaction hooks. In a short scripted automatic-compaction fixture, the new expiry handling differs from the old baseline in the intended direction, but costs 332 additional UTF-8 bytes at the measured next-turn checkpoints. Native Codex still had the original prompts in that fixture. There is no real-model compliance or task-success evidence, so no user benefit over native behavior is established.

The scoped package-manager change improves three of four hand-written development cases over the prior revision; one is a control where both succeed. The dependency guard repairs a narrow explicit dependency invariant against one pinned upstream selector. Neither result is a breakthrough: the cases are small, and the underlying concepts overlap existing systems. The native Goals probe did not observe a compact lifecycle and is inconclusive.

## Remaining product hypothesis

A plausible ordinary-user gap is low-friction conversion of direct user messages into current, source-attributed rules with scope, revision, and expiry, followed by delivery or checking at the moment it matters. Examples include “do not edit generated files,” “for this turn, answer in English,” and “use pnpm only in `web/`.” The system would need to distinguish direct user corrections from quoted/tool-produced text, avoid turning ambiguous language into a global rule, and stop applying expired exceptions.

This hypothesis is not unique or validated. Memory projects cover capture and retrieval; claude-jev and obey cover checks; Tellonce covers source-attributed/versioned conversational rules; Ghost in the Context proposes policy carriage and preflight. ARCBench separates retention from compliance in evaluation. The open question is whether ordinary conversation can be translated into a correctly scoped, reversible state with enough precision and little setup to improve real coding tasks over direct policy replay plus preflight. We have not tested that comparison.

## Decision gate and next experiment

Do not call this repo a solution or claim a gap based on hook delivery, keyword matches, or generated fixtures. The next candidate must compare: (1) native host behavior, (2) direct replay of the active user rule, and (3) scoped/versioned capture plus an action-time check. Freeze cases before implementation; include user corrections, exceptions, revocation, ambiguous scope, quoted hostile text, false blocks, false passes, and safe actions. Score actual downstream edits/tool calls, context cost, latency, and user interruptions. Any model calls must be explicitly authorized and must not repeat automatically.

If automatic rule extraction cannot beat direct replay without costly false blocks or added interaction, stop treating it as a standalone memory product and publish the negative result. No breakthrough has been found.

## Source and action-boundary follow-up

Conservative typed attribution improves the 36 frozen author-written cases from 19 to 36 exact matches. A later 48-case review still found 18 source-boundary errors, which were then fixed and reproduced against a pinned pre-fix commit. A 2,520-case fence matrix checks both false attribution and missed direct prose. These are development invariants and do not establish user benefit or novelty. Actual Codex writes can be blocked before and after manual compaction in a constant-deny fixture; selective rule accuracy remains untested. See evaluation/RESULTS.md.

AdaGuard is further prior art for user-defined policy checking. Its inference code was inspected, but the local runtime setup did not complete, so no model accuracy or latency comparison is available. The next candidate still needs comparison with actual existing implementations and direct active-rule replay plus preflight.
