# Constraint Relay

**A local prototype for restoring user constraints after a coding-agent session resumes or compacts.** It captures submitted prompts, keeps source-linked excerpts in SQLite, and returns them to the host when a session resumes.

This is an early alpha, not a proven user-facing fix. Isolated Codex CLI 0.177.4 probes now exercise both manual and automatic compaction using a loopback scripted provider. They verify hook delivery only; they do not show that a model follows restored instructions or completes work better. Claude Code has not been run live.

## Why try this

Conversation summaries are lossy. A summary may retain the general task while dropping a protected file, a correction, an exact command, or a limit on what the agent may do. Constraint Relay stores the sanitized user source as it arrives and rebuilds excerpts from that source instead of repeatedly summarizing summaries.

It uses two host events:

1. UserPromptSubmit stores a new user prompt without adding memory to the ordinary turn.
2. SessionStart restores a bounded pack only for resume or compact.

The Codex probe showed that injecting on both events duplicates the same history in the resumed model request. The single restore point avoids that extra copy.

## What the prototype handles

- Local storage scoped to the exact project path, agent, and session.
- Chronological excerpts that preserve the original wording and source turn.
- Explicit corrections for package manager (npm, pnpm, yarn, bun) and reply language (Chinese or English). Simple relative directory scopes such as backend/ remain separate; ambiguous scope wording stays as quoted evidence instead of becoming a global assignment.
- Reply-language overrides marked “this turn only”, which expire at the next user prompt.
- A fenced test command when nearby user prose clearly asks to run that command.
- Recognized quoted text, code fences and labeled pasted output excluded from typed preference extraction.
- A bounded UTF-8 context pack with an explicit partial-coverage notice.

All other extraction is heuristic. Current user messages and the host instruction hierarchy take precedence over historical excerpts. The prototype does not enforce that the model obeys a restored constraint.

## Install

Python 3.10 or newer is required. Runtime dependencies are from the standard library.

    python -m pip install .
    constraint-relay install --agent codex --project /path/to/your/project

For Claude Code, pass --agent claude. The installer edits only the project-local hook configuration, preserves unrelated hooks, and writes a one-time backup before modifying an existing file. --dry-run prints the proposed config without applying it.

Codex may require you to review and trust command hooks in its native hook UI. Constraint Relay does not bypass that review. Run install again after moving or reinstalling the package so the hook command points to the current Python package.

Remove project hooks with:

    constraint-relay uninstall --agent codex --project /path/to/your/project

Uninstalling leaves the ledger in place. The forget command logically removes one project/agent/session record; it does not claim secure erasure from SQLite files, backups, or filesystem snapshots.

Set a custom storage location with constraint-relay --home PATH install ... .

## Data and privacy

Prompts are stored in a local SQLite database. Known token and key patterns are redacted before storage, but detection is incomplete. Review your prompts for sensitive data before enabling capture. Constraint Relay itself makes no model calls and sends no data to a Constraint Relay service.

Windows uses %LOCALAPPDATA%/ConstraintRelay by default. macOS and Linux use XDG_STATE_HOME or ~/.local/state/constraint-relay. Worktrees at different resolved paths are isolated. Existing conversation history is never imported automatically.

The recall, status, pack, and forget commands require an explicit project, agent, and session. Hook errors fail open so the agent can continue without restored context.

## Limits

- This is a source-recovery prototype, not general semantic memory.
- It captures user prompts only. It does not read tool output or project files and cannot verify task progress.
- Secret redaction is a limited pattern list, not a complete secret scanner.
- Restored context consumes tokens. In six short synthetic cases the pack averaged 326 UTF-8 bytes and the complete histories averaged 214 bytes, so framing cost more than raw history for these short examples.
- The six-case evidence check measures literal text presence, not answer quality.
- The one-run real-model smoke test is exploratory and not a benchmark.
- Codex CLI 0.177.4 manual and automatic compact hooks were exercised with a local scripted provider. In a short synthetic conversation, the candidate expired a turn-only instruction on the next user turn while the old baseline kept replaying it; the candidate added 332 more UTF-8 context bytes at that point. Native Codex still had the original user prompts in these requests, so this does not establish an advantage over native behavior or improved model actions. See evaluation/RESULTS.md.
- A separate native Goals probe did not observe paired PreCompact/PostCompact events. Its goal-state read is not evidence of goal survival through compaction or delivery to a model.
- Directly overlapping tools and benchmarks already exist, including local Codex memory, constraint-aware Claude hooks, and multi-cycle compaction evaluations. See RESEARCH.md; no unique market gap or advantage has been established. The scoped assignment behavior added in the 2026-12-16 research is a correctness improvement to this prototype, not a breakthrough claim.

## Verify

Run the standard-library test suite:

    python -m unittest discover -s tests -v

The optional Codex wiring probe starts a scripted Responses API server on loopback, then creates a temporary Git project and isolated CODEX_HOME. It checks that a synthetic saved marker reaches the resumed model request once. It uses Codex's hook-trust bypass only for that throwaway project. Set CODEX_BIN to the Codex CLI executable path before running it. This probe verifies delivery, not model compliance.

See evaluation/RESULTS.md for the measured results, PROTOCOL.md for the evaluation plan, and RESEARCH.md for related projects.

Host references: [Codex hooks](https://developers.openai.com/codex/hooks) and [Claude Code hooks](https://code.claude.com/docs/en/hooks).

Recent source-attribution checks and a real Codex tool-boundary fixture are documented in evaluation/RESULTS.md. These fix known prototype defects; they do not establish a breakthrough or better real task completion. Structured hints support a small explicit imperative grammar. Unrecognized text remains a historical quotation and must not be treated as an automatically enforceable policy.

The subsequent scoped-action experiment rejected an evaluation-only regex guard: stored state tied direct source replay, and shell counterexamples produced both false blocks and actual forbidden writes. No automatic action guard is installed by this package. Explicit revocation wording is also a known limit: it currently remains a quotation rather than clearing an older typed package-manager hint. See research/2026-12-16/ACTION_GUARD_DECISION.md for the full negative result and reproduction.
