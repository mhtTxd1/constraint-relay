# Constraint Relay 0.8.0 · Setup and usage

[README](../README.md) · [简体中文](guide.zh-CN.md)

[Setup](#install) · [CLI](#cli) · [Hosts](#hosts) · [Native Codex](#native) · [DeepSeek](#deepseek) · [Doubao PC](#doubao) · [WorkBuddy](#workbuddy)

[Inspector](#settings) · [Project preferences](#preferences) · [Feedback](#memory) · [Quote format](#quotes) · [Extra review](#assist) · [Direct recall](#lookback) · [Withhold turns](#withhold)

[MCP](#mcp) · [Checkpoints](#checkpoint) · [Privacy and deletion](#privacy) · [Upgrade and removal](#remove) · [Troubleshooting](#troubleshooting)

<a name="install"></a>
## Set up Relay

- **Windows x64** · [Portable ZIP](https://github.com/mhtTxd1/constraint-relay/releases/download/v0.8.0/ConstraintRelay-0.8.0-windows-x64.zip) · [SHA-256](https://github.com/mhtTxd1/constraint-relay/releases/download/v0.8.0/ConstraintRelay-0.8.0-windows-x64.zip.sha256). Check the hash before running the unsigned app. Extract the whole ZIP to a permanent folder and run `ConstraintRelay.exe` there. Installed hooks need the whole folder.
- **Source** · Extract the [v0.8.0 source](https://github.com/mhtTxd1/constraint-relay/archive/refs/tags/v0.8.0.zip) or use a checkout. The launcher needs Python 3.10+ with `tkinter`. From the repository root use `Launch.cmd` on Windows, `bash Launch.command` on macOS/Linux or `python -m constraint_relay setup`. Substitute `python3` as needed.

The launcher starts in Chinese. Choose **English** or press Ctrl+L to switch. **Try disposable demo** (Ctrl+D) opens [sample conversations](#memory) in temporary storage. Keep the launcher open for the demo and inspector. Installed hooks run independently.

Before recording prompts, read [what gets stored](#privacy). Choose **Browse…** (Ctrl+O), select the exact folder where you start the agent, then select the [host](#hosts). You can set [project preferences](#preferences) before the first message. On macOS, ⌘ also works for these shortcuts.

<a name="cli"></a>
### Install from a terminal

Install the [v0.8.0 wheel](https://github.com/mhtTxd1/constraint-relay/releases/tag/v0.8.0) with `python -m pip install ./FILE.whl` using its actual filename, or run these commands from the Relay source directory. Use a Python environment you will keep. Host tools such as `dsh` and `dbx` are separate.

```sh
python -m pip install .
constraint-relay --help
```

**Switch to the target project directory** for the remaining examples. Portable users can substitute the full path to `ConstraintRelay.exe` for `constraint-relay`. Replace `codex` with the [agent ID](#hosts) that records your prompts.

For project hooks, run the preview first. Check it before running the second line. The third runs a local self-test.

```sh
constraint-relay install --agent codex --project . --dry-run
constraint-relay install --agent codex --project .
constraint-relay doctor --agent codex --project .
```

- `--dry-run` writes nothing. Check `config`, `changed` and `hook_counts` for groups added, updated, removed or unchanged. `proposed.hooks` contains only generated Relay groups. **Never replace the whole host config with this preview.** Unrelated settings and other commands stay out of the output. Paths and generated commands are private.
- Check `previous` against `requested`. If `required_options` lists a different storage path or budget, choose it explicitly. Place `--home` **before** `install` and `--budget` **after** it. Only use a path you trust. To apply the reviewed choice, omit `--dry-run`.

```sh
constraint-relay --home "$HOME/relay-data" install --agent codex --project . --budget 4096 --dry-run
```

Use the same absolute `--home` for all commands. It overrides `CONSTRAINT_RELAY_HOME`. Switching homes leaves existing data in place. The base budget defaults to 3,600 UTF-8 bytes (900–32,768). Installed hooks store the resolved path and budget. Reapply hooks or [rebuild the package](#remove) to change them. Pass the matching budget to `doctor` and previews. Host limits can still truncate text.

For DeepSeek, Doubao and WorkBuddy Desktop, `prepare` returns a project-specific `directory` and an `entry` to use. Preparation stays local. Enable the integration separately.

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

Enabling hooks in the launcher runs **Self-test**. In `doctor`, `isolated_self_test` of `pass` confirms the sample run. For `project_hooks`, `match` confirms the local configuration and `prepared` confirms DeepSeek or Doubao files. Restart the host in the selected folder, verify activation and approve only commands you trust.

**Check an automatic handoff.** In a test project, send `Never deploy.`, `Export as CSV.` and `Replace CSV with XML.` as three separate messages. Compact or resume the same session and send `Continue.` Open **Inspect project · read only → 交接记录**. Look for XML and the deployment restriction. A record shows what Relay prepared. The host may truncate it or the model may ignore it.

### Which prompts count

Relay numbers newly captured user messages by working directory, agent and session. Use **记忆清单** for the numbers. Even “Continue” can count. Relay does not import earlier chat history.

- Codex, Claude Code and WorkBuddy Code CLI capture `UserPromptSubmit` and restore on `SessionStart` for compact or resume. Codex and Claude use `turn_id` and a usable `event_id` together with the redacted text to identify a retry. A repeated rule with a new message ID counts again, even in the same host turn. With only one ID, identical submissions under that ID can merge. With neither, retries can count twice.
- Stable event IDs help suppress duplicate restores. For prompts, WorkBuddy Code CLI can fall back to `generation_id` and Gemini to `timestamp`. Gemini’s `PreCompress` marker waits for a fresh `BeforeAgent` prompt. A late marker delays recovery. Resume consumes a pending marker and `clear` archives the old session under a separate ID.
- A “this reply only” instruction can return during compaction in Codex or DeepSeek when Relay can identify the same live turn. A later identified turn can receive an expiry notice. Restoring an old session does not renew that instruction.

<a name="native"></a>
## Native Codex plugin

Use one Codex integration per project. [Uninstall project hooks](#remove) first if present. With the Relay CLI installed, choose a **new** directory outside the project for the local [Codex marketplace](https://learn.chatgpt.com/docs/plugins).

```sh
constraint-relay bundle --project . --output ../relay-market
codex plugin marketplace add ../relay-market
codex plugin add constraint-relay@relay-local
codex plugin list
```

The bundle alone leaves the plugin disabled. Confirm it is enabled in Codex, review `/hooks`, and test from the exact working directory used for `--project`. A subdirectory will not match. Keep the marketplace and runtime in place. `doctor` reports `not_checked` for `native_plugin`. Project hooks can correctly be `absent`.

<a name="deepseek"></a>
## DeepSeek Harness (DSH)

Choose **Build local plugin**, then **Copy command**. In a terminal in the selected project, run the copied command (PowerShell on Windows). For the CLI equivalent, replace the sample path on the second line with the absolute `entry` from the first.

```sh
constraint-relay prepare --agent deepseek --project .
dsh web --patch "/absolute/path/to/local.patch.yml"
```

Use the patch each time you start [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness) with Relay. Check plugin activation in DSH and enable it if required. Keep the generated folder private and in place. Its `relay.json` contains local paths and commands.

Run the [handoff check](#hosts) in a local main session in that exact folder. After resume or successful compaction, the adapter attempts one restore at the next eligible step, **before** recording the new prompt. Send a [no-quote instruction](#withhold) before compaction. Guest turns, remote workspaces, subagents, seeded forks and inputs starting with `/` or `!` are skipped. A cancelled step, timeout or workspace change can interrupt recovery.

**Fork privacy.** DSH can save a recall as a `user/message` event with `source.kind=constraint-relay`. A seeded fork can inherit earlier recall text even though Relay skips that fork. Review its history before sharing.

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

Choose **Build desktop skill** → **Open folder**, or run `constraint-relay prepare --agent workbuddy --project .`. You can also download the [v0.8.0 skill ZIP](https://github.com/mhtTxd1/constraint-relay/releases/download/v0.8.0/ConstraintRelay-0.8.0-workbuddy-skill.zip).

In [Skills > Upload skill](https://www.workbuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Skills-Market), select the skill ZIP (`constraint-relay.zip` for local builds). You can share the unmodified skill ZIP. It contains only `constraint-relay/SKILL.md`. Keep handoffs private. The skill installs no hooks and records no sessions in Relay.

**Check.** Ask the skill for a Markdown handoff containing one test constraint. Paste or attach that handoff in a new chat and ask the skill to identify the constraint.

### Code CLI · automatic handoffs

Choose **Enable Code CLI hooks** or run `constraint-relay install --agent workbuddy --project .` after reviewing a dry run. Restart WorkBuddy Code CLI in the same directory and review [hook permissions](https://www.workbuddy.cn/docs/cli/hooks). **Test Code CLI**, `constraint-relay doctor --agent workbuddy --project .` and the inspector cover CLI activity only. Verify with the [automatic handoff test](#hosts).

The Code CLI hooks are bound to the exact project. They skip subagents and internal continuations. If `SessionStart` omits `cwd`, the hook process directory and the absolute `CODEBUDDY_PROJECT_DIR` must both match the installation. A successful CodeBuddy Code check says nothing about Desktop activation.

<a name="settings"></a>
## Inspect a session

Choose **Inspect project · read only** to check a project or **Handoff preferences** to edit preferences. The inspector uses Chinese labels. In a terminal, run one line for a temporary demo, read-only inspection or preference management. With `--no-open`, open the printed loopback URL yourself. Keep it private and press Ctrl+C to stop the server.

```sh
constraint-relay dashboard --demo
constraint-relay dashboard --agent codex --project . --no-open
constraint-relay dashboard --manage-memory --agent codex --project .
```

Select the session under **切换会话**, then choose **面板设置 → 复制会话 ID** for `SESSION_ID`. Use the same project, agent and [storage path](#cli) as capture.

```sh
constraint-relay status --agent codex --project . --session SESSION_ID
constraint-relay pack --agent codex --project . --session SESSION_ID
constraint-relay page --agent codex --project . --session SESSION_ID
constraint-relay recall --agent codex --project . --session SESSION_ID --turn 1
```

- `status` shows the number of captured messages and the last handoff record. `pack` previews the next compaction locally, including any enabled review. Look for `coverage.omitted_required` and check missing restrictions before acting. **交接预算** changes only the preview. No preview creates a handoff record.
- `page` lists active excerpts, including eligible ones outside the preview. If `next_cursor` is a number, pass it as `--cursor` and the returned `revision` as `--revision`. Restart at the first page if the session changes. `recall` reads sanitized historical messages, **including [withheld turns](#withhold)**.
- Press **/** to search this session or **Ctrl+K** (⌘K) for this project and agent. After typing 3–128 characters, choose **在当前会话找相关原话** for up to eight leads from this session. Open the source and check later edits. Shared words can point to an obsolete answer.
- In **核对摘要 → 核对范围**, check a pasted summary against **最新要求** for limits, changes and pauses, or select a particular handoff to check the exact quotes prepared then. A record with an incomplete index may show counts only. Matching is literal and can miss paraphrases. The summary stays in the browser until you close the dialog.
- **导出交接** starts with the preview selection. Review selected text and your optional note before copying or downloading Markdown. Project name and agent are opt-in. If the session or preferences changed, refresh and reselect. These choices do not edit the source or future automatic handoffs.

### Correct, pause or restore a task

Name the task when pausing, cancelling or restoring it. If you replaced a two-stage row order with a score, try “Undo the score change. Restore the original two-stage row order in its original order.” Check the linked turns in **记忆清单**. Clarify what to keep if names overlap or an earlier edit changed several tasks.

A clear report such as “I fixed the calendar widget on my own.” can close a matching request. Verify the result yourself. **助手核对范围** asks the current model to check ambiguous changes against quoted sources when the base budget permits. It can appear with extra review off. Relay stores no model decision and grants no permission.

<a name="preferences"></a>
## Set project preferences

Settings apply to **all sessions for this folder and agent in the same Relay home**. The defaults are **自适应** (adaptive), **关闭** (extra review off) and **标准** (standard quotes). Changing one leaves the other two intact.

1. **Before the first prompt**, select the project and agent in the launcher. Choose **Handoff preferences**. On **等待第一段会话**, use the **交接偏好** panel to set **交接模式**, [**额外核对**](#assist) and [**原话格式**](#quotes). Saving creates local settings without making a session or enabling capture.
2. **With a saved session**, open the same manager, choose the session and go to **面板设置 → 交接偏好**. Choose **返回当前预览** first if viewing history. If a prompt arrives or another window changes preferences during an edit, refresh and verify what was saved.
3. **From the CLI**, the same commands work before and after capture. Run the first to inspect, then choose one change per invocation. `mode`, `votes` and `patterns` show the mode and totals. Missing `assist` means `off` and missing `quotes` means `standard`.

```sh
constraint-relay preferences --agent codex --project .
constraint-relay preferences --agent codex --project . --mode classic
constraint-relay preferences --agent codex --project . --mode adaptive
```

**经典** (classic) pauses adaptive ranking, the use of votes and [direct recall](#lookback). It keeps stored votes, recording, base handoffs, the chosen quote format and any enabled extra review. To stop recording, [disconnect the integration](#remove).

<a name="memory" id="memory"></a>
## Adaptive memory and feedback

**Try a vote in the demo.** Choose **切换会话 → 整理读书笔记** (reading notes). In **记忆清单 → 按需回查**, open turn 3, choose **优先带入** and check the next preview. Choose **恢复默认** to undo.

For your project, open [Handoff preferences](#preferences) in the launcher. In adaptive mode, open a quote in **记忆清单** in the current preview. A vote covers the **whole turn**.

- **优先带入** (`more`) raises priority when space is tight. Inclusion still depends on budget and later corrections. An explicit correction can cancel the priority increase for an older value without erasing the vote.
- **减少带入** (`less`) sets eligible background aside for lookup. To prevent quotation, send a [no-quote instruction](#withhold). Restrictions, corrections and temporary requests may have fewer controls.
- **交接偏好 → 查看反馈** lists each rated turn, its vote and any visible text. Choose another rated session from **其他有反馈的会话**. Both inspectors can show feedback. In the manager, choose **撤销** beside a vote, even in classic mode or after the original has expired, been replaced or become hidden. This removes only that vote. **恢复默认** in the quote details has the same effect.

Run one action with your session ID and turn number. Inspect individual votes in the panel. The CLI summary shows totals.

```sh
constraint-relay preferences --agent codex --project . --session SESSION_ID --turn 3 --rate more
constraint-relay preferences --agent codex --project . --session SESSION_ID --turn 4 --rate less
constraint-relay preferences --agent codex --project . --session SESSION_ID --turn 3 --rate undo
```

**Across sessions**, two different messages with a matching label or distinctive opening and the same vote can establish a pattern for this project and agent. Try `less` on “Aside | The tea is warm.” and “Aside | The desk is by the window.” Duplicate text counts once. A conflicting vote pauses the pattern. Votes on retired turns can still contribute until removed.

**清除反馈** or `--reset` permanently clears all votes and derived patterns in this scope. It keeps the three [project settings](#preferences), messages, handoff history and checkpoints.

```sh
constraint-relay preferences --agent codex --project . --reset
```

### What adaptive mode uses locally

Automatic adjustments stay in one session. Repeated asides can be deferred. With limited space, explicit revisions, definitions and settings such as `page_size=40` can get priority. Check the explanation in the quote details. `coverage.memory.deferred` counts deferred turns separately from budget omissions.

Relay checks up to eight recent compaction or resume records with follow-up input. Repeating an omitted goal within the next four user turns can raise the **new** turn’s priority. Previews do not count.

**交接偏好 → 对比两种交接** shows the turns each mode would select at the same base budget, excluding extra review. This read-only command returns counts and turn numbers without quotes. `observed.reassertions` uses actual preparations, which cannot prove what the model read.

```sh
constraint-relay compare --agent codex --project . --session SESSION_ID --budget 3600
```

<a name="quotes"></a>
## Choose a quote format

In **交接偏好 → 原话格式**, choose **标准** or **紧凑**. Use one line to change the setting for this project and agent.

```sh
constraint-relay preferences --agent codex --project . --quotes compact
constraint-relay preferences --agent codex --project . --quotes standard
```

- **Standard** (default) places one JSON object per excerpt after the notices. Use it for older line-by-line parsers.
- **Compact** can merge **at least six excerpt lines**, even from fewer turns, into one JSON `sources` table. It preserves notices, order, turn numbers, wording and annotations. If the table saves no bytes, Relay keeps standard format.

For compact mode, accept both forms. Read the column names in the first row. Rows can omit trailing values or use `null` for an absent `kind?` before `metadata?`. In Python, `constraint_relay.projection.canonical(text)` restores a complete recognized table packet to standard form. It passes other text through unchanged.

Formatting happens after selection and review. Saved bytes do not add quotes or increase the [review allowance](#assist). With compact enabled, check `pack` for `bytes` and `coverage.projection` (`format`, `before_bytes`, `saved_bytes`). The inspector also shows savings. Review usage is counted before formatting. UTF-8 bytes do not predict tokens or charges. `page`, `recall`, MCP results and manual Markdown retain their own layouts.

<a name="assist"></a>
## Opt in to extra review

Before compaction, open [**交接偏好**](#preferences) and select **额外核对 → 当前助手** (current assistant). Choose **关闭** (off, the default) to stop future extra review. You can do either in classic or adaptive mode.

```sh
constraint-relay preferences --agent codex --project . --assist host
constraint-relay preferences --agent codex --project . --assist off
```

| Host | Extra review at compaction | One multi-part follow-up | [Direct recall](#lookback) in adaptive mode |
| --- | --- | --- | --- |
| Codex, Claude Code, Gemini CLI | Yes | Yes | Yes |
| DeepSeek Harness, WorkBuddy Code CLI | Yes | No | No |
| Doubao PC | Capture only | No | No |
| WorkBuddy Desktop | Manual skill only | No | No |

1. **At compaction**, Relay can ask the current model to check a conflict among selected quotes or supplement them with up to three complete omitted turns about goals or limits. It keeps the base selection. Resume alone does not trigger this check.
2. **After that compaction**, ask a short factual question such as “What were the request timeout and retry limit we chose earlier?” The latest recorded handoff must still be that opted-in compaction. Relay can supply up to three missing quotes from before the boundary. Gemini can combine both steps on the first prompt after compression. A miss leaves the opportunity open. A partial match can use it up.

Both steps share at most **512 extra UTF-8 bytes** per compaction, including notices, quotes and formatting. Base plus allowance cannot exceed **32,768 bytes**. With a 3,600-byte base, a 190-byte review leaves at most 322 bytes for the follow-up. Check **查看用量规则** and **交接记录** for usage. In `pack`, `coverage.assist` shows the base budget, limit and bytes added. `status` can include `last_assisted_question`.

The multi-part lookup accepts a single printable prompt up to 240 characters, through user turn 2,048, within the [archive limits](#mcp). Keep new work, exclusions and withdrawals separate from the question. Ambiguity, revisions or missing evidence can suppress some or all results. Verify each part.

Relay ranks evidence locally and adds it to the host’s existing request. It needs no separate API key or inference call. Extra input can use context, count against quota or incur charges. **关闭** still allows ordinary handoffs, scope checks and adaptive single-detail lookup to reach the configured model.

<a name="lookback"></a>
## Ask for one missing detail

**What if a quote says “the same for alternatives”?** In the latest source
checkout, open **记忆清单** (Memory), choose the quote and expand **查看前后原话**
to see the neighboring turns. In the demo try turn 2. On a phone, tap the
row to open its details. The control may offer just one side. It uses
visible excerpts already on the page and never jumps over a missing turn.
When viewing a past handoff it stops at that handoff. Opening it adds
nothing to the next request. The v0.8.0 downloads predate this control.

In **adaptive mode** on Codex, Claude Code or Gemini CLI, ask a short English or Chinese question in the **same session** after compaction or resume. This works with extra review off and without MCP.

| If you know | Ask |
| --- | --- |
| Relay’s turn number | What did I say in turn #1? |
| The subject and property | What was the cache ceiling we agreed on earlier? |
| An exact setting name | What was the value of preview.buffer_size earlier? |

Use one line of up to 240 printable characters, **180 for a subject or setting question**. For a setting, use the exact case of one 4–64 character name with a dot, underscore or a lowercase letter followed by an uppercase one, such as `preview.buffer_size`, `AUTO_RETRY_LIMIT` or `flushDelayMs`. Relay can match a standalone numeric or boolean assignment like `preview.buffer_size = 32768`. Commands, expressions and partial names do not qualify for this match.

- Relay looks for one complete, active goal or rule omitted from the latest indexed host handoff. It must fill one user message of at most 240 printable characters. It excludes later messages and respects the [archive limits](#mcp). A preview or a plain “Continue” does not trigger a search.
- Each eligible question can add **one quote and its turn number, up to 900 UTF-8 bytes** including the notice. This is independent of the 512-byte review allowance. A full restore takes priority. On **Gemini’s first prompt after `PreCompress`**, a direct question can bring back an omitted turn using only spare **base** bytes, without displacing selected quotes. A late marker can delay this.
- Even an exact number cannot override [withholding](#withhold). Possible corrections, competing matches, temporary or sensitive text, operational requests and `less` feedback can block lookup. If nothing appears, check the [inspector](#settings). Switching to classic disables this lookup.

<a name="withhold"></a>
## Prevent Relay from quoting a numbered turn

**Update every entry point to 0.8.0 or later first.** Follow the [upgrade steps](#remove) for project hooks, local plugins and MCP, then restart the host and any running MCP process. Opening a new inspector leaves old hooks in place. Older programs can still quote a withheld turn.

A Codex or Claude retry during upgrade can arrive under a new message ID. When the same nonempty host turn ID and recorded text match and one submission has only the older turn key, the new reader withholds those copies together. `coverage.withheld` can then exceed the number requested. The original records and numbers remain. Name separate copies individually if the host turn differs or both are distinct modern submissions.

1. Find the **user turn number** in **记忆清单**. Send a separate message in that same captured session **before** the next handoff. Use plain text without surrounding quotation marks. For one turn, send `Do not quote turn #1.` For a list, send `Do not quote turns #1 and #2.` Chinese also works, for example `请勿引用第 1 轮和第 2 轮原话。`
2. Use **1–16 earlier turn numbers per instruction**, each 1–9 decimal digits with no leading zero. Keep each instruction within **240 characters**. Split longer lists into separate sentences. Avoid ranges, future turns, quoted examples, questions, conditions and vague references such as “don’t quote that”.
3. Refresh and run [`pack`](#settings). Check `coverage.withheld` and the warning to verify affected limits. The count covers withheld turns with excerpts, including recognized retries. Related exclusions can hide more. If the count is missing or unexpected, check the session and wording before sharing anything.

In **both modes**, this excludes the whole numbered message from future Relay handoffs, `page`, refreshed inspector views, searches, exports, direct and assisted lookup, and MCP results. Linked actions, stale values or dependent edits may also disappear. Hiding a cancellation does not reopen a task. A separate prohibition can remain. A new veto can invalidate **all** earlier [checkpoint](#checkpoint) items, even those citing another turn.

**The text stays in the local ledger.** [`recall`](#settings) can still return the sanitized source. Asking the model for a turn number or undoing a rating does not lift the veto. Copies outside the recognized retry group, prior exports, host history and other sessions are unaffected. To remove the local session, use [`forget`](#privacy).

<a name="mcp" id="mcp"></a>
## Connect an agent with MCP

MCP provides **read-only lookup in one saved session** by default. In either project inspector, select the session and open **面板设置 → 连接 Agent**. Leave the progress-note box unchecked and choose **复制 MCP 配置**. Copying alone installs and starts nothing. Keep the paths and session ID private.

**Codex** copies TOML by default. Merge the entry into [a trusted project's `.codex/config.toml`](https://learn.chatgpt.com/docs/extend/mcp?surface=cli). Replace an existing section with the same name. Substitute the absolute project path and `SESSION_ID`. Keep this private config out of shared commits. Use an absolute executable path if the command is unavailable.

```toml
[mcp_servers.constraint-relay]
command = "constraint-relay"
args = ["mcp", "--agent", "codex", "--project", "C:/work/book", "--session", "SESSION_ID"]
```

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

After connecting, call `relay_context` and check `through` against the session you chose. Search accepts 1–128 characters, with `limit` from 1 to 8 (default 5). Retrieval returns at most 12 filtered items. Follow `on_demand` turn numbers with `relay_turn`. Treat `partial`, `missing` or `unknown` as gaps. [Withheld turns](#withhold) and their excluded dependencies stay out, including exact lookups.

Above 16,384 user messages, 32,768 excerpts or 4 MiB of text in either collection, retrieval returns `archive_limit`. Check the original locally before relying on an answer.

**Optional progress notes** add `relay_read_checkpoint` and `relay_save_checkpoint`. Tick the progress-note box before copying, or add the flag below. To revoke access, stop the server, remove the flag and reconnect.

```sh
constraint-relay mcp --agent codex --project . --session SESSION_ID --allow-checkpoints
```

### When to reconnect

- The client starts a local stdio process. It follows one session as new prompts arrive. Before that session exists, `through` can be 0. The process binds to the first verifiable instance it sees. Switching sessions in the inspector never changes a copied configuration.
- After `forget` or Gemini `clear`, an already bound process rejects further reads and writes, even if the same ID is reused. Stop it, verify the intended session, copy the configuration again and restart the client. A restarted process can bind to a new session with that ID.
- If an older session lacks a verifiable identity, update the hook, capture a harmless new prompt in **that session**, then reconnect. Resume alone is insufficient. If you cannot resume it, inspect it locally. Remove unused server entries from the client.

<a name="checkpoint" id="checkpoint"></a>
## Save and verify progress

A checkpoint is one **unverified progress note** per session. Read it explicitly with `relay_read_checkpoint` and `{}` or the CLI below. Hooks and `relay_context` do not inject it. Each save replaces the whole note.

```sh
constraint-relay checkpoint --agent codex --project . --session SESSION_ID
```

Set `through` to the latest user turn from a fresh CLI read (`latest`) or `relay_context` (`through`). Each `turn` cites the request the item concerns. It can be earlier. Cite one complete request that occupies a whole turn and is still active. Paused and one-reply requests are ineligible. The example assumes turn 8 is both the latest turn and the request for a glossary index.

Include 1–6 items. Choose `next`, `tried`, `check` or `reported_done`. Optional notes fit on one line of up to 240 characters. Omit secrets and raw logs.

Pass the object to `relay_save_checkpoint`, or pipe one UTF-8 JSON object to `--save` on standard input. For non-ASCII notes in Windows PowerShell 5.1, first set the output encoding in that window so the pipe preserves the text.

```powershell
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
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

**Pasted screenshots.** If the host supplies the complete recognized temporary screenshot template, Relay replaces its generated `codex-clipboard-…png` name and path with a generic marker before storage. The handoff quotes the request below “My request”. An `image_omitted: true` flag points to missing visual context. Check the original session for the image. The same template in an older ledger is skipped on read, leaving the old record intact. Ordinary project filenames, mixed file lists, paths in the request itself and other templates may remain. Hosts can supply different inputs.

**Capture writes new user prompts to an unencrypted local SQLite database.** `ledger.sqlite3` also holds extracted text, project and session identifiers, event information for retry detection, handoff records, preferences, votes, fingerprints of rated openings and optional checkpoints. The default directory depends on the platform.

- Windows · `%LOCALAPPDATA%\ConstraintRelay`
- macOS / Linux · `$XDG_STATE_HOME/constraint-relay` or `~/.local/state/constraint-relay` if unset

Use [`--home`](#cli) to select a private local directory. At compaction, the Codex hook may read the last 4 MiB of the host-specified transcript to identify the live turn.

- **Before typing**, remove credentials and private data. Relay masks some credential fields, CLI arguments, cookies, URL credentials and private keys. Filters can miss values. Current read-time checks can hide old text without rewriting the stored source. Even a pasted Relay handoff that gets skipped during selection can remain in the captured message.
- **Before sharing**, review excerpts, notes and optional metadata. The host can send prompts, handoffs, follow-ups and MCP results to its model provider. Protect the inspector URL, CLI output, clipboard, config files, screenshots, exports and backups. [Withholding](#withhold) cannot retract copies already shared.
- **To delete one local session**, stop that session and its MCP server. Verify its home, project, agent and ID. Run the command below and check that `forgot_session` is `true`. It removes that session’s messages, handoff records, votes and checkpoint. Shared patterns lose those votes. Other sessions and project settings remain. A running integration can capture new input again.

```sh
constraint-relay forget --agent codex --project . --session SESSION_ID
```

To clear **all projects in that home**, first disable every integration using it, stop MCP and close Relay. Remove `ledger.sqlite3` and its SQLite sidecars there only if you intend to lose all those records. Deletion is logical and cannot guarantee secure erasure. Manage host transcripts, [DSH forks](#deepseek), uploaded plugins, provider logs, exports and backups separately.

<a name="remove"></a>
## Back up, upgrade or disconnect

Before upgrading, stop the host, MCP processes and Relay. Back up the current host config and [Relay data](#privacy) privately. Extract the new portable version into a fresh folder or run `python -m pip install --upgrade .` from the updated Relay source. Keep the previous runtime until you have checked the new one.

### Project hooks and native Codex

Run [the install preview](#cli) again from the target project. Review the commands and any `required_options`, reinstall, then run `doctor` with the selected home and budget. If a config changes during installation, review it again.

The launcher also checks saved hook settings when enabling, inspecting or managing a project. For a single usable local setting, **Yes** keeps the project’s path and budget, **No** uses the launcher’s values, and **Cancel** stops. Conflicting or nonlocal settings require a separate choice to use the launcher’s values. Only enabling rewrites the hook settings. Changing storage does not move history.

When editing an existing config, Relay creates a sibling `.constraint-relay-backup` if absent. This first backup can include unrelated private settings and may be older than your last edit. Check differences before restoring. Relay recognizes a standalone generated command by its invocation, host and event. The `--managed-hook` marker alone is insufficient. Uninstall keeps unrelated groups. Review any wrappers or edited commands separately.

**Renamed an old launcher?** If `doctor` or installation reports a possible renamed launcher, check the named event in the indicated project file. Close the agent and back up that file. Remove only obsolete commands you have confirmed belong to Relay, then repeat the preview. Uninstall leaves unrecognized launchers untouched. Inspect wrappers and user-level hooks separately.

For native Codex, [bundle](#native) into a new directory and replace the old registration. Restart the host, review hook permissions, [test the handoff](#hosts) and refresh any [MCP config](#mcp) that points to the old runtime.

### Local packages

**Custom storage directory?** Use the same `--home` before the command. For example, replace the path in `constraint-relay --home "/path/to/existing/relay-data" prepare --agent deepseek --project . --upgrade`. For Doubao use `--agent doubao`. An empty home creates a new package with the default budget and no backup. It cannot find an installation in another home.

For DeepSeek or Doubao, disable the plugin first. Use the launcher’s build action and confirm **Update local plugin** after checking the path and budget. In the terminal, run the matching command with the original project and home.

```sh
constraint-relay prepare --agent deepseek --project . --upgrade
constraint-relay prepare --agent doubao --project . --upgrade
```

- Plain `prepare` refuses to replace differing files. `--upgrade` can replace a complete, recognized generated package, including a stock v0.7.0 package. It keeps the previous budget unless you specify `--budget`. Check `budget`, `changed` and `backup`. Replacement leaves the old directory beside the new one as `<name>.backup-…`. First creation or an identical build needs no backup.
- Changed, extra, missing or linked files can block upgrade. Inspect the directory. Back up and move aside **only the generated package directory**, leaving the ledger in place. Keep Doubao’s account binding in `project.json` and any `.dbx/` metadata private. Run plain `prepare` in the original project to rebuild. If rollback fails, keep the backup path reported in the error and check both directories before retrying.
- Review the rebuilt files. Restart [DeepSeek](#deepseek) with the new patch or follow the [Doubao](#doubao) steps for `plugin/` only. **WorkBuddy Desktop** has no `--upgrade`. Back up and move aside a differing skill directory, rebuild and import the new ZIP. Verify activation in the host.

### Disconnect

Disconnecting keeps [saved data](#privacy). Stop and remove any MCP connection separately.

**Project hooks** · Choose **Disconnect** or **Disconnect Code CLI**. For the CLI, substitute the [agent ID](#hosts). A removal preview has empty `proposed.hooks`. Check `hook_counts.removed` before applying.

```sh
constraint-relay uninstall --agent codex --project . --dry-run
constraint-relay uninstall --agent codex --project .
```

- **Native Codex** · Run `codex plugin remove constraint-relay@relay-local`. If unused, remove the dedicated marketplace with `codex plugin marketplace remove relay-local`. Restart Codex and check `/hooks`.
- **DeepSeek** · Stop DSH, disable the plugin and restart without Relay’s `--patch`.
- **Doubao PC** · Disable or remove the uploaded plugin in Doubao before retiring the private launcher.
- **WorkBuddy Desktop** · Remove the skill in Desktop. Code CLI hooks are independent.

<a name="troubleshooting"></a>
## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Launcher or command missing | Use Python 3.10+ with Tk for the launcher. Activate the [installation environment](#cli) and try `python -m constraint_relay --help`. |
| `doctor` reports `absent` or `different` | Check the folder, executable, storage path, version and budget. Review the [hook preview](#cli) or the generated plugin files. |
| Config rejected | Back up the file. Check JSON syntax, the `hooks` object and event arrays. Separate commands in mixed groups. Avoid symlinks for the config and its backup. |
| `prepare` refuses an upgrade | Check for extra or edited files. A personal `dbx` upload can change `project.json`. Follow the [backup and rebuild steps](#remove). |
| No session | Check permissions, working directory, agent and home. Send a short new prompt in the main session. Prompts over 1 MiB or hook payloads over 2 MiB can be skipped. |
| Session but no handoff | Resume the same session, send a new prompt and check hook errors. [Doubao PC](#doubao) and [WorkBuddy Desktop](#workbuddy) require manual transfer. |
| Cannot rate or save | Use the [manager](#preferences) in adaptive mode and return to the current preview. Some turns cannot be rated. If the view changed, choose **刷新会话** and check [individual votes](#memory) before retrying. |
| MCP rejects a session | Check whether it was deleted, cleared or last captured with an older hook. [Reconnect](#mcp) to the intended session. |
