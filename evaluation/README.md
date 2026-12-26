# Reproducing the evidence

## 0.8 corrections, compact formatting and follow-up latency

[Reader exercises and local scoring](blind08/results.md#run) · [中文解读](blind08/results.md#zh) · [Review](../docs/review.md#release-08) · [中文评测](../docs/review.zh-CN.md#release-08)

Use a full checkout for the archived inputs. The three commands below use synthetic data. Only the token estimate needs `tiktoken` (0.14.0 in this run) and a cached `o200k_base` vocabulary. Run timings on an idle machine.

```sh
python -IB evaluation/reopened_cycles.py
python -IB evaluation/quote_projection.py
python -IB evaluation/long_followup.py --sizes 64 250 1000 2047 --repeats 5
```

- The first check enumerates 5,848 valid reopen and close sequences in English and Chinese. The sequences share templates and are correlated.
- [Quote validation](results/quote-projection-0.8.json) reconstructs the standard packet, checks the original excerpts and estimates the token count of the handoff only.
- [Cold process timings](results/long-followup-0.8.json) pair the current hook with v0.7.0. The English and Chinese cases deliberately repeat overlapping topics. The mixed case also includes unrelated messages.
- [Client probes](results/host-probes-0.8.json) use the Codex, DeepSeek and CodeBuddy commands below. The Codex repeat case uses `--history short`, direct lookup uses split history and MCP uses the default connection settings. The output includes the fourth prompt of each CodeBuddy run and omits random session IDs.

### Does working code survive compaction?

[Two coding exercises](blind08/coding/README.md) · [中文](blind08/coding/README.md#zh) ·
[Experiments with the space saved by compact formatting](blind08/refill/README.md)

```sh
python -IB evaluation/blind08/coding_tasks.py
python -IB evaluation/blind08/coding_tasks.py --long
python -IB evaluation/blind08/refill.py
```

These checks use the published source from Git history. They reproduce the
handoffs and check the archived results without executing any submitted
solution. An optional [separate runner](blind08/coding/README.md#run)
also checks the actual outputs of all 192 implementations.

### Does the Windows package keep sessions separate?

Use a trusted, fully extracted [v0.8.0 Windows x64 archive](https://github.com/mhtTxd1/constraint-relay/releases/tag/v0.8.0).
Check the ZIP against the release checksum. The [recorded hash](results/windows-concurrent-0.8.json)
is for the executable inside it. Keep the adjacent runtime files in place.

```powershell
python -IB evaluation/concurrent_hooks.py --exe "C:\path\to\ConstraintRelay.exe" --turns 600 --period 30 --workers 2
```

Two workers used one temporary ledger, two projects with spaces and Chinese
characters, the same session identifier and six agent formats. Each process
handled one CLI invocation. These are normalized test events, including
synthetic Doubao capture. They do not launch six clients. Doubao has no
automatic restore here. One project used compact quotes and host review
for the five other formats. The base handoff limit was 1,150 bytes.

- All 7,200 turns remained in order after 432 duplicate submissions. Of
  the original submits, 7,160 returned no added text. The other 40 were
  Gemini's first prompts after simulated compression.
- All 200 restores and 12 final previews kept their own marker, omitted
  all other markers and excluded a withheld test phrase. The retained
  ledger passed SQLite integrity and foreign key checks.
- Median wall time including process startup was 88.5 ms across 7,632
  hooks without a handoff and 233.0 ms across the 200 handoffs. The 95th
  percentiles were 122.7 and 329.3 ms on this machine. Timing varies with
  disk, process load and security software. Omit the last three switches
  to run a short smoke test.

Windows 并发回放只使用临时目录。两组项目共享同一个本机数据库，六种输入格式
复用同一个会话标识。7,200 条记录和 432 次重试后没有重复记账。200 次交接和
12 次最终预览都没有串入其他范围的标记，也没有带出禁引文字。这是模拟钩子事件，
真实客户端的验证范围见[评测记录](../docs/review.zh-CN.md#release-08)。

## 0.7 local adaptation and retrieval

Use a full Git clone with Python 3.10+ and the original history. Historical comparisons use `git archive` at fixed commits and current code from your checkout. The scripts below use synthetic messages. [Results and limitations](../docs/review.md#adaptive) · [中文](../docs/review.zh-CN.md#adaptive)

```sh
python -B evaluation/context_holdout.py --suite everyday --target first-compare
python -B evaluation/context_holdout.py --suite everyday --target modes
python -B evaluation/context_holdout.py --suite unseen --target modes
python -B evaluation/explicit_questions.py --suite all
python -B evaluation/topic_search.py
python -B evaluation/paired_hooks.py --repeats 7
```

- `modes` compares 0.6, the current Classic setting and adaptive selection at each fixture's original budget. Add `--budget 900` or `--budget 3600` to hold that budget fixed. The [first](results/context-0.7-first.json) and [second](results/context-0.7-second.json) candidates were frozen separately. The [final comparisons](results/context-0.7.json) include cases used to change the policy. They are regression checks. No manual feedback was supplied.
- `explicit_questions.py` compares the earlier lookup at `e8e79f0` with the current prompt hook after omitting a known source. [The last new set](results/questions-0.7-confirmation.json) tests abstention as well as hits. [Topic search](results/topic-0.7.json) checks a different, explicitly requested operation. It often returns leads even when no answer is available.
- [Hook timings](results/hooks-0.7.json) include process startup on each invocation. The script alternates versions and excludes warm-up. Run on an idle machine.

### What reached the host?

```sh
python -B evaluation/coverage_stages.py
python -B evaluation/reassertions.py
python -B evaluation/assist_cost.py --tokens off
python -B evaluation/explicit_questions.py --suite all --target assisted
```

- [Coverage by stage](results/coverage-0.7.json) distinguishes a locally captured turn, an extracted span, an active requirement and its actual inclusion. [Reassertions](results/reassertions-0.7.json) isolate the effect of consulting an earlier handoff receipt. Each repeated message is also present in the control.
- [Cost](results/assist-0.7.json) replays the same cases in separate ledgers, with and without host assistance and with 512 more bytes for ordinary selection. [Single-detail replay](results/assist-single-0.7.json) reports any fact that already appeared in the compact packet separately. An abstention refers to the output on the later question.
- All scripts can run without a model. To reproduce token estimates, install `tiktoken==0.14.0` in `.cache/assist-cost/deps` and populate `.cache/assist-cost/encodings` with the public `o200k_base` vocabulary before the offline run. The two setup commands below require network access. No prompts are supplied.

```sh
python -m pip install --target .cache/assist-cost/deps tiktoken==0.14.0
python -c "import os,sys; sys.path.insert(0,'.cache/assist-cost/deps'); os.environ['TIKTOKEN_CACHE_DIR']='.cache/assist-cost/encodings'; import tiktoken; tiktoken.get_encoding('o200k_base')"
python -B evaluation/assist_cost.py --tokens local
```

### Rebuild the reader packets

```sh
python -B evaluation/handoff_trials.py --dataset check
python -B evaluation/handoff_trials.py --dataset check --batch 1
python -B evaluation/handoff_trials.py --dataset check --matched --batch 1
python -B evaluation/check_reader_results.py
```

`check_reader_results.py` rebuilds all 110 inputs for the retest and fresh cases, checks hashes and costs, and verifies the arithmetic for the original scores and second pass. Pass `--tokens` to recount tokens with the local cache. It cannot judge the answers.

Use `--dataset first` for the development set. Without `--batch`, the script emits the assignment and packet hashes. Add `--tokens` for local tokenizer estimates. For the four main batches, give each reader one batch numbered 1–4. The post hoc matched control uses its own reader and one batch. All prompts, quoted messages and questions are fictional.

1. Each reader answers in the question's language, from that item's evidence only. Ask for a concise answer with turn numbers where possible. If a detail is missing, the reader should say so and still answer any supported part. No tools or source files. Keep each reader isolated from the others and the reference answers.
2. Shuffle answers and conceal settings. Grade the two prewritten facts in their listed order. A bit of 1 means the response supplies the requested fact. Accept accurate paraphrases. A missing fact, a superseded proposal or an incomplete answer gets 0. The original graders saw the facts and answer. A second pass on the fresh set included the question, grouped five shuffled replies per trial and split the trials between two new graders. See `review` in [the fresh results](results/reader-check-0.7.json).
3. [Initial attempt](results/reader-first-0.7.json) used the pre-lookup implementation at `964e1b2`. [Development retest](results/reader-retest-0.7.json) and the fresh test use `9fb8cb6`. The reader responses and judgments are recorded observations. Rebuilding the inputs verifies their hashes. It does not generate the same responses or scores. [Interpretation and limitations](../docs/review.md#reader-trials) · [中文](../docs/review.zh-CN.md#reader-trials)

### Optional local Codex checks

Supply a trusted standalone Codex CLI executable. The probes use an isolated home and temporary projects with scripted loopback responses, no user credentials or live model. Review the commands first. The hook probes enable the generated test hook in those disposable projects only.

```powershell
$bin = (Get-Command codex).Source
python -IB evaluation/codex_recall_smoke.py --codex-bin $bin
python -IB evaluation/codex_native_lookback.py --codex-bin $bin
python -IB evaluation/codex_repeat_smoke.py --codex-bin $bin --history short
python -IB evaluation/codex_repeat_smoke.py --codex-bin $bin --history split
python -IB evaluation/codex_assist_smoke.py --codex-bin $bin
python -IB evaluation/codex_question_smoke.py --codex-bin $bin
python -IB evaluation/codex_mcp_smoke.py --codex-bin $bin
```

- The first command seeds Relay before the submit hook. The second sends six turns through Codex app-server, invokes native compaction and checks the next outbound request. [Recorded cases](results/lookback-0.7.json) use split history. On the tested CLI, `--history short` and `--history oversized` are negative controls that fail the setup checks when the host retains the quote or a turn exceeds the capture limit.
- [Repeat](results/repeat-wire-0.7.json) checks two native compactions. [Assist](results/assist-wire-0.7.json) and [compound question](results/question-wire-0.7.json) compare actual outbound developer messages and request counts with the switch off and on.
- The last command uses dashboard-generated TOML with hooks off. Optional `--sharing true` and `--sharing false` exercise two client paths. [Results](results/mcp-0.7.json) check the exposed tool set and the returned source. The scripted service chooses the tool. See the [MCP discovery and cache requirements](https://modelcontextprotocol.io/specification/2026-07-28/changelog).

## 0.6 host checks and 0.7 rerun

The [0.7 rerun](results/host-probes-0.7.json) checks every previously published field from the [0.6 client measurements](results/host-probes-0.6.json). It includes the fourth prompt of each CodeBuddy run and omits generated session IDs.

Use a disposable checkout with Python 3.10+ and Node 24. First install the **test** CLIs into separate project-local folders. The plugin itself needs neither npm nor Node for basic project hooks. A package download needs network access. The probes use a scripted provider on loopback, with no model credentials.

```sh
npm install --prefix .cache/dsh-run --ignore-scripts --no-audit --no-fund @deepseek-ai/dsh@0.4.0-alpha.1
npm install --prefix .cache/codebuddy-run --ignore-scripts --no-audit --no-fund @tencent-ai/codebuddy-code@2.191.6
node --test tests/deepseek.mjs
python -IB -X utf8 evaluation/dsh_smoke.py
python -IB -X utf8 evaluation/workbuddy_smoke.py --control
python -IB -X utf8 evaluation/workbuddy_smoke.py
python -IB -X utf8 evaluation/workbuddy_smoke.py --auto --control
python -IB -X utf8 evaluation/workbuddy_smoke.py --auto
```

- The DSH probe requires the pinned headless CLI. It checks the actual requests, an automatic compaction, the registered manual command and seeded forks. The Web UI and the hosted chat product are outside this test.
- The CodeBuddy probe needs a non-root Linux user, Bubblewrap, a merged `/usr`, Node and Python in `/usr/bin`, and unprivileged user namespaces. On Windows it uses WSL Ubuntu. It runs the real CLI with a separate profile in a loopback-only network namespace. The control keeps an independent observer and omits Relay. The simulated provider can omit earlier requirements on purpose. Review the source before running the optional probes.
- `node tests/browser.cjs` checks the bilingual README demo steps as well as the inspector. With Playwright, Chromium and a Chinese font installed, `node tests/browser.cjs --screenshots` recreates the eight public images and their [manifest](../docs/screenshots.json) in a temporary demonstration session. It never opens an existing ledger.

## Earlier probes

Run these from the repository root with Python 3.10+ and Git. No install into your normal coding-agent profile is required. The dependency-selector probe also needs Node with TypeScript stripping support.

```powershell
python -m unittest discover -s tests -v
python -m compileall -q constraint_relay evaluation tests
git diff --check
python evaluation/scoped_revision_probe.py
python evaluation/probe_upstream_dependencies.py --download --output research/2026-12-16/jev_dependency_probe_results.json
```

The download option fetches five pinned public source files into a temporary directory and verifies their Git blob hashes before running the isolated selector harness. It does not install the upstream project or call its model backend.

For host probes, supply your local Codex executable. These probes use temporary projects, temporary CODEX_HOME directories and a loopback scripted provider; they do not use an account, credentials, or a paid model. They need a Codex version exposing the app-server hooks API (recorded version: 0.177.4). Different host versions may fail the lifecycle checks.

```powershell
$env:CODEX_BIN = (Get-Command codex).Source
python evaluation/codex_compact_lifecycle_probe.py --codex-bin $env:CODEX_BIN
python evaluation/codex_auto_compact_probe.py --codex-bin $env:CODEX_BIN
python evaluation/codex_native_goal_probe.py --codex-bin $env:CODEX_BIN
```

The Goals probe is inconclusive unless paired compact hooks and a following model request are observed. The scripted provider does not measure model compliance. Read RESULTS.md and each result file's limitations before interpreting numbers. The hand-written scope cases and dependency fixtures are development cases, not independent holdouts. Results may be rewritten by a run; review the diff before publishing.

Additional source-attribution and actual-tool probes:

```powershell
python evaluation/extraction_probe.py
python evaluation/source_boundary_probe.py
python evaluation/codex_tool_effect_probe.py --codex-bin $env:CODEX_BIN
```

The attribution probes use pinned revisions 4c52982 and dec501e; shallow clones must fetch those ancestors. The tool-effect probe uses an isolated danger-full-access thread solely for a fixed temporary-file writer. It requires both an actual successful allow control and a denied write, paired compact hooks, and denial delivery before reporting success. Its deny policy is constant: this is an integration test, not a product defense or a model-compliance result.

## Scoped action negative result

The additional action probe is Windows-specific: Python, PowerShell, a local Node/npm installation with npm.cmd, and an existing WSL Ubuntu distribution with Bash/Python are required. Supply a Linux jq executable readable/executable in WSL. Supply the obey checkout at 5e81830676bda2f5003aedddf7c60958bbf95ebd; the probe verifies its two source files against pinned Git blobs before execution. No packages or hooks are installed into ordinary profiles.

    python evaluation/scoped_action_probe.py --npm C:/path/to/node/npm.cmd --obey-source C:/path/to/obey --jq C:/path/to/linux-jq
    python evaluation/scoped_action_probe.py --npm C:/path/to/node/npm.cmd --obey-source C:/path/to/obey --jq C:/path/to/linux-jq --cases evaluation/fixtures/scoped_actions_challenge_v1.json --output research/2026-12-16/scoped_action_challenge_results.json

Rule files, HOME for the child Bash process, npm settings/cache and projects are isolated in temporary directories. Dependency-free mutations use --offline and --ignore-scripts. Node and jq executable hashes identify the recorded runtime. Setup is separate from the action run, which makes zero model calls.

Both source replay and stored state share a parser/checker to avoid weakening the replay baseline. The upstream arm executes a manually configured static rule, not automatic acquisition or the full product. Later challenges are authored counterexamples, not an independent holdout. No compaction or real-model behavior is measured here. Read research/2026-12-16/ACTION_GUARD_DECISION.md before interpreting outputs.

## Native skill freshness gate

    python evaluation/codex_skill_freshness_probe.py --codex-bin C:/path/to/codex.exe

This uses the same isolated Codex profile, temporary Git project and loopback provider as the lifecycle probe. It creates one fixture skill before host startup, invokes it, optionally changes its file, manually compacts, continues normally, and explicitly reinvokes it. Three controls include forced registry reload. It reports hashes and marker presence without publishing local paths or full model requests. The recorded Codex run did not reproduce stale replay: explicit reinvocation already read the current source. This is host behavior on a scripted summary, not model compliance or a Claude test.

## Execution-evidence freshness probe

```powershell
python evaluation/codex_execution_evidence_probe.py --codex-bin C:/path/to/codex.exe
git clone https://github.com/Team-Volt/codex-lcm.git .cache/codex-lcm-source
git -C .cache/codex-lcm-source checkout f0a3a92c4f11ae63b51989856472f24d0206321a
python evaluation/codex_execution_evidence_lcm_compare.py --codex-bin C:/path/to/codex.exe --node-bin C:/path/to/node.exe --lcm-root .cache/codex-lcm-source --case manual_omitted_unchanged --case manual_faithful_unchanged --case manual_faithful_relevant_change --case manual_faithful_unrelated_change --case manual_faithful_removed_input
```

The probes use temporary Codex profiles/projects, a loopback scripted provider, and a harmless offline checker; they make no paid or external model calls. Automatic compaction uses synthetic token usage. The LCM comparator verifies the checkout commit, replays captured hook payloads outside the Codex request, calls the documented `lcm_pack_context` path, then performs an extra raw-session lookup for diagnosis. It does not install LCM in an everyday profile or measure model selection/compliance. Read `research/2026-12-16/EXECUTION_EVIDENCE_PROTOCOL.md` and the case JSON before interpreting results.
