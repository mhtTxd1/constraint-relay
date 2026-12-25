# Constraint Relay 0.7 · Setup and usage

[README](../README.md) · [简体中文](guide.zh-CN.md)

[Setup](#install) · [Choose a host](#hosts) · [Native Codex](#native) · [DeepSeek Harness](#deepseek) · [Doubao PC](#doubao) · [WorkBuddy](#workbuddy)

[Inspector & CLI](#settings) · [Adaptive memory](#memory) · [Current assistant](#assist) · [MCP](#mcp) · [Checkpoints](#checkpoint) · [Privacy](#privacy) · [Removal](#remove) · [Troubleshooting](#troubleshooting)

<a name="install"></a>
## Set up Relay

The launcher opens in Chinese. Click **English** or press **Ctrl+L** to switch languages. Choose **Try disposable demo** to [try adaptive memory](#memory) without changing a project. Before recording real prompts, review [what gets stored](#privacy).

- **Windows x64** · [Get the portable ZIP](https://github.com/mhtTxd1/constraint-relay/releases/download/v0.7.0/ConstraintRelay-0.7.0-windows-x64.zip) · [SHA-256](https://github.com/mhtTxd1/constraint-relay/releases/download/v0.7.0/ConstraintRelay-0.7.0-windows-x64.zip.sha256). The app is unsigned. Extract the entire ZIP to a permanent folder and run `ConstraintRelay.exe` there. Installed hooks need the whole folder.
- **Source** — Extract the [source ZIP](https://github.com/mhtTxd1/constraint-relay/archive/refs/heads/main.zip) or clone the repository. Use Python 3.10+ with the standard library’s `tkinter`. From the repository root, double-click `Launch.cmd` on Windows, run `bash Launch.command` on macOS/Linux, or run `python -m constraint_relay setup` on any platform. Use `python3` where needed.

Click **Browse…** and choose the exact folder where you start the agent. Select the agent and follow [its setup steps](#hosts). Keep the launcher open while using its demo or inspector. Installed hooks run independently.

Ctrl+O selects a folder, Ctrl+D opens the demo and Ctrl+L switches languages. On macOS you can use ⌘ instead of Ctrl. Use the arrow keys to change agents and Tab to reach their actions.

<a name="cli"></a>
### Terminal installation

If you have a matching wheel from [Releases](https://github.com/mhtTxd1/constraint-relay/releases), run `python -m pip install ./FILE.whl` with its actual filename. For unreleased features, use the current source.

For a source install, run the following from the Relay repository in your chosen Python environment. Relay uses the standard library. Host tools such as `dsh` and `dbx` are separate.

```sh
python -m pip install .
constraint-relay --help
```

**Switch to the target project root** for the examples below. Portable users can substitute the path to `ConstraintRelay.exe` for `constraint-relay`.

For **project hooks**, use `codex`, `claude`, `gemini` or `workbuddy` (Code CLI). Review the proposed JSON before applying it.

```sh
constraint-relay install --agent codex --project . --dry-run
constraint-relay install --agent codex --project .
constraint-relay doctor --agent codex --project .
```

For **local packages**, follow [DeepSeek](#deepseek), [Doubao](#doubao) or [WorkBuddy Desktop](#workbuddy). The `prepare` command creates a project-specific `directory` under Relay’s storage folder. Use the file or folder named by `entry`. Preparation never uploads or enables anything.

Run **Self-test** or `constraint-relay doctor --agent AGENT --project .` with the [agent ID](#hosts). `isolated_self_test: pass` covers sample data. Under `project_hooks`, `match` confirms local hook configuration and `prepared` confirms local DeepSeek or Doubao files. Neither verifies activation. WorkBuddy checks cover Code CLI only.

<a name="hosts"></a>
## Choose a host

| Agent and CLI ID | Launcher action | What happens |
| --- | --- | --- |
| [Codex](https://learn.chatgpt.com/docs/hooks) · `codex` | **Enable project hooks** | Writes `.codex/hooks.json`. Review `/hooks`. Alternatively use the [native plugin](#native). |
| [Claude Code](https://code.claude.com/docs/en/hooks) · `claude` (experimental) | **Enable project hooks** | Writes `.claude/settings.local.json`. Check project trust and hook permissions. |
| [Gemini CLI](https://geminicli.com/docs/hooks/reference/) · `gemini` (experimental) | **Enable project hooks** | Writes `.gemini/settings.json`. `BeforeAgent` captures prompts. After `PreCompress`, the next prompt triggers a handoff. Resume can restore immediately. |
| [DeepSeek Harness](#deepseek) · `deepseek` | **Build local plugin** | Start DSH Web with the generated patch. |
| [Doubao PC](#doubao) · `doubao` | **Prepare personal plugin** | Capture only. Copy or export a handoff to resume. |
| [WorkBuddy Desktop](#workbuddy) · `workbuddy` | **Build desktop skill** | Import a skill ZIP for manual handoffs. |
| [WorkBuddy Code CLI](#workbuddy) · `workbuddy` | **Enable Code CLI hooks** | Writes `.codebuddy/settings.local.json` for automatic handoffs. |

The launcher runs a self-test after enabling hooks. Restart the agent in that folder and approve only commands you trust. Codex, Claude Code and WorkBuddy Code CLI record `UserPromptSubmit` and return selected excerpts on `SessionStart` for compact or resume.

**Check an automatic handoff.** Send “Never deploy. Export as CSV.” Then send “Replace CSV with XML.” Compact or resume the same session and send “Continue.” Choose **Inspect project · read only** and check **交接记录** for XML and the deployment restriction. This shows what Relay prepared. The model can still ignore it.

<a name="native"></a>
## Native Codex plugin

Use one Codex integration per project. [Uninstall project hooks](#remove) first if present. With the Relay CLI installed, choose a **new** directory outside the project for the local [Codex marketplace](https://learn.chatgpt.com/docs/plugins).

```sh
constraint-relay bundle --project . --output ../relay-market
codex plugin marketplace add ../relay-market
codex plugin add constraint-relay@relay-local
codex plugin list
```

The bundle alone leaves the plugin disabled. Confirm it is enabled in Codex, review `/hooks`, and test from the exact working directory used for `--project`. A subdirectory will not match. Keep the marketplace and runtime in place. `doctor` reports `native_plugin: not_checked` and project hooks can correctly be `absent`.

<a name="deepseek"></a>
## DeepSeek Harness (DSH)

Choose **Build local plugin**, then **Copy command**. In a terminal in the selected project, run the copied command (PowerShell on Windows). For the CLI equivalent, replace the sample path on the second line with the absolute `entry` from the first.

```sh
constraint-relay prepare --agent deepseek --project .
dsh web --patch "/absolute/path/to/local.patch.yml"
```

Use the patch each time you start [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness) with Relay. Check plugin activation in DSH and enable it if required. Keep the generated folder private and in place. Its `relay.json` contains local paths and commands.

**Check.** Use the [automatic handoff test](#hosts) in a local main session in that exact directory. After resume or successful compaction, Relay attempts to restore context at the next eligible step. Guest turns, remote workspaces and subagents are excluded.

The offline smoke test passed with the official DSH `0.4.0-alpha.1` headless runtime and a local model stub. It covered resume, automatic compaction and native `/compact` invoked by a test driver. Verify Web activation separately.

> **Fork privacy.** DSH saves Relay recalls as `user/message` events with `source.kind=constraint-relay`. Relay skips seeded forks (`isSeeded: true`). A fork can still inherit old recall text from its parent even when no new Relay hooks run. Review inherited history before sharing.

<a name="doubao"></a>
## Doubao PC personal plugin

This integration supports Doubao PC personal plugins only. It does not support web chat. The [prompt hook](https://open.doubao.com/document/plugin-docs-center/04-hooks/integration-and-development-spec) records only `UserPromptSubmit` from the main session in the selected project. Resuming requires a manual handoff.

1. Choose **Prepare personal plugin** or run `constraint-relay prepare --agent doubao --project .`. **Open plugin/** opens the child folder returned as `entry`. Keep its parent on this machine. It contains the private capture launcher (`capture.cmd` or `capture.sh`).
2. Follow the [dbx setup guide](https://open.doubao.com/document/plugin-docs-center/build/prepare-dev-env-dbx-cli). Check the account and review the files. **A personal upload sends plugin code to Doubao.** If you choose to upload, run `dbx upload --source personal` **only from inside `plugin/`**. Never upload the parent directory.
3. Check activation in Doubao PC. If you used a custom `--home`, set `CONSTRAINT_RELAY_HOME` to that same absolute path in Doubao PC’s environment so the bridge can find the launcher.

**Check.** Send a new, harmless constraint in the chosen project. Open **Inspect project · read only** and find the quote. Use **复制交接** to copy or **导出交接** to export Markdown. Review it before passing it to the next session. Zero automatic handoffs is expected.

<a name="workbuddy"></a>
## WorkBuddy Desktop and Code CLI

### Desktop skill · manual handoffs

Choose **Build desktop skill** → **Open folder**, or run `constraint-relay prepare --agent workbuddy --project .`. Prebuilt skill ZIPs appear on [Releases](https://github.com/mhtTxd1/constraint-relay/releases) when available.

In [Skills > Upload skill](https://www.workbuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Skills-Market), select the skill ZIP (`constraint-relay.zip` for local builds). You can share the unmodified skill ZIP. It contains only `constraint-relay/SKILL.md`. Keep handoffs private. The skill installs no hooks and records no sessions in Relay.

**Check.** Ask the skill for a Markdown handoff containing one test constraint. Paste or attach that handoff in a new chat and ask the skill to identify the constraint.

### Code CLI · automatic handoffs

Choose **Enable Code CLI hooks** or run `constraint-relay install --agent workbuddy --project .` after reviewing a dry run. Restart WorkBuddy Code CLI in the same directory and review [hook permissions](https://www.workbuddy.cn/docs/cli/hooks). **Test Code CLI**, `constraint-relay doctor --agent workbuddy --project .` and the inspector cover CLI activity only. Verify with the [automatic handoff test](#hosts).

The hook smoke test passed with the real CodeBuddy Code `2.191.6` CLI and a local model stub. It did not cover WorkBuddy Desktop or other versions.

<a name="settings"></a>
## Inspector and CLI settings

Run either example below. Replace `codex` with the [agent ID](#hosts) you used for capture. With `--no-open`, open the printed loopback URL yourself. Keep it private and press Ctrl+C to stop the server.

```sh
constraint-relay dashboard --demo
constraint-relay dashboard --agent codex --project . --no-open
```

Put **`--home` before the command**. It overrides `CONSTRAINT_RELAY_HOME`. Use the same absolute path for preparation, installation, checks, inspection and deletion. To preview a custom installation in PowerShell or Bash, run

```sh
constraint-relay --home "$HOME/relay-data" install --agent codex --project . --budget 4096 --dry-run
```

Remove `--dry-run` to apply. Hook commands save the resolved path and handoff budget (default 3,600 bytes, range 900–32,768). If either changes, update the hooks or rebuild the affected plugin and pass the same budget to `doctor`. Host limits may truncate output.

For a saved session, replace `SESSION_ID` with its actual ID. Check status, read a source turn or preview a handoff locally.

```sh
constraint-relay status --agent codex --project . --session SESSION_ID
constraint-relay recall --agent codex --project . --session SESSION_ID --turn 1
constraint-relay pack --agent codex --project . --session SESSION_ID
```

The inspector uses Chinese labels. Copy `SESSION_ID` from **面板设置 → 复制会话 ID**. Press **/** to search this session or Ctrl+K (⌘K) to search across sessions for this project and agent. Use the arrow keys and Enter to open a quote. A late Gemini CLI compression marker can delay a handoff. A clear event archives prior records under a separate ID.

### When the current agent reviews a change

Relay can resolve a standalone correction like “Export as PDF.” followed by “Actually, use Markdown instead.” The older quote stays searchable. When possible, Relay keeps quotes that also contain an unrelated task.

**助手核对范围** marks a comparison for the current model. Relay links some informal format corrections and technical choices from the last eight turns. Spare space can carry up to three cues, each citing up to four earlier turns. All cited turns must fit. Quotes take priority. Relay makes no separate model call and saves no inferred decision. Clarify the target if a change is ambiguous.

For an explicit withdrawal inside a longer request, Relay can also suggest **one comparison between already selected excerpts**. It checks up to 48 selected turns for a shared phrase. Only spare bytes can carry this hint. It cannot pull another quote into the handoff, remove an earlier restriction or grant permission. A match can be wrong, and an old request can still appear alongside its correction.

<a name="memory" id="memory"></a>
## Adaptive memory

**Try it in the demo.** Open **切换会话 → 整理读书笔记** (reading notes). In **记忆清单 → 按需回查**, open turn 3 and choose **优先带入** (more). Check the next handoff preview. Choose **恢复默认** to undo your vote. The demo uses temporary data.

**Within one session**, `adaptive` mode is on by default. Three or more short, incidental remarks close together or with a shared opening can be set aside for lookup. Relay can keep background that becomes relevant to the task. In `pack`, `coverage.memory.deferred` counts these searchable turns separately from budget omissions.

Relay examines up to eight recent compaction or resume records that have follow-up input. Repeat an omitted goal within the next four user turns and Relay can raise the **new turn’s** priority. A short introduction such as “as I said,” can be ignored. If the original was an eligible aside, later remarks with the same distinctive opening can get ordinary consideration again. A direct rating on a turn wins. This effect expires with the observation window. Earlier instructions stay retired. Previews alone never teach a preference.

**Try both modes on your own conversation.** Choose **交接偏好 → 对比两种交接** and inspect the differences at the same budget. If a missed goal came up again, the comparison links the original, the handoff and the reminder. A repeat could simply be emphasis. Byte counts measure space, and cannot establish compliance. This local read-only command returns turn numbers and counts without quotes, preference changes or model requests.

```sh
constraint-relay compare --agent codex --project . --session SESSION_ID --budget 3600
```

`observed.reassertions` uses actual preparation records. The mode comparison uses this preview. Replace `SESSION_ID` with a captured session ID. Match the recorded `--agent` and `--project`.

**Across sessions**, only explicit votes can teach a preference. One vote affects one eligible turn. For example, choose **减少带入** (less) for both `Aside | The tea is warm.` and `Aside | The desk is by the window.` Two different messages with the same label and matching votes can establish a pattern for the **same project folder and agent**. Some conversational openings also match. Duplicate text counts once toward the pattern. A contrary vote suspends the pattern while individual votes stand.

### Adjust or opt out

**Inspect project · read only** lets you review selections. To change them, choose **Handoff preferences** in the launcher or run the following command. Only preferences are editable.

```sh
constraint-relay dashboard --manage-memory --agent codex --project .
```

In **记忆清单**, open a quote in the current preview. **优先带入** raises priority without guaranteeing inclusion. **减少带入** sets eligible background aside. You may see fewer controls for restrictions, corrections or temporary instructions. Check important details because the rules can misclassify a turn.

Replace `SESSION_ID` and the turn numbers with those from a saved session. Choose one command to inspect `mode`, `votes` and `patterns`, raise or lower priority, or undo a vote. Undo restores automatic selection for that turn.

```sh
constraint-relay preferences --agent codex --project .
constraint-relay preferences --agent codex --project . --session SESSION_ID --turn 3 --rate more
constraint-relay preferences --agent codex --project . --session SESSION_ID --turn 4 --rate less
constraint-relay preferences --agent codex --project . --session SESSION_ID --turn 3 --rate undo
```

**To pause or resume**, choose **交接偏好 → 经典** or **自适应**, or run one line below. Classic pauses automatic adjustments and the use of votes. It preserves feedback and keeps capture and the handoff budget in place.

```sh
constraint-relay preferences --agent codex --project . --mode classic
constraint-relay preferences --agent codex --project . --mode adaptive
```

**To clear feedback**, choose **交接偏好 → 清除反馈** or run the command below. This permanently clears votes and derived patterns across this project’s sessions for the selected agent. It preserves the mode, prompts and checkpoints. Automatic selection still runs in adaptive mode.

```sh
constraint-relay preferences --agent codex --project . --reset
```

Relay adjusts selection locally without training a model. Feedback cannot add instructions, grant permissions or verify progress. To stop capture, [disconnect the integration](#remove). To delete a session, see [`forget`](#privacy).

<a name="assist"></a>
### Use the current assistant for an extra check

**Local selection (纯离线) is the default.** Relay selects, stores and retrieves quotes on the machine. The switch controls the extra checks described here. Standard handoffs, change comparisons within the base budget and adaptive [single-detail lookup](#lookback) still work. These can reach a cloud model in an ordinary host request.

If you often repeat several details after compaction, try **当前助手** (current assistant). In the launcher choose **管理交接偏好** (manage handoff preferences), open the conversation and choose **交接偏好 → 额外核对**. Select **当前助手** to enable it or **纯离线** to turn it off. The setting takes effect locally for this project and agent. Trying it in the demo leaves real projects alone.

Run one of these commands in the project folder to enable, inspect or disable the setting. Replace `codex` for other hosts. Inspection shows `"assist":"host"` when enabled and omits the field when off.

```sh
constraint-relay preferences --agent codex --project . --assist host
constraint-relay preferences --agent codex --project .
constraint-relay preferences --agent codex --project . --assist off
```

| Event | What the option adds |
| :--- | :--- |
| Restore after compaction | Relay checks locally for omitted limits, goals and unresolved conflicts. It preserves the existing selection. It can add up to three whole user turns or ask the host to compare selected turns. If nothing qualifies, it adds nothing. |
| A later question with several parts | For example, “What was the quiet zone label and which guest zone label should appear?” With space left, Relay looks for up to three missing quotes from this session. One successful supplement per compaction. A miss leaves that opportunity open. |
| Other activity | Ordinary work prompts, session resume and manual export do not trigger extra model requests through this switch. Dashboard previews run locally. |

**Allowance.** Both steps share at most 512 extra UTF-8 bytes including instructions, quotes and formatting. The base budget plus the allowance cannot exceed 32,768 bytes. With a 3,600-byte base, a 190-byte check leaves at most 322 bytes for a later question. Token counts vary by text and tokenizer. Inspect a point on the handoff timeline for recorded usage. **对比两种交接** compares only Classic and adaptive selection at the same base budget.

**Account and cost.** Relay supplies turn numbers and evidence using the host hook’s `additionalContext`. The host uses its configured account and model. Relay does not extract sign-in credentials, make a separate inference request or store the model’s conclusions. Added input can use context, consume quota or incur a charge. The model may miss or misread the evidence. No quotation grants permission. Turning the feature off affects future requests. Earlier quotes can remain in host history.

**Availability.** [Codex](https://learn.chatgpt.com/docs/hooks), [Claude Code](https://code.claude.com/docs/en/hooks) and [Gemini CLI](https://geminicli.com/docs/hooks/reference/) support both steps. Gemini can combine them on the first prompt after compression. DeepSeek Harness and WorkBuddy Code CLI support the compaction step only. Doubao PC captures prompts only. WorkBuddy Desktop uses manual handoffs. Integrations beyond Codex remain experimental.

**Limits.** Extra retrieval needs a valid recent compaction receipt, a short question and whole verifiable user messages. It skips sessions exceeding 2,048 turns. Revisions, ambiguous words, paraphrases and filters can cause misses or misleading leads. The setting survives a switch to Classic, feedback reset or deletion of one session. Choose **纯离线** to turn it off. To stop all handoffs, [disconnect the integration](#remove). [See the blind tests and failures](review.md#reader-trials).

<a name="lookback"></a>
### Ask about an earlier detail

In adaptive mode with Codex, Claude Code or Gemini CLI, ask “What was the cache ceiling we agreed on earlier?” or “What did I say in turn #5?” No MCP setup is needed. Ordinary prompts follow the existing capture path without a lookup or user notification.

- Lookup needs an indexed handoff. It considers only earlier user messages in this session that were absent from the last preparation. A full restore on the same event takes precedence.
- A short English or Chinese question needs a turn number or a literal subject phrase. Only a unique, still active, complete short message can be quoted. The answer to the host includes its turn number and uses at most 900 UTF-8 bytes.
- Competing matches, possible later changes, temporary instructions, sensitive text and certain operational requests suppress lookup. Common paraphrases can also miss. The quotation enters the host's model request and grants no permission.
- **Classic mode** disables this feature. Use dashboard search or the read-only tools below for retired turns, longer entries and related changes.

### Search with a sentence

Press **Ctrl+K** (on macOS, **⌘K**), type “我们之前定的交付格式是什么？” (what output format did we agree on?), then choose **在当前会话找相关原话**. The option appears after three characters. No MCP configuration is needed. Open any of up to eight leads to check the source. In the guide demo, the PDF request at turn 4 is marked as superseded by turn 10.

Regular project search matches text across sessions in the same project and agent. Related search stays in the open session, skips the question itself and weights uncommon shared phrases more highly. Related matches may lack the answer or be obsolete. This requires literal overlap.

<a name="mcp" id="mcp"></a>
## Connect an agent with MCP

MCP provides **read-only lookup in one saved session** by default. In either project inspector, select the session and open **面板设置 → 连接 Agent**. Leave the progress-note box unchecked and choose **复制 MCP 配置**. Copying alone installs and starts nothing. Keep the paths and session ID private.

**Codex** copies TOML by default. Merge the entry into [a trusted project's `.codex/config.toml`](https://learn.chatgpt.com/docs/extend/mcp?surface=cli). Replace an existing section with the same name. Substitute the absolute project path and `SESSION_ID`. Keep this private config out of shared commits. Use an absolute executable path if the command is unavailable.

```toml
[mcp_servers.constraint-relay]
command = "constraint-relay"
args = ["mcp", "--agent", "codex", "--project", "C:/work/book", "--session", "SESSION_ID"]
```

**Verify the connection.** Start a new Codex session in this project and ask it to call `relay_context`. Check that `through` matches the latest turn of the selected session. The default connection exposes three read tools. If you select another session or move the installation, copy the new configuration and restart the client. [See the client check](review.md#client)

**Other clients** can use **通用 · mcpServers JSON**. Merge the entry into a trusted stdio client that accepts this format. Here `--agent` identifies the host that recorded the session, Codex in this example.

```json
{
  "mcpServers": {
    "constraint-relay": {
      "command": "constraint-relay",
      "args": ["mcp", "--agent", "codex", "--project", "C:/work/book", "--session", "SESSION_ID"]
    }
  }
}
```

For a custom storage directory, place `--home` and its absolute path before `mcp` in `args`. For clients with separate command and argument fields, use the launch command below. Replace `.` with the project path if the client starts elsewhere. The process waits for MCP requests on standard input.

```sh
constraint-relay mcp --agent codex --project . --session SESSION_ID
```

| Ask the agent to call | What to check |
| --- | --- |
| `relay_context` with `{}` | Read the current selection and the latest captured user turn, `through`. |
| `relay_search` with `{"query":"index"}` | Find literal matches, including deferred or retired quotes. |
| `relay_search` with `{"match":"topic","query":"What was our earlier cache ceiling?","limit":3}` | Look for related phrases. Treat `evidence_only: true` as a cue to check the subject, property and later changes. |
| `relay_turn` with `{"turn":8}` | Check the source, status and linked corrections before acting. |

Try asking a connected agent “Use relay_search in topic mode to find the earlier cache ceiling. Check for later changes and say if the evidence is missing.” Queries accept up to 128 characters. Literal matching is the default. Topic ranking uses word frequencies from this session at query time and stores no extra index.

Each lookup returns up to 12 filtered items. If `on_demand` is present, call `relay_turn` on a listed turn. Retrieval returns `archive_limit` above 16,384 prompts, 32,768 spans or 4 MiB in either collection. This avoids treating an incomplete tail as current evidence. If `partial`, `missing` or `unknown` leaves a gap, check the cited turns or use [local recall](#settings). Current user and host rules take precedence. Historical text grants no permission.

**Optional checkpoint access** adds `relay_read_checkpoint` and `relay_save_checkpoint`. Tick the progress-note box before copying, or use this launch command. To revoke access, stop the process and reconnect without the flag. Reconnect with a new binding when switching sessions.

```sh
constraint-relay mcp --agent codex --project . --session SESSION_ID --allow-checkpoints
```

<a name="checkpoint" id="checkpoint"></a>
## Save and verify progress

A checkpoint is one **unverified progress note** per session. Read it explicitly with `relay_read_checkpoint` and `{}` or the CLI below. Hooks and `relay_context` do not inject it. Each save replaces the whole note.

```sh
constraint-relay checkpoint --agent codex --project . --session SESSION_ID
```

Set `through` to the latest user turn from a fresh CLI read (`latest`) or `relay_context` (`through`). Each `turn` cites the request the item concerns. It can be earlier and must identify one complete, active, unambiguous user request. The example assumes turn 8 is both the latest turn and the request for a glossary index.

Include 1–6 items. Choose `next`, `tried`, `check` or `reported_done`. Optional notes fit on one line of up to 240 characters. Omit secrets and raw logs.

Pass the object to `relay_save_checkpoint`, or pipe one UTF-8 JSON object to `--save` on standard input. For non-ASCII notes in Windows PowerShell 5.1, first set the output encoding in that window so the pipe preserves the text.

```powershell
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
```

For example, run the following command.

```powershell
'{"through":8,"items":[{"turn":8,"state":"check","note":"Verify the glossary index."}]}' | constraint-relay checkpoint --agent codex --project . --session SESSION_ID --save
```

**Before resuming**, compare `through` with `latest`. If a save fails or `stale`, `partial` or `recheck_tried` is true, reread the relevant turns before retrying. Relay lists invalidated citations in `stale_turns` and withholds their notes.

Git HEAD is only a hint. A `git_head` of `changed` or `unknown` calls for a fresh check. Even `same` cannot reveal uncommitted edits or prove tests passed. Inspect the diff and rerun relevant checks before relying on `tried` or `reported_done`.

To remove **only the note**, use the CLI. This leaves prompts and feedback intact.

```sh
constraint-relay checkpoint --agent codex --project . --session SESSION_ID --clear
```

<a name="privacy"></a>
## Storage and deletion

To identify a live turn during Codex compaction, Relay may read the last 4 MiB of the transcript indicated by the host. A session deletion is logical and cannot guarantee secure erasure. Keep exported Markdown private.

When capture is active, Relay saves new prompts in **unencrypted** `ledger.sqlite3` by working directory, agent and session. The database also stores feedback, fingerprints of rated openings and optional checkpoint notes. Redaction can miss secrets. Handoffs, MCP results and shared excerpts may reach your model provider. Protect CLI output, configurations, screenshots, exports and backups.

- Windows · `%LOCALAPPDATA%\ConstraintRelay`
- macOS / Linux · `$XDG_STATE_HOME/constraint-relay` or `~/.local/state/constraint-relay` if unset

**To delete one session**, end it and stop its MCP server first. The following command removes that session’s local prompts, handoff records, votes and checkpoint. Any shared pattern loses those votes. The project mode and other sessions remain. Check for `forgot_session: true`.

```sh
constraint-relay forget --agent codex --project . --session SESSION_ID
```

Only if you intend to erase **all projects sharing a storage directory**, disable its hooks and plugins, stop its MCP servers, close Relay and remove `ledger.sqlite3` and its SQLite sidecars there.

**Host history stays intact.** Neither `forget` nor deleting Relay’s local database removes DSH session history, including recall text inherited by [seeded forks](#deepseek). Manage host transcripts, uploaded plugins, provider logs and backups separately.

<a name="remove"></a>
## Backups, upgrades and removal

When changing an existing config, Relay saves a sibling file ending in `.constraint-relay-backup` only if one does not already exist. Compare before restoring to preserve later edits. Keep backups and machine-specific commands out of shared commits.

**Project hooks** — Choose **Disconnect** for Codex, Claude Code or Gemini CLI. For WorkBuddy use **Disconnect Code CLI**. In the terminal, substitute the corresponding [agent ID](#hosts) below.

```sh
constraint-relay uninstall --agent codex --project . --dry-run
constraint-relay uninstall --agent codex --project .
```

**Native Codex** — Run `codex plugin remove constraint-relay@relay-local`. Remove the dedicated marketplace with `codex plugin marketplace remove relay-local` if unused. Restart Codex and check `/hooks`.

**DeepSeek Harness** — Stop DSH and restart without Relay’s `--patch`. Disable any separately enabled copy in DSH.

**Doubao PC** — Disable or remove the personal plugin in Doubao before retiring the local launcher. Deleting local files leaves the uploaded copy in your account.

**WorkBuddy Desktop** — Disable or remove the skill in WorkBuddy. This leaves Code CLI hooks untouched.

**Upgrade** — Close the host and Relay, back up config and data, then extract the new build or run `python -m pip install --upgrade .` from updated source. Reapply project hooks. Use a fresh directory for a native Codex bundle. Verify the upgrade before retiring the old runtime. Disconnecting leaves [saved prompts](#privacy) intact.

If `prepare` reports a different local package for DeepSeek Harness, Doubao PC or WorkBuddy Desktop, **back up and move only the generated folder named in the error**. Leave the data directory in place. Run `prepare` again, review the files and reload or upload the new integration as described [above](#hosts). Relay leaves modified packages untouched.

<a name="troubleshooting"></a>
## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Launcher fails or Tk is missing | Use Python 3.10+ with Tk support or use the terminal installation. If the CLI is missing, activate the installation environment and try `python -m constraint_relay --help`. |
| `doctor` reports `absent` or `different` | The expected files or hooks are missing or differ. Check the project, executable, storage path, version and budget. Compare a hook dry run with the config, or inspect the generated DeepSeek or Doubao files. |
| `prepare` refuses to overwrite a package | Review changes and back up the whole directory before moving it aside. A personal `dbx` upload can update `project.json`. Preserve the account binding and `.dbx/` metadata. |
| No session | Verify host approval, working directory, agent and storage path. Submit a fresh main-session prompt. Earlier messages are not imported. |
| Session but no handoff | For automatic handoffs, resume the same session, send a new prompt and check host errors. [Doubao PC](#doubao) and [WorkBuddy Desktop](#workbuddy) require manual transfer. |
| Feedback unavailable or refused | Open [Handoff preferences](#memory), switch to adaptive mode and return to the current preview. Refresh if the session changed. Some turns cannot be rated. |
| Config rejected | Back up the file. Check JSON syntax, the `hooks` object and event arrays. Separate unrelated commands from managed groups. Linked configs are refused. |
