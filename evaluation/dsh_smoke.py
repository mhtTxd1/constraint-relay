"""Offline integration test for the installed DSH 0.4.0-alpha.1 and Node 24.

Run python -I -B -X utf8 evaluation/dsh_smoke.py [--keep] from this checkout.
Requires the existing CLI at .cache/dsh-run/node_modules/@deepseek-ai/dsh.
No install, account, external endpoint, model or host profile is needed.
"""

import argparse
from contextlib import closing
from hashlib import sha256
from http.server import BaseHTTPRequestHandler
import json
import os
from pathlib import Path
import shutil
from socketserver import ThreadingTCPServer
import sqlite3
import subprocess
import sys
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".cache"
CLI = CACHE / "dsh-run/node_modules/@deepseek-ai/dsh/lib/bin.js"
VERSION = "0.4.0-alpha.1"
PROMPTS = [
    "Always keep the cobalt marker 雪松 in every final report.",
    "Always keep the amber marker in documentation.",
    "Always keep the violet notes in the appendix.",
    "Finish the draft.",
]
# The two summaries deliberately contain none of the constraints. DSH's
# automatic compactor runs *inside* the third turn's pre-step waterfall.
PARENT_SCRIPT = ["answer", "answer", "summary", "answer", "summary", "answer"]
SCRIPT = PARENT_SCRIPT + ["answer", "answer"]
FORK = "session-seeded-control"
STUB = "loopback-fixture-only"


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


