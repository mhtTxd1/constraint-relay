# Constraint Relay pilot protocol — 2026-12-15

Product target: reduce repeated user explanations after coding-agent compaction or resume, with minimal interaction. This pilot tests source capture and context delivery, not reliable task completion.

## Design

Capture only future user prompts from the project hook. Keep sanitized source in a local project/agent/session-scoped SQLite ledger. Derive rebuildable excerpts; preserve provenance and chronology. Recognize only a small set of explicit assignments (package manager and reply language). A turn-only language override expires on the next user prompt and does not delete the persistent value. Ambiguous questions and conditionals must not overwrite an assignment. Exclude quoted/pasted/code content except for a fenced command explicitly requested by surrounding user prose.

Codex 0.177.4 wiring showed duplicate history when both UserPromptSubmit and SessionStart injected the same pack. UserPromptSubmit therefore captures only. SessionStart injects on resume or compact. Resume was live-tested; compact was not.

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

Separately run the real Codex executable with an isolated CODEX_HOME, temporary project, and local scripted Responses API server. Assert that the resume request contains one restored pack. This verifies delivery only. Claude payload tests do not establish Claude host compatibility.

Measure hook process latency including interpreter startup and context bytes. Do not call this zero cost. No action-blocking behavior is in scope for this pilot.

## Decision gate

Keep investing only if paired tests across multiple actual compact/resume cycles show fewer lost user constraints than native behavior and at least one existing tool, without a material rise in stale-context or mistaken-action rates. Compare against native Codex, codex-lcm, context-mode, and claude-jev before claiming product differentiation. If no measurable gain appears, publish the benchmark findings and stop maintaining a redundant memory layer.
