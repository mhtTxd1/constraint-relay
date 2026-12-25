# Constraint Relay

[中文使用指南](README.zh-CN.md) · [Evaluation](evaluation/RESULTS.md) · [Prior work](RESEARCH.md)

**Keep user goals and corrections visible after a coding session compacts.** Constraint Relay captures user prompts locally and returns a bounded set of source-linked excerpts to the agent at compaction or resume. Keep chatting normally. The inspector is optional.

![Local inspector with example session, compact checkpoints, source list and handoff preview](docs/dashboard.png)

## Try it without installing hooks

Use Python 3.10+ from a checkout. The runtime uses the standard library. Windows users can also open `Launch-Demo.cmd`.

```sh
python -m constraint_relay dashboard --demo
```

The Chinese-language demo uses a disposable database. Add a message with **模拟输入**, try two separate “继续” messages, then click **模拟压缩**. Inspect the original handoff with the code icon. Review the earlier CSV request under **记忆清单 → 已失效**. The demo runs the same selector as the hooks. It never calls a model or edits your configuration. Press Ctrl+C to stop.

## Connect a project

This alpha stores prompts on disk. Read the privacy notes below first. In the checkout, install the package with `python -m pip install .` in your chosen Python environment. Change to the target working directory and choose **one** of these installation paths.

### A. Project hooks

```sh
constraint-relay install --agent codex --project . --dry-run
constraint-relay install --agent codex --project .
```

The installer merges project hooks, backs up an existing file once, and preserves unrelated entries. It uses `.codex/hooks.json` or, with `--agent claude`, `.claude/settings.local.json`. Keep machine-specific config out of shared commits. Claude Code support is experimental and has only been tested with synthetic payloads.

### B. Native Codex plugin

Use a Codex CLI with plugin support. The output directory must be new. Keep it and your Python environment available after installation. The generated plugin is bound to the exact target working directory and contains local paths.

```sh
constraint-relay bundle --project . --output ../relay-market
codex plugin marketplace add ../relay-market
codex plugin add constraint-relay@relay-local
```

Restart Codex in the trusted project. Use `/hooks` to review and trust the two commands. Recreate commands after moving the package. Enabling both installation paths can duplicate context.

### Inspect what would be restored

Run `constraint-relay dashboard --project .` when you want the local read-only inspector. Keep the localhost link private. It contains a temporary access key. Use refresh to load new events. For custom hook budgets pass the same `--budget` here. The preview excludes temporary rules when the live turn is unknown. The graph uses actual compact positions, with illustrative line heights and widths. Delivery records count prepared output.

Copy the session ID from settings for command-line inspection.

```sh
constraint-relay status --agent codex --project . --session SESSION_ID
constraint-relay pack --agent codex --project . --session SESSION_ID
constraint-relay recall --agent codex --project . --session SESSION_ID --turn 4
constraint-relay page --agent codex --project . --session SESSION_ID
```

Use `--cursor NEXT_CURSOR --revision REVISION` for the next page of active snippets. A changed session requires a fresh first page. Fetch oversized sources separately with `recall --turn N` and adjust `--limit` if needed. Raw source can include superseded instructions.

## What the plugin can infer

- **Capture.** UserPromptSubmit records a sanitized prompt. A standalone “continue” advances the turn without displacing earlier goals. When an already delivered single-turn preference expires, Codex may receive a short correction.
- **Restore.** SessionStart on compact or resume rebuilds excerpts from source. It prioritizes constraints and revisions and groups surviving spans by source turn under a default 3,600 UTF-8 byte limit. Oversized handoffs report omissions.
- **Revision.** A small English and Chinese grammar handles scoped package-manager preferences, explicit cancellation, temporary reply language, and some replacements, pauses and completions. Ambiguous requests may remain together. Labels and source filtering are heuristic. The plugin cannot verify task progress, infer arbitrary intent, or enforce permissions.

## Privacy and limits

The plugin makes no model calls. Restored excerpts travel with the host's request to its selected model and consume context. The optional inspector runs only on loopback while open. The local SQLite database stores submitted prompts going forward, scoped by resolved project path, host and session. Known secret patterns are redacted, but detection is incomplete. Storage is not separately encrypted. Avoid confidential pastes. A compact hook may read the end of a Codex transcript to identify the active turn.

Default state lives under `%LOCALAPPDATA%/ConstraintRelay` on Windows or `$XDG_STATE_HOME/constraint-relay` (fallback `~/.local/state/constraint-relay`) elsewhere. To override, use `constraint-relay --home PATH ...` consistently.

This alpha has been exercised in an isolated Windows Codex CLI with a scripted local provider. Delivery is distinct from model compliance. No reduction in real-world hallucination rates has been established. Hook failures let the agent continue without extra context. The relay never approves, blocks, or reruns actions.

## Remove

```sh
# For project hooks
constraint-relay uninstall --agent codex --project .

# Or for the native plugin
codex plugin remove constraint-relay@relay-local
codex plugin marketplace remove relay-local

# Optional logical deletion of a single session
constraint-relay forget --agent codex --project . --session SESSION_ID
```

Uninstall leaves records in place. Logical deletion cannot guarantee secure erasure from SQLite files or backups.

## Development

Run `python -m unittest discover -s tests -v` with full Git history for the historical migration test. The optional `python evaluation/plugin_smoke.py` probe installs into a temporary CODEX_HOME, trusts only the two generated definitions there, and uses a loopback scripted provider. See the [design and limitations](docs/PLUGIN-PLAN.zh-CN.md), [baseline](docs/PLUGIN-BASELINE.zh-CN.md) and [negative experiments](evaluation/RESULTS.md).

Host references include [Codex hooks](https://learn.chatgpt.com/docs/hooks), [plugin packaging](https://developers.openai.com/plugins/build/plugins) and [Claude Code hooks](https://code.claude.com/docs/en/hooks). Local icons use [Lucide](constraint_relay/static/LUCIDE-LICENSE.txt).
