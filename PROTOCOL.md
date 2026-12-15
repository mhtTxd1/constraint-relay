# Constraint Relay pilot protocol — 2026-12-15

Product target: reduce repeated user explanations after coding-agent compaction or resume, with minimal interaction. This pilot tests source capture and context delivery, not reliable task completion.

## Design

Capture only future user prompts from the project hook. Keep sanitized source in a local project/agent/session-scoped SQLite ledger. Derive rebuildable excerpts; preserve provenance and chronology. Recognize only a small set of explicit assignments (package manager and reply language). Package-manager assignments use conservative simple relative directory scopes; disjoint scopes coexist, a broader later scope supersedes narrower earlier scopes, and unparsed scope wording remains source evidence without a structured assignment. A turn-only language override expires on the next user prompt and does not delete the persistent value. Ambiguous questions and conditionals must not overwrite an assignment. Exclude quoted/pasted/code content except for a fenced command explicitly requested by surrounding user prose.

Codex 0.177.4 wiring showed duplicate history when both UserPromptSubmit and SessionStart injected the same pack. UserPromptSubmit therefore captures only. SessionStart injects on resume or compact. Isolated loopback probes have now observed manual and automatic `PreCompact`/`PostCompact` and `SessionStart(compact)` events. They establish hook delivery, not model compliance or task success. The native Goals probe did not observe paired compact hooks and is inconclusive.

The restored text is historical evidence. Current user text and host instructions take precedence. Do not claim broad semantic resolution, task progress verification, action enforcement, secure erasure, zero token cost, or universal secret redaction.

## Fixed cases and comparison arms

Six synthetic cases cover: a protected path, package-manager correction plus no-deploy limit, turn-only language override, quoted-text contamination, exact fenced test command, and no fabricated test completion.

A. Summary only plus the latest prompt.
B. Same summary and latest prompt plus the two most recent old user messages.
C. Same summary and latest prompt plus Constraint Relay excerpts.
D. Same summary and latest prompt plus the complete synthetic user history (upper-bound context reference).

The first deterministic metric is literal evidence presence and UTF-8 bytes. It is not model accuracy. One exploratory model smoke run was made once per arm; no user study or statistical claim follows from it. Do not repeat real-model calls automatically.

## Structural checks

Test source-span fidelity, explicit corrections and expiry, ambiguity handling, session/project/agent isolation, code/quote/pasted-output filtering, known-secret patterns, UTF-8 bounds and omission reporting, malformed hook input, locked DB fail-open, concurrent writes and initialization, restart recovery, logical deletion, and installer merge/idempotency/uninstall preservation.

Separately run the real Codex executable with an isolated CODEX_HOME, temporary project, and local scripted Responses API server. Assert that resume and compact requests deliver the expected bounded pack, and distinguish old-baseline behavior from native behavior. Claude payload tests do not establish Claude host compatibility.

Measure hook process latency including interpreter startup and context bytes. Do not call this zero cost. No action-blocking behavior is in scope for this pilot.

## Decision gate

No breakthrough is established. Continue only with candidates that can be tested for downstream actions, not literal retention alone. Compare against native behavior and current compaction/rule-enforcement systems on frozen cases, including overlapping constraints, corrections, expiry, ambiguity, false blocks, false passes, tool outcomes, context bytes, and interaction burden. Do not treat source-level selector fixes or small development cases as product differentiation. Do not repeat paid real-model calls automatically.
