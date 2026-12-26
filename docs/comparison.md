# When is Constraint Relay worth adding?

[简体中文](comparison.zh-CN.md) · [Setup](guide.md) · [Evidence and limits](review.md)

If your agent already carries the right instructions through compaction, skip the extra hooks. Relay is useful when requirements change mid-session and you want to check **which instruction replaced which, who said it, and what fits in the next handoff**.

For a short task, recent turns alone can be enough. In [24 synthetic short tasks](../evaluation/blind08/results.md#tasks) a recent window tied Relay and used fewer bytes. On new longer histories the default retained seven more final settings across 120 fields than the recent window, but also kept four more old settings. [See the trade-offs](review.md#release-08).

## Choose by task

| What you need | Where to start |
| --- | --- |
| Catch an omitted instruction without a reminder every turn | Use Relay to [compare two handoffs from your session](guide.md#memory) or [look up the original turn](guide.md#lookback) when needed. Both selection and lookup run locally. |
| Continue a straightforward session | [Codex’s native compaction prompt](https://github.com/openai/codex/blob/main/codex-rs/prompts/templates/compact/prompt.md) already asks for constraints and preferences. Try it first. |
| Keep a rule across tasks | Put stable project conventions, such as the test command, in [AGENTS.md](https://github.com/openai/codex/blob/main/docs/agents_md.md). Keep one-off exceptions scoped to the conversation. |
| Recover exchanges and verify citations | [Claude Recall](https://github.com/bledden/claude-recall-plugin) offers local history search and post-compaction recovery. |
| Limit tool output and restore session snapshots | [Context Mode](https://github.com/mksglu/context-mode) indexes output locally for later retrieval. |
| Reuse corrections as preferences | [TellOnce](https://github.com/YujunZhou/tellonce) learns and retrieves rules. Review its model-backed recording settings before enabling it. |
| Look up earlier work or tool results | [Codex LCM](https://github.com/Team-Volt/codex-lcm) indexes session history locally and exposes search and retrieval through MCP. |
| Move unfinished work to a fresh task | [LLeung49/codex-handoff](https://github.com/LLeung49/codex-handoff) helps you prepare a handoff document and review it in the next task. |

These workflows overlap. A useful combination is to keep standing rules in `AGENTS.md`, let Codex summarize progress, and use Relay to check recent exceptions against the original turns before continuing.

## Check one handoff in v0.4.0

Suppose you wrote “Export as CSV.” and “Do not push.” Later you wrote “Replace CSV with JSON.” A teammate’s summary says “Export as CSV.”

1. **Check the source.** Open the session in the inspector. Compare the handoff with the previous one and follow the turn references to both quotes. Confirm that the format changed while the push restriction still applies.
2. **Test the byte budget.** Preview a smaller budget, such as 900 bytes, and inspect what would be omitted. The preview leaves the installed hook budget unchanged.
3. **Optionally paste the outside summary.** Compare it with the active restrictions and changes. Review flags for old sentences such as “Export as CSV.” and wording the checker could not match to the source. Read the full sentence before deciding.
4. **Review the suggested correction.** Edit it, copy it and send it yourself if needed. For example, “Export as JSON instead of CSV. Do not push.”

The pasted-text check runs locally in your browser. It compares wording, cannot judge meaning and never monitors model behavior. “Do not use CSV” does not count as a match for “Export as CSV.” A paraphrase can go unmatched. A source receipt shows the original request, not whether the agent followed it.

Skip capture if local storage is unsuitable. Hooks save prompts in unencrypted SQLite, and selected excerpts use model context. See [privacy and deletion](guide.md#privacy).
