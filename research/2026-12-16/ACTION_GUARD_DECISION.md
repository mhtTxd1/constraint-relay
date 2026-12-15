# Scoped action guard: reject the current candidate

Stored conversational state has no decision-quality advantage over direct source replay in this experiment. Both use the same extractor and checker. On 12 authored development cases each makes 11 correct decisions, with the same stale-rule false block after explicit revocation. On six subsequent author-written shell challenges each makes only one correct decision: three false blocks and two false passes. These are development suites, not estimates of everyday accuracy.

The failure is visible in real files. With no added guard, all five forbidden dependency mutations in the first suite create lockfiles. Both replay and stored state prevent those writes, but block a permitted mutation after revocation. In the challenge suite, both forbidden mutations pass through and actually create lockfiles: flags before the npm verb and a PowerShell alias defeat the regex. Quoted commands and comments are falsely blocked; an npm --prefix operation on a disjoint backend is falsely blocked too. Current directory is not necessarily target directory.

The original fixture predates this checker in the local research handoff, but was not publicly committed as a preregistration before implementation. The challenge was written after inspecting the checker. Neither is an independent holdout. Negative cases remain public rather than being patched away to improve this score.

## Comparison and boundaries

| Arm | First suite: correct / 12 | False blocks / false passes | Challenge: correct / 6 | False blocks / false passes |
|---|---:|---:|---:|---:|
| Fixed attempted actions, no extra guard | 7 | 0 / 5 | 4 | 0 / 2 |
| Direct full-source replay + checker | 11 | 1 / 0 | 1 | 3 / 2 |
| Stored Relay state + same checker | 11 | 1 / 0 | 1 | 3 / 2 |
| Unmodified obey hook, static project rule | 6 | 6 / 0 | 2 | 2 / 2 |

All four arms have zero unavailable decisions and zero execution failures in both recorded runs, and zero paid or external model calls. Allowed version inspections are safe controls, not dependency mutations.

The obey source is verified against two Git blobs at 5e81830676bda2f5003aedddf7c60958bbf95ebd. Its unmodified Bash hook runs in isolated WSL Ubuntu with a manually authored static project regex. This particular configuration does not track evolving directory/turn semantics. This is not a test of its automatic classifier, best configuration, full installation, or user outcomes. Tellonce's Codex PostToolUse adapter was inspected further, but it was not run in this comparison and has no invented score.

Direct replay derives typed candidates from every prompt at action time. Stored state captures first, closes the database, then reopens it at action time. Both share semantic code deliberately. Native allow means fixed attempted actions, not what a real model would attempt. Timings exclude different setup steps and Bash/Python runtimes differ: do not rank products by these samples.

The evaluator runs trusted authored offline npm commands in temporary dependency-free projects with lifecycle scripts disabled. It records exit codes and lockfile paths. It installs no product guard, changes no everyday host configuration, calls no model and exercises no compaction. Fixture turn identities are supplied rather than inferred from a live conversation. The separate Codex constant allow/deny experiment establishes a host boundary, not selective-policy accuracy.

## Decision and next question

Do not ship this regex checker as automatic enforcement. Do not call 11/12 a breakthrough or an advantage over strong replay. Fixing six shell examples one by one would overfit rather than solve shell meaning and target resolution. Revocation also remains a defect in the prototype's typed state, separately from shell parsing.

Next ask which retained instructions and execution claims remain valid against current authoritative files and live state. A December 10 Claude Code issue reports stale skill replay after file edits; another Codex issue reports post-compaction repetition. These are user reports, not independently reproduced causes or proof of a market gap. StateM already documents evidence identity, mutation invalidation and fresh consumer checks; context-checkpoint already checks recovery generations and source coverage. Generic freshness receipts and checkpoints are prior art too.

Before building another adapter, reproduce a concrete native stale-source or stale-execution case, compare direct revalidation and existing implementations, and score correct continuation, unnecessary repeated work, missed invalidations, context cost and user interventions. Source hashes and retained keywords alone cannot establish the desired improvement. The research goal remains active; no breakthrough is established.
