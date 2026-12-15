# Related work and the product gap — reviewed 2026-12-15

This review checks public project descriptions and repository material. It is not a code audit, complete survey, or comparative benchmark. There is already substantial work on context compression, durable agent memory, and retaining constraints through compaction. Constraint Relay must not be presented as the first solution to context loss.

| Project | Publicly described work | Relationship to Constraint Relay |
| --- | --- | --- |
| [codex-lcm](https://github.com/Team-Volt/codex-lcm) | Codex local memory with sanitized event capture, append-only source events, SQLite search, summaries, retrieval, and compaction recovery. | Direct Codex overlap. It already covers local capture and recovery. Constraint Relay's narrower session-level source excerpts have no demonstrated advantage. |
| [context-mode](https://github.com/mksglu/context-mode) | Local context-management hooks and tools that keep large tool outputs outside the context window and restore relevant material. Its public support matrix includes Codex and Claude Code compact-session hooks. | Direct lifecycle overlap, with a different emphasis on tool-output overload. |
| [claude-mem](https://github.com/thedotmack/claude-mem) | Claude Code plugin that records tool activity, summarizes observations, and injects relevant context in later sessions. | Broader, model-assisted persistent memory; not a like-for-like comparison. |
| [memor-ai](https://github.com/bnimit/memor-ai) | Local shared memory for coding agents, automatic prompt-time retrieval, optional compression/proxy, and background indexing. | Direct overlap in automatic local context delivery, with broader cross-session memory. |
| [claude-jev](https://github.com/0x7067/claude-jev) | Claude Code hooks and compaction logic designed to preserve session intent and constraints, including constraint-focused extraction and context restoration. | Very close conceptual overlap. It makes a stronger compaction-specific claim than this prototype; a measured head-to-head is needed before claiming a gap. |
| [CompAct-Bench](https://github.com/AgentMediA/CompAct-Bench) | Benchmark for context-compaction systems, including long-horizon agent tasks and task-success evaluation. | Shows that evaluation of compaction is already an active research direction. Our six literal-evidence cases are far smaller and are not a substitute. |
| [compaction-integrity](https://github.com/ZhiqiEliWang/compaction-integrity) | Repository for testing preservation and consistency across agent context compaction. | Directly overlaps with the integrity/testing aspect. Verify its current status and results before any comparison claim. |
| [jev-compactor](https://github.com/Claude-Jev/jev-compactor) | Compacting and memory approaches for coding-agent sessions, with public benchmark material. | Further evidence that compaction-specific products and benchmarks already exist. |

## Root cause and product hypothesis

The root cause is not simply “the model forgets.” The runtime replaces a large conversation with a smaller representation under a token budget. A summary optimizes broad continuity, while users often need a few exact, scoped constraints to survive: a protected path, an explicit correction, a command, or a limit on an action. A second issue is that the model receives those constraints as text, so delivery alone cannot guarantee compliance.

This suggests a layered system: preserve the user's source and scope outside the lossy summary; restore only the relevant constraints at the host's recovery point; and, for constraints that can be expressed safely as checks, validate consequential actions before execution. The last layer must be narrow and explainable: a heuristic rule should not silently block arbitrary work.

Constraint Relay currently implements only the first transport layer. It records prompts and restores excerpts. It does not compare the host's compacted summary against saved constraints, verify omitted constraints on compact, or enforce them at the tool boundary. It therefore does not yet satisfy the user's goal of a seamless fix that reliably prevents mistakes.

## Is there still room?

Possibly, but the candidate difference is unproven. A useful result would need to show that strict session/project scope, source-linked recovery, no model call in the runtime, and low interaction cost outperform native recovery and existing tools on ordinary coding tasks. The first benchmark should compare native Codex, codex-lcm, context-mode, claude-jev, and Constraint Relay on the same pre-registered cases, with multiple real compaction cycles, stale-constraint checks, tool-action outcomes, and token overhead.

The current synthetic run suggests only that retaining source excerpts makes evidence strings available after the summary and latest messages omit them. It does not show that users make fewer mistakes, that the model obeys the text, or that the design beats existing tools. If the paired test shows no measurable advantage, the right outcome is to contribute an evaluation or a small feature upstream rather than maintain another memory product.

## Sources

- https://github.com/Team-Volt/codex-lcm
- https://github.com/mksglu/context-mode
- https://github.com/thedotmack/claude-mem
- https://github.com/bnimit/memor-ai
- https://github.com/0x7067/claude-jev
- https://github.com/AgentMediA/CompAct-Bench
- https://github.com/ZhiqiEliWang/compaction-integrity
- https://github.com/Claude-Jev/jev-compactor
