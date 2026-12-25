# Constraint Relay 0.6.0 · Setup & troubleshooting

[README](../README.md) · [简体中文](guide.zh-CN.md)

[Setup](#install) · [Choose a host](#hosts) · [Native Codex](#native) · [DeepSeek Harness](#deepseek) · [Doubao PC](#doubao) · [WorkBuddy](#workbuddy)

[Inspector & CLI](#settings) · [Privacy](#privacy) · [Removal](#remove) · [Troubleshooting](#troubleshooting)

<a name="install"></a>
## Set up Relay

Choose **Try disposable demo** to explore sample sessions without changing a project. Before recording real prompts, review [what gets stored](#privacy).

- **Windows x64** · [Download the 0.6.0 preview](https://github.com/mhtTxd1/constraint-relay/releases/download/v0.6.0/ConstraintRelay-0.6.0-windows-x64.zip) ([SHA-256](https://github.com/mhtTxd1/constraint-relay/releases/download/v0.6.0/ConstraintRelay-0.6.0-windows-x64.zip.sha256)). The app is unsigned. Extract the entire ZIP to a permanent folder. Run `ConstraintRelay.exe` there. Keep the whole directory together, including supporting files. Hooks need it after setup.
- **Source** — Extract the [source ZIP](https://github.com/mhtTxd1/constraint-relay/archive/refs/heads/main.zip) or clone the repository. Use Python 3.10+ with the standard library’s `tkinter`. From the repository root, double-click `Launch.cmd` on Windows, run `bash Launch.command` on macOS/Linux, or run `python -m constraint_relay setup` on any platform. Use `python3` where needed.

Click **Browse…** and choose the exact folder where you start the agent. Select the agent and follow [its setup steps](#hosts). Keep the launcher open while using its demo or inspector. Installed hooks run independently.

Ctrl+O selects a folder, Ctrl+D opens the demo and Ctrl+L switches languages. On macOS you can use ⌘ instead of Ctrl. Use the arrow keys to change agents and Tab to reach their actions.

<a name="cli"></a>
### Terminal installation

With Python 3.10+, [download the wheel](https://github.com/mhtTxd1/constraint-relay/releases/download/v0.6.0/constraint_relay-0.6.0-py3-none-any.whl) and run `python -m pip install ./constraint_relay-0.6.0-py3-none-any.whl` from the download directory.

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

[Download the desktop skill ZIP](https://github.com/mhtTxd1/constraint-relay/releases/download/v0.6.0/ConstraintRelay-0.6.0-workbuddy-skill.zip) ([SHA-256](https://github.com/mhtTxd1/constraint-relay/releases/download/v0.6.0/ConstraintRelay-0.6.0-workbuddy-skill.zip.sha256)) or choose **Build desktop skill** → **Open folder**. The CLI equivalent is `constraint-relay prepare --agent workbuddy --project .`.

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

The inspector uses Chinese labels. Copy the session ID from **面板设置**. Press Ctrl+K or ⌘K, then use the arrow keys and Enter to jump to a quote. A late Gemini CLI compression marker can delay a handoff. A clear event archives prior records under a separate ID.

### When the current agent reviews a change

Relay can resolve a standalone correction like “Export as PDF.” followed by “Actually, use Markdown instead.” The older quote stays searchable. When possible, Relay keeps quotes that also contain an unrelated task.

**助手核对范围** marks a comparison for the current model. Relay links some informal format corrections and technical choices from the last eight turns. Spare space can carry up to three cues, each citing up to four earlier turns. All cited turns must fit. Quotes take priority. Relay makes no separate model call and saves no inferred decision. Clarify the target if a change is ambiguous.

For an explicit withdrawal inside a longer request, Relay can also suggest **one comparison between already selected excerpts**. It checks up to 48 selected turns for a shared phrase. Only spare bytes can carry this hint. It cannot pull another quote into the handoff, remove an earlier restriction or grant permission. A match can be wrong, and an old request can still appear alongside its correction.

<a name="privacy"></a>
## Storage and deletion

To identify a live turn during Codex compaction, Relay may read the last 4 MiB of the transcript indicated by the host. A session deletion is logical and cannot guarantee secure erasure. Keep exported Markdown private.

When capture is active, Relay stores new prompts in **unencrypted** `ledger.sqlite3`, scoped by working directory, agent and session. Redaction can miss secrets. Automatic and manually shared excerpts may reach your model provider. Protect CLI output, screenshots and backups too.

- Windows · `%LOCALAPPDATA%\ConstraintRelay`
- macOS / Linux · `$XDG_STATE_HOME/constraint-relay` or `~/.local/state/constraint-relay` if unset

End the session before deleting its local records. Confirm `forgot_session: true`.

```sh
constraint-relay forget --agent codex --project . --session SESSION_ID
```

To clear one storage directory’s records, disable all hooks and plugins using it, close Relay and remove `ledger.sqlite3` and its SQLite sidecars there. This affects every project sharing that database.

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

**Upgrade** — Close the host and Relay, back up config and data, then extract the new build or run `python -m pip install --upgrade .` from updated source. Reapply hooks or rebuild and reload the relevant package. Use a fresh directory for a native Codex bundle. Verify before retiring the old runtime. Disconnecting leaves [saved prompts](#privacy) intact.

<a name="troubleshooting"></a>
## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Launcher fails or Tk is missing | Use Python 3.10+ with Tk support or use the terminal installation. If the CLI is missing, activate the installation environment and try `python -m constraint_relay --help`. |
| `doctor` reports `absent` or `different` | The expected files or hooks are missing or differ. Check the project, executable, storage path, version and budget. Compare a hook dry run with the config, or inspect the generated DeepSeek or Doubao files. |
| `prepare` refuses to overwrite a package | Review changes and back up the whole directory before moving it aside. A personal `dbx` upload can update `project.json`. Preserve the account binding and `.dbx/` metadata. |
| No session | Verify host approval, working directory, agent and storage path. Submit a fresh main-session prompt. Earlier messages are not imported. |
| Session but no handoff | For automatic handoffs, resume the same session, send a new prompt and check host errors. [Doubao PC](#doubao) and [WorkBuddy Desktop](#workbuddy) require manual transfer. |
| Config rejected | Back up the file. Check JSON syntax, the `hooks` object and event arrays. Separate unrelated commands from managed groups. Linked configs are refused. |