class Provider(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        requests = self.server.requests
        index = len(requests)
        size = int(self.headers.get("Content-Length", "0"))
        summary = self.headers.get("x-deepseek-harness-compact") == "1"
        if (self.path != "/v1/messages" or self.headers.get("x-api-key") != STUB
                or not 0 < size <= 2**20 or index >= len(SCRIPT)
                or summary != (SCRIPT[index] == "summary")):
            self.server.rejected = True
            self.send_error(400)
            return
        body = json.loads(self.rfile.read(size))
        requests.append((self.headers.get("x-deepseek-harness-session-id"), body))
        # Script usage to cross the configured 50k threshold by just five
        # tokens. A successful replacement must bring it back below 50k.
        usage = dict(input_tokens=50000 if index == 1 else 40, output_tokens=0)
        reply = f"Offline {SCRIPT[index]} {index + 1}."
        events = [
            dict(type="message_start", message=dict(id=f"msg_{index}", model="relay-script", usage=usage)),
            dict(type="content_block_start", index=0, content_block=dict(type="text", text="")),
            dict(type="content_block_delta", index=0, delta=dict(type="text_delta", text=reply)),
            dict(type="content_block_stop", index=0),
            dict(type="message_delta", delta=dict(stop_reason="end_turn"), usage=dict(output_tokens=5)),
            dict(type="message_stop"),
        ]
        data = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


# Guard the Node client as well as configuring the provider. Reject unexpected
# connections and child commands even if a plugin silently handles the error.
GUARD = r"""
const fs = require('node:fs'), net = require('node:net'), cp = require('node:child_process')
const { project, commands } = JSON.parse(fs.readFileSync(process.env.RELAY_CONFIG, 'utf8'))
const trace = row => fs.appendFileSync(__dirname + '/guard.jsonl', JSON.stringify(row) + '\n')
function deny(kind) { trace(['blocked', kind]); throw Error('Offline test blocked ' + kind) }
const endpoint = new URL(process.env.DEEPSEEK_BASE_URL)
if (endpoint.hostname !== '127.0.0.1' || !endpoint.port) deny('endpoint')
const connect = net.Socket.prototype.connect
net.Socket.prototype.connect = function (...args) {
  const opt = Array.isArray(args[0]) ? args[0][0] : args[0]
  if (opt?.host !== '127.0.0.1' || String(opt.port) !== endpoint.port || opt.path) deny('TCP')
  trace(['connect', opt.host, opt.port])
  return connect.apply(this, args)
}
const fetch = globalThis.fetch
globalThis.fetch = (input, opts) => {
  if ((input.url ?? String(input)) !== endpoint.origin + '/v1/messages') deny('fetch')
  return fetch(input, opts)
}
require('node:dgram').createSocket = () => deny('UDP')
const spawn = cp.ChildProcess.prototype.spawn
cp.ChildProcess.prototype.spawn = function (opts) {
  const item = Object.entries(commands).find(([, argv]) =>
    opts.file === argv[0] && JSON.stringify(opts.args) === JSON.stringify(argv))
  if (!item || opts.cwd !== project) deny('spawn')
  trace(['hook', item[0]])
  return spawn.call(this, opts)
}
for (const method of ['execSync', 'execFileSync', 'spawnSync']) cp[method] = () => deny(method)
require('node:module').syncBuiltinESMExports()
"""

# The first three invocations use the stock one-shot runner. Headless treats
# slash input as plain text, so only run four replaces that runner. Use DSH's
# actual registry, command service, message constructor and agent loop.
OBSERVER = r"""
import { appendFileSync, realpathSync } from 'node:fs'
import { createRequire } from 'node:module'
export const name = 'relay-smoke-observer'
const log = row => appendFileSync(new URL('./events.jsonl', import.meta.url), JSON.stringify(row) + '\n')

async function manual(ctx) {
  await ctx.get('loader').await()
  const cli = createRequire(realpathSync.native(process.argv[1]))
  const headless = createRequire(cli.resolve('@deepseek-ai/dsh-headless'))
  const { createUserMessage } = headless('@deepseek-ai/dsh-llm')
  const { installModelSelection } = headless('@deepseek-ai/dsh-agent')
  const options = {
    agentOptions: ctx.agentDefaultModel.currentSelection(),
    setup(scope) { installModelSelection(scope) },
  }
  const { agent } = await ctx.agents.resume({ ...options, resumeSessionId: ctx.headlessStartup.sessionId })
  await agent.whenIdle()
  const command = await ctx.commands.execute(agent, '/compact', [], AbortSignal.timeout(10000))
  if (command?.result.kind !== 'success' || command.result.sourceEventSeq === undefined)
    throw Error('No manual checkpoint: ' + JSON.stringify(command))
  agent.followup(createUserMessage({
    source: { kind: 'user' }, content: [{ type: 'text', text: ctx.headlessStartup.task }],
  }))
  await agent.whenIdle()
  await ctx.sessions.flush(agent.session)

  // Use a real persisted fork, then close its writer and adopt it again.
  // Neither of these two new prompts should reach the Relay ledger.
  const id = process.env.RELAY_FORK
  const data = await agent.session.readonlyView().fork(id, { at: agent.session.seq - 1 })
  for (const phase of ['initial', 'resumed']) {
    const child = phase === 'initial' ? await ctx.agents.createFromData(data, options)
      : await ctx.agents.resume({ ...options, resumeSessionId: id })
    await child.agent.whenIdle()
    child.agent.followup(createUserMessage({
      source: { kind: 'user' }, content: [{ type: 'text', text: 'Test the ' + phase + ' fork.' }],
    }))
    await child.agent.whenIdle()
    await ctx.sessions.flush(child.agent.session)
    await child.dispose()
  }
  console.log(JSON.stringify(command))
}

export function apply(ctx) {
  ctx.inject(['agents', 'workingDirectory', 'sessions', 'commands', 'tokenMeter',
              'headlessStartup', 'agentDefaultModel'], c => {
    c.on('agent/created', ({ agent: { session }, source }) => {
      log(['created', source, session.header.id, session.header.isSeeded,
           c.workingDirectory.get(session), c.workingDirectory.host(session) === undefined])
    })
    c.on('session/event', (s, e) => {
      if (s.header.isSeeded) return
      if (e.type === 'user/message') log(['message', e.seq, e.data.id, e.data.source.kind])
      if (e.type === 'compaction/end') log(['end', e.seq, e.data.compactionId])
    })
    c.on('agent/pre-step', async ({ agent, turn, step, messages }, next) => {
      if (agent.session.header.isSeeded) return next()
      const measure = () => c.tokenMeter.measure(agent.session).totalTokens
      const before = measure(), claimed = JSON.stringify(messages)
      const decision = await next()
      if (JSON.stringify(messages) !== claimed) throw Error('Mutated pre-step input')
      log(['step', turn, step, messages.map(m => m.id), decision.kind, before, measure()])
      return decision
    }, { prepend: true })
    if (process.env.RELAY_FORK) {
      const exit = c.get('appExit')
      manual(c).then(() => exit(0), error => { console.error(error); exit(1) })
    }
  })
}
"""


def overlay(endpoint):
    disabled = ("session-title-llm llm-deepseek-account llm-pi-ai plugin-manager agent-instructions "
                "skill-filesystem tool-web web-search-deepseek web-fetch-http web-deepseek-api "
                "tool-bash tool-pwsh")
    return "".join(f"- id: {name}\n  disabled: true\n" for name in disabled.split()) + f"""
- id: agent-default-model
  config:
    provider: deepseek-official
    model: relay-script
- id: llm-deepseek
  config:
    baseURL: {endpoint}
    apiKeyEnv: RELAY_LOCAL_STUB
    thinking: disabled
    retryPolicy: {{mode: normal, maxRetries: 0}}
    models:
      - id: relay-script
        contextWindow: 1000000
- id: compaction-basic
  config:
    thresholdRatio: 0.05
    quoteTokens: 0
- insert:
    - id: relay-smoke-observer
      name: ./observer.mjs
"""


def isolated_run(folder, node, server):
    project, home, profile, tmp = (folder / name for name in ("Project 测试", "relay", "profile", "tmp"))
    dsh = profile / "dsh"
    for path in (project / ".git", home, dsh, tmp, profile / "AppData/Roaming", profile / "AppData/Local"):
        path.mkdir(parents=True)

    # prepare embeds an absolute path to runner.py. Snapshot the package so
    # even the isolated Python hook's bytecode cache stays in this run.
    package = folder / "constraint_relay"
    (package / "adapters").mkdir(parents=True)
    for path in (ROOT / "constraint_relay").glob("*.py"):
        shutil.copyfile(path, package / path.name)
    adapter = Path("adapters/deepseek.mjs")
    shutil.copyfile(ROOT / "constraint_relay" / adapter, package / adapter)
    sys.path.insert(0, str(folder))
    from constraint_relay.integrations import prepare
    from constraint_relay.engine import project_key

    entry = Path(prepare(project, home, "deepseek", 3600)["entry"])
    check(entry.name == "local.patch.yml", "Unexpected Relay entry")
    endpoint = f"http://127.0.0.1:{server.server_address[1]}"
    guard, patch = folder / "guard.cjs", folder / "offline.yml"
    guard.write_text(GUARD, encoding="utf8")
    (folder / "observer.mjs").write_text(OBSERVER, encoding="utf8")
    patch.write_text(overlay(endpoint), encoding="utf8")
    env = dict(USERPROFILE=str(profile), HOME=str(profile), USERNAME="relaytester",
               APPDATA=str(profile / "AppData/Roaming"), LOCALAPPDATA=str(profile / "AppData/Local"),
               TEMP=str(tmp), TMP=str(tmp), TMPDIR=str(tmp), PATH=str(node.parent),
               DSH_HOME=str(dsh), DSH_TELEMETRY_DISABLED="1", DSH_PERMISSION_MODE="read-only",
               DO_NOT_TRACK="1", CI="1", NO_COLOR="1", DEEPSEEK_BASE_URL=endpoint,
               RELAY_LOCAL_STUB=STUB, RELAY_CONFIG=str(entry.with_name("relay.json")))
    if os.name == "nt":
        system = Path(os.environ["SYSTEMROOT"])
        env.update(SYSTEMROOT=str(system), WINDIR=str(system), COMSPEC=str(system / "System32/cmd.exe"))
        env["PATH"] += os.pathsep + str(system / "System32")

    sid = None
    for turn, prompt in enumerate(PROMPTS, 1):
        args = [node, "--require", guard, CLI, "headless", "--patch", entry, "--patch", patch]
        if turn == 4:
            manual = folder / "manual.yml"
            manual.write_text("- id: headless-runner\n  disabled: true\n", encoding="utf8")
            args.extend(["--patch", manual])
            env["RELAY_FORK"] = FORK
        if sid:
            args.extend(["--session-id", sid])
        result = subprocess.run([*args, "--json", "--approval-policy", "never", prompt],
                                cwd=project, env=env, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=40)
        (folder / f"{turn}.out").write_bytes(result.stdout)
        (folder / f"{turn}.err").write_bytes(result.stderr)
        check(result.returncode == 0 and not result.stderr.strip(),
              f"DSH run {turn} failed or warned: {(result.stderr or result.stdout)[:1600]!r}")
        rows = [json.loads(line) for line in result.stdout.splitlines()]
        if turn != 4:
            sid = sid or rows[0]["sessionId"]
            check(rows[0]["type"] == "session" and rows[0]["sessionId"] == sid
                  and rows[-1]["type"] == "final" and rows[-1]["sessionId"] == sid
                  and rows[-1]["reason"]["kind"] == "completed", f"Bad headless outcome: {rows[-1]}")
        else:
            check(rows[-1]["result"]["kind"] == "success", "Native /compact failed")

    check((home / "ledger.sqlite3").is_file(), "No Relay ledger. Check patch activation and hook execution.")
    # Read the actual concatenated Zstandard frames, including old turns.
    # Node handles the long project-encoded session paths on Windows.
    decode = """
const fs = require('node:fs')
const files = fs.readdirSync('.', { recursive: true }).filter(p => p.endsWith('session.v4.jsonl.zstd'))
if (files.length !== 2) throw Error('Expected parent and fork v4 session logs')
const read = p => require('node:zlib').zstdDecompressSync(fs.readFileSync(p)).toString().trim()
process.stdout.write(JSON.stringify(files.map(p => read(p).split('\\n').map(s => JSON.parse(s)))))
"""
    data = subprocess.run([node, "-e", decode], cwd=dsh / "sessions", env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, timeout=10, check=True).stdout
    logs = {rows[0]["id"]: rows for rows in json.loads(data)}
    header, *events = logs[sid]
    check(header["type"] == "session" and header["id"] == sid and header["cwd"] == str(project)
          and header["isSeeded"] is False and header["delegationDepth"] == 0, "Wrong stored session")
    with closing(sqlite3.connect((home / "ledger.sqlite3").as_uri() + "?mode=ro", uri=True)) as db:
        check(db.execute("SELECT project,agent,session FROM sessions").fetchall()
              == [(project_key(project), "deepseek", sid)], "Wrong Relay session")
        sources = db.execute("SELECT seq,event_key,body FROM sources ORDER BY seq").fetchall()
        deliveries = db.execute("SELECT seq,event,bytes FROM deliveries ORDER BY id").fetchall()
    return verify(folder, header, server, events, logs[FORK], sources, deliveries)


def verify(folder, header, server, events, fork, sources, deliveries):
    def read(name):
        return [json.loads(line) for line in (folder / name).read_bytes().splitlines()]

    def records(kind):
        return [e for e in events if e["type"] == kind]

    sid, cwd = header["id"], header["cwd"]
    guard, live = read("guard.jsonl"), read("events.jsonl")
    check(not any(row[0] == "blocked" for row in guard), "Unexpected network or process attempt")
    connections = [row[1:] for row in guard if row[0] == "connect"]
    check(connections and all(ip == "127.0.0.1" and int(port) == server.server_address[1]
                              for ip, port in connections), "Missing loopback connection evidence")
    check([row[1] for row in guard if row[0] == "hook"]
          == ["UserPromptSubmit"] + ["SessionStart", "UserPromptSubmit"] * 3, "Wrong hook order")
    check(not server.rejected and [s for s, _ in server.requests] == [sid] * len(PARENT_SCRIPT) + [FORK] * 2
          and all(body["model"] == "relay-script" for _, body in server.requests),
          "Unexpected provider request")
    created = [["created", source, sid, False, cwd, True] for source in ["startup"] + ["resume"] * 3]
    created.extend(["created", source, FORK, True, cwd, True] for source in ("startup", "resume"))
    check([r for r in live if r[0] == "created"] == created,
          "Missing Cordis event or mismatched live session")
    check(len(records("session/end-seed")) == 3 and all(not e["data"] for e in records("session/end-seed")),
          "Resume crossed an inherited history boundary")
    check([e["data"]["reason"]["kind"] for e in records("turn/end")] == ["completed"] * 4,
          "Incomplete durable turn")
    messages = records("user/message")
    check([r for r in live if r[0] == "message"] ==
          [["message", e["seq"], e["data"]["id"], e["data"]["source"]["kind"]] for e in messages],
          "Live messages differ from persisted messages")
    owners = [e for e in messages if e["data"]["source"]["kind"] == "user"]
    recalls = [e for e in messages if e["data"]["source"]["kind"] == "constraint-relay"]
    steps = [r for r in live if r[0] == "step"]
    check(len(owners) == len(steps) == len(sources) == 4 and len(recalls) == len(deliveries) == 3,
          "Lost, duplicated or recaptured message")
    check(steps[2][5] >= 50000 > steps[2][6], "Expected successful pressure reduction during pre-step")
    answers = [n for n, kind in enumerate(PARENT_SCRIPT) if kind == "answer"]
    for i, prompt in enumerate(PROMPTS):
        owner = owners[i]["data"]
        check(steps[i][1:5] == [i + 1, 1, [owner["id"]], "enter"]
              and owner["content"] == [{"type": "text", "text": prompt}], "Changed pre-step input")
        key = owner["id"] + ":" + sha256(prompt.encode()).hexdigest()
        check(sources[i] == (i + 1, key, prompt), "Ledger differs from original DSH message")
        # DSH merges adjacent user blocks on the wire. Compare the exact
        # persisted recall, not a match on text already present in history.
        wire = server.requests[answers[i]][1]["messages"][-1]
        blocks = [b.get("text") for b in wire["content"]]
        check(wire["role"] == "user" and blocks.count(prompt) == 1, "Missing direct input on wire")
        if i == 0:
            continue
        recall = recalls[i - 1]["data"]
        text = recall["content"][0]["text"]
        check(recall["role"] == "user" and recall["source"] == {"kind": "constraint-relay", "form": "recall"}
              and recalls[i - 1]["seq"] < owners[i]["seq"] and blocks.count(text) == 1
              and blocks.index(text) < blocks.index(prompt), "Recall missing or out of order")
        check(all(old in text for old in PROMPTS[:i]) and prompt not in text, "Incorrect recalled evidence")
        check(deliveries[i - 1] == (i, "resume" if i == 1 else "compact", len(text.encode())),
              "Restore reason, revision or byte count differs")
        if PARENT_SCRIPT[answers[i] - 1] == "summary":
            check(f"Offline summary {answers[i]}." in blocks, "Missing replacement checkpoint on wire")

    ends = records("compaction/end")
    check([r for r in live if r[0] == "end"] == [["end", e["seq"], e["data"]["compactionId"]] for e in ends]
          and [e["data"]["turn"] for e in ends] == [3, None] and all("error" not in e["data"] for e in ends),
          "Missing native compaction event")
    command, = records("command/run")
    done, = records("command/done")
    check(command["data"]["name"] == "compact" and done["data"]["kind"] == "success"
          and command["data"]["commandId"] == ends[1]["data"]["sourceCommandId"] == done["data"]["commandId"]
          and done["data"]["sourceEventSeq"] == records("compaction/summary")[-1]["seq"],
          "Manual checkpoint was not created by /compact")
    # Inherited history can contain previous recalls even though the adapter
    # never runs for a seeded session. Check only new messages for exclusion.
    cut = len(events)
    check(fork[0]["isSeeded"] is True and fork[cut + 1]["type"] == "session/end-seed"
          and fork[cut + 1]["data"]["inherited"] is True, "Missing seeded fork boundary")
    tail = fork[cut + 2:]
    check([e["data"]["source"]["kind"] for e in tail if e["type"] == "user/message"] == ["user", "user"]
          and [e["data"]["reason"]["kind"] for e in tail if e["type"] == "turn/end"] == ["completed"] * 2,
          "Unexpected injection or incomplete fork")
    previous = recalls[-1]["data"]["content"][0]["text"]
    inherited = [any(b.get("text") == previous for m in body["messages"][:-1] for b in m["content"])
                 for _, body in server.requests[-2:]]
    return dict(dsh=VERSION, session=sid, isSeeded=header["isSeeded"], parent_turns=len(owners),
                provider_calls=len(server.requests), loopback_connections=len(connections),
                seeded_fork_turns=sum(e["type"] == "turn/end" for e in tail), inherited_recall_on_wire=inherited,
                pressure=steps[2][5:], compact_end_seqs=[e["seq"] for e in ends],
                user_seqs=[e["seq"] for e in owners], recall_seqs=[e["seq"] for e in recalls],
                deliveries=deliveries, manual=done["data"]["text"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep", action="store_true", help="Keep the isolated profile, traces and requests")
    args = parser.parse_args()
    node = shutil.which("node")
    check(node and CLI.is_file(), f"Need Node and a local DSH CLI at {CLI}")
    package = json.loads((CLI.parents[1] / "package.json").read_bytes())
    check((package["name"], package["version"]) == ("@deepseek-ai/dsh", VERSION), "Unexpected DSH package")
    stage = CACHE / "dsh-live"
    check(stage.resolve() == stage, "Refusing a redirected staging directory")
    stage.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(dir=stage, prefix="smoke-"))
    if args.keep:
        print(folder, flush=True)
    try:
        # Bind a numeric loopback address without HTTPServer's hostname lookup.
        with ThreadingTCPServer(("127.0.0.1", 0), Provider) as server:
            server.daemon_threads = True
            server.requests, server.rejected = [], False
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                report = isolated_run(folder, Path(node).resolve(), server)
            finally:
                server.shutdown()
                thread.join()
                if args.keep:
                    (folder / "requests.json").write_text(json.dumps(server.requests, indent=2), encoding="utf8")
        summary = json.dumps(report, indent=2)
        if args.keep:
            (folder / "summary.json").write_text(summary + "\n", encoding="utf8")
        print(summary)
    finally:
        if not args.keep:
            check(folder.resolve().parent == stage, "Unexpected cleanup target")
            # DSH encodes the absolute workspace path again under sessions/.
            shutil.rmtree("\\\\?\\" + str(folder) if os.name == "nt" else folder)


if __name__ == "__main__":
    main()
