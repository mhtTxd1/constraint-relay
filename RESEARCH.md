# Related work and the product gap — reviewed 2026-12-15

This is a targeted scan of public project descriptions and papers, not a complete survey or code audit. There is no basis for claiming that compaction-induced constraint loss is an unserved problem.

| Project | Publicly described work | Relationship to Constraint Relay |
| --- | --- | --- |
| [codex-lcm](https://github.com/Team-Volt/codex-lcm) | Codex lifecycle hooks capture prompts, tools, compaction, and stop events into an append-only sanitized log; it builds a SQLite index, source-linked summaries, and exposes retrieval through MCP. The repository was pushed on 2026-12-15. | Direct Codex overlap in source capture, compaction recovery, and retrieval. This is already broader than this prototype. |
| [context-mode](https://github.com/mksglu/context-mode) | Local hooks and tools keep large tool outputs outside the context window and retrieve selected material; its README covers Codex/Claude Code resume-after-compaction and publishes its own compression measurements. | Overlaps in lifecycle recovery, with a focus on tool-output overload and reducing context bytes. |
| [claude-mem](https://github.com/thedotmack/claude-mem) | Claude Code plugin that captures tool activity, summarizes observations, and injects relevant context in later sessions. | Broader model-assisted persistent memory, rather than user-prompt-only session recovery. |
| [memor-ai](https://github.com/bnimit/memor-ai) | Local shared memory across coding agents, prompt-time retrieval, optional proxy/compression, and indexing. | Direct overlap in automatic local context delivery, with broader cross-session memory. |
| [claude-jev](https://github.com/0x7067/claude-jev) | Claude Code hooks replace the built-in compact summary with selected original rows, restore intent, and check edits/tool actions against explicit rules. Its README reports 100% planted-constraint survival across 56 recorded conversations on its own evaluation. | Very close conceptual overlap and a broader enforcement approach. The figure is project-reported, not an independent head-to-head result. |
| [lossless-compaction](https://github.com/ucalyptus/lossless-compaction) | Stores the complete conversation in a queryable archive and seeds compacted state with extracted goals, constraints, and decisions. It explicitly warns that archive retrieval is not automatic when an agent does not know what to query. | Directly overlaps with source retention plus automatic activation; the project's stated distinction between storage and activation is relevant to our design. Its reported metrics are repository-reported, not independently verified here. |
| [CompactBench](https://github.com/compactbench/compactbench) | Multi-cycle benchmark repeatedly compacts adversarial conversations and scores the compaction artifact for buried constraints, decision overrides, scope, and provenance. | Direct benchmark overlap; our six short cases do not test multi-cycle drift. |
| [CompAct-Bench](https://github.com/compaction-eval/CompAct-Bench) | ICLR 2026 benchmark for working-context compaction in long-horizon agent tasks, with downstream task completion and analysis of constraint/goal distortion. | Direct research overlap; our literal-evidence check is much narrower. |
| [Lost in Compaction / COMPINT](https://github.com/ZhiqiEliWang/compaction-integrity) | Study and benchmark of side-constraint loss under compaction, with 15 hand-written constraint probes, real GitHub issue constraints, an SC-aware extractor, and a live tool-using-agent inbox. | Direct overlap with both the integrity question and a constraint-preservation intervention. |
| [jev-compact](https://github.com/HAR5HA-7663/jev-compact) | Compact-specific Claude Code hooks that retain selected context rows and remove less useful history. | Another existing compaction-specific implementation. |

## Root cause and possible product gap

The failure is not just “the model forgets.” A runtime replaces a large conversation with a smaller representation under a token budget. Summaries optimize broad continuity, while users often depend on a few exact, scoped constraints: a protected path, a correction, an exact command, or a restriction on an action. A second failure point is compliance: delivering a rule as text does not ensure the model follows it.

The systems landscape already includes durable memory, source-row recovery, compact hooks, constraint-focused rules, multi-cycle benchmarks, and action checks. A possible remaining product gap is a host-neutral, user-controlled layer that binds high-impact constraints to provenance and scope, detects when a compaction drops or contradicts them, and checks consequential actions before they happen. That gap is a hypothesis only; the cited projects have not been compared locally, and this pilot does not implement the detection or action-checking layers.

Constraint Relay currently stores future user prompts and restores heuristic excerpts. It does not compare a compacted summary against the ledger, guarantee capture before every host compaction, or enforce rules at the tool boundary. It is therefore an integration prototype, not a complete fix for the user's pain.

## Go/no-go

Do not invest in a standalone memory product merely because a local hook can restore text. First compare native Codex, codex-lcm, context-mode, and a constraint-focused system such as claude-jev on the same pre-registered cases. Include repeated real compactions, user corrections, stale rules, action outcomes, token overhead, and interaction burden. If this system does not measurably reduce constraint loss or consequential errors, contribute a test or feature upstream instead of maintaining a redundant memory layer.

## Sources

- https://github.com/Team-Volt/codex-lcm
- https://github.com/mksglu/context-mode
- https://github.com/thedotmack/claude-mem
- https://github.com/bnimit/memor-ai
- https://github.com/0x7067/claude-jev
- https://github.com/ucalyptus/lossless-compaction
- https://github.com/compactbench/compactbench
- https://github.com/compaction-eval/CompAct-Bench
- https://github.com/ZhiqiEliWang/compaction-integrity
- https://github.com/HAR5HA-7663/jev-compact
