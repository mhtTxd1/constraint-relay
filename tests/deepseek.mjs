import test from 'node:test'
import assert from 'node:assert/strict'
import {
  copyFileSync, existsSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, writeFileSync,
} from 'node:fs'
import { join } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'
import { fileURLToPath, pathToFileURL } from 'node:url'

// A real argv/stdio peer in place of the packaged EXE. No Harness or Python dependencies.
const peer = String.raw`
  const fs = require('node:fs')
  const [point, literal] = process.argv.slice(1)
  const body = JSON.parse(fs.readFileSync(0, 'utf8'))
  if (literal !== 'literal & # % ! | $' || body.cwd !== process.cwd()) process.exit(2)
  const first = !fs.existsSync('calls.jsonl')
  fs.appendFileSync('calls.jsonl', JSON.stringify([point, body]) + '\n')
  const id = body.session_id
  if (id === 'hang' || (id === 'pause-once' && first)) setInterval(() => {}, 1000)
  else if (id === 'malformed') process.stdout.write('plain text')
  else if (id === 'oversize') process.stdout.write(' '.repeat(300000))
  else if (id !== 'silent') {
    const text = id === 'long' ? '界'.repeat(12000) : 'old goals ' + id + ' 🐋'
    const hookEventName = id === 'wrong' ? 'Stop' : 'SessionStart'
    const output = Buffer.from(JSON.stringify({ hookSpecificOutput: { hookEventName, additionalContext: text } }))
    process.stdout.write(output.subarray(0, -5))
    process.stdout.write(output.subarray(-5))
    if (id === 'failed') process.exitCode = 1
  }
`

const message = (id, text, kind = 'user') => ({
  id, role: 'user', source: { kind }, content: [{ type: 'text', text }],
})
const enter = messages => ({ kind: 'enter', messages, startsRequestSeries: true })

async function fixture(t, edit = () => {}) {
  const cache = fileURLToPath(new URL('../.cache/', import.meta.url))
  mkdirSync(cache, { recursive: true })
  const root = realpathSync.native(mkdtempSync(join(cache, 'deepseek-test # % ')))
  t.after(() => rmSync(root, { recursive: true, force: true, maxRetries: 3 }))
  const project = join(root, 'project 中文 & spaces')
  mkdirSync(project)
  const callsFile = join(project, 'calls.jsonl')
  const calls = () => existsSync(callsFile)
    ? readFileSync(callsFile, 'utf8').trim().split('\n').map(line => JSON.parse(line)) : []
  const argv = point => [process.execPath, '-e', peer, point, 'literal & # % ! | $']
  const config = { project, commands: {
    SessionStart: argv('SessionStart'), UserPromptSubmit: argv('UserPromptSubmit'),
  } }
  edit(config)
  writeFileSync(join(root, 'relay.json'), JSON.stringify(config))
  writeFileSync(join(root, 'package.json'), '{"type":"module"}')
  const entry = join(root, 'index.js')
  copyFileSync(new URL('../constraint_relay/adapters/deepseek.mjs', import.meta.url), entry)
  const plugin = await import(pathToFileURL(entry))
  assert.equal(plugin.name, 'constraint-relay')
  assert.deepEqual(plugin.inject, ['agents', 'workingDirectory'])
  const listeners = {}, warnings = []
  let dispose
  plugin.apply({
    workingDirectory: { get: s => s.current, host: s => s.host },
    logger: { warn: text => warnings.push(text) },
    effect(fn) { dispose = fn() },
    on(event, listener, options) {
      if (event === 'agent/pre-step') assert.equal(options.prepend, true)
      listeners[event] = listener
    },
  })
  t.after(() => dispose?.())
  function agent(id, header = {}) {
    return { id, session: { id, header: { id, cwd: project, isSeeded: false, ...header }, current: project } }
  }
  const created = (agent, source) => listeners['agent/created']({ agent, source })
  const event = (agent, type, data) => listeners['session/event'](agent.session, { type, data })
  const compact = (agent, compactionId, extra = {}) => event(agent, 'compaction/end', { compactionId, turn: null, ...extra })
  const pre = (agent, messages, next = () => enter(messages), opts = {}) =>
    listeners['agent/pre-step']({ agent, messages, step: 1, turn: 1, signal: new AbortController().signal, ...opts }, next)
  async function started() {
    for (let i = 0; i < 150; i++) {
      if (existsSync(callsFile)) return
      await delay(10)
    }
    assert.fail('helper failed to start')
  }
  return { project, agent, created, event, compact, pre, calls, listeners, warnings, dispose, started }
}

test('only admitted owner text is captured, once per original message ID', async t => {
  const f = await fixture(t)
  const a = f.agent('root')
  f.created(a, 'startup')
  const first = message('id1', '  请保留  ')
  first.source.rpcId = 'client-1'
  first.content.push({ type: 'image', ref: 'private' }, { type: 'reasoning', text: 'private' },
    { type: 'text', text: '\n$USER & %PATH% "hello"  ' })
  const second = message('id2', 'steering')
  const ignored = [
    message('tool', 'tool text', 'tool'), message('retry', 'retry', 'retry'),
    message('relay', 'old', 'constraint-relay'), message('summary', 'summary', 'compact-checkpoint'),
    message('ctx', 'ctx', 'runtime-context'), message('child', 'done', 'subagent-settled'),
    message('slash', '  /compact now'), message('bang', '!echo secret'), message('blank', ' \n'),
    message('large', '界'.repeat(350000)), { ...message('file'), content: [{ type: 'file', name: 'secret' }] },
  ]
  const claimed = [first, second, ...ignored, message('removed', 'removed by policy')]
  const downstream = enter([{ ...first, content: [{ type: 'text', text: 'expanded by another plugin' }] },
    second, ...ignored, message('new', 'added downstream')])
  assert.equal(await f.pre(a, claimed, () => downstream), downstream)
  await f.pre(a, [first, second])
  await f.pre(a, [{ ...message('guest', 'guest'), source: { kind: 'user', principal: { id: 'guest' } } }])
  const base = { cwd: f.project, session_id: a.id }
  assert.deepEqual(f.calls(), [
    ['UserPromptSubmit', { ...base, prompt: '  请保留  \n$USER & %PATH% "hello"  ', event_id: 'id1' }],
    ['UserPromptSubmit', { ...base, prompt: 'steering', event_id: 'id2' }],
  ])
})

test('resume waits for a real entry and precedes capture without changing downstream metadata', async t => {
  const f = await fixture(t)
  const a = f.agent('resumed')
  const m = message('prompt', 'continue')
  f.created(a, 'resume')
  f.created(a, 'resume')
  const reject = { kind: 'reject' }
  assert.equal(await f.pre(a, [m], () => reject), reject)
  await assert.rejects(f.pre(a, [m], () => { throw Error('policy') }), /policy/)
  await f.pre(a, [m], undefined, { signal: AbortSignal.abort() })
  assert.deepEqual(await f.pre(a, []), enter([]))
  assert.deepEqual(f.calls(), [])
  const other = message('other', 'other context', 'other-plugin')
  const decision = enter([m, other])
  const result = await f.pre(a, [m], () => decision)
  assert.equal(result.startsRequestSeries, true)
  assert.deepEqual(result.messages.slice(1), decision.messages)
  assert.equal(decision.messages.length, 2)
  const context = result.messages[0]
  assert.match(context.id, /^[0-9a-f-]{36}$/)
  assert.equal(context.role, 'user')
  assert.deepEqual(context.source, { kind: 'constraint-relay', form: 'recall' })
  assert.deepEqual(context.content, [{ type: 'text', text: 'old goals resumed 🐋' }])
  assert.ok(Object.isFrozen(context.content[0]))
  f.created(a, 'resume')
  await f.pre(a, [context, m])
  assert.deepEqual(f.calls(), [
    ['SessionStart', { cwd: f.project, session_id: a.id, source: 'resume' }],
    ['UserPromptSubmit', { cwd: f.project, session_id: a.id, prompt: 'continue', event_id: m.id }],
  ])
})

test('manual and in-waterfall compaction, failed attempts, tool continuation and duplicates', async t => {
  const f = await fixture(t)
  const a = f.agent('compact')
  const continuation = () => f.pre(a, [], undefined, { step: 2 })
  for (const type of ['compaction/start', 'compaction/summary', 'compaction/prune', 'command/run', 'user/message']) {
    f.event(a, type, { compactionId: 'not-a-close' })
  }
  f.compact(a, 'failure', { error: 'cancelled' })
  f.compact(a, 'blank-error', { error: '' })
  f.compact(a, undefined)
  assert.deepEqual(await continuation(), enter([]))
  assert.deepEqual(f.calls(), [])
  f.compact(a, 'manual', { sourceCommandId: 'command' })
  f.compact(a, 'manual')
  assert.equal((await continuation()).messages.length, 1)
  f.compact(a, 'manual')
  assert.deepEqual(await continuation(), enter([]))
  let count = 0
  const result = await f.pre(a, [], async () => {
    count++
    f.compact(a, 'pressure', { turn: 1 })
    return enter([])
  }, { step: 3 })
  assert.equal(count, 1)
  assert.equal(result.messages[0].source.kind, 'constraint-relay')
  f.compact(a, 'manual')
  f.compact(a, 'pressure')
  assert.deepEqual(await continuation(), enter([]))
  assert.deepEqual(f.calls(), Array(2).fill(['SessionStart', { cwd: f.project, session_id: a.id, source: 'compact' }]))
})

test('pending restores coalesce and skip guest turns and raw commands', async t => {
  const f = await fixture(t)
  const a = f.agent('owner')
  f.created(a, 'resume')
  f.compact(a, 'first')
  f.compact(a, 'second')
  const guest = message('guest', 'do not record')
  guest.source.principal = { id: 'guest' }
  await f.pre(a, [guest])
  await f.pre(a, [], undefined, { step: 2 })
  await f.pre(a, [message('command', '/compact')], undefined, { turn: 2 })
  assert.deepEqual(f.calls(), [])
  const m = message('owner1', 'continue')
  const result = await f.pre(a, [m], undefined, { turn: 3 })
  assert.equal(result.messages[0].source.kind, 'constraint-relay')
  await f.pre(a, [message('owner2', 'continue')], undefined, { turn: 4 })
  assert.deepEqual(f.calls().map(([, data]) => data.source ?? data.event_id), ['compact', 'owner1', 'owner2'])
})

test('only the original local project and unseeded top-level sessions participate', async t => {
  const f = await fixture(t)
  const elsewhere = join(f.project, 'other')
  const moved = f.agent('moved')
  moved.session.current = elsewhere
  const remote = f.agent('remote')
  remote.session.host = { id: 'ssh', cwd: f.project }
  const runtimeChild = { ...f.agent('runtime'), options: { subagentDepth: 1 } }
  for (const a of [moved, remote, runtimeChild, f.agent('side', { origin: 'side' }),
    f.agent('fork', { isSeeded: true }), f.agent('rewind', { origin: 'rewind' }),
    f.agent('parent', { parentSession: 'root' }), f.agent('delegated', { delegationDepth: 1 }),
    f.agent('sub', { origin: 'subagent' }), f.agent('missing', { cwd: undefined }),
    f.agent('other', { cwd: elsewhere })]) {
    f.created(a, 'resume')
    f.compact(a, 'id')
    const m = message('id', 'private')
    assert.deepEqual(await f.pre(a, [m]), enter([m]))
  }
  assert.deepEqual(f.calls(), [])
  const a = f.agent('a'), b = f.agent('b')
  f.created(a, 'resume')
  f.event(a, 'workspace-root/change', { cwd: elsewhere })
  f.compact(b, 'manual')
  await f.pre(a, [message('same', 'first')])
  await f.pre(b, [message('same', 'second')])
  assert.deepEqual(f.calls().map(([point, data]) => [point, data.session_id, data.source ?? data.prompt]), [
    ['UserPromptSubmit', 'a', 'first'], ['SessionStart', 'b', 'compact'], ['UserPromptSubmit', 'b', 'second'],
  ])
})

test('no output, malformed, oversized, wrong event or unsuccessful output fails open once', async t => {
  const f = await fixture(t)
  for (const id of ['silent', 'malformed', 'oversize', 'long', 'wrong', 'failed']) {
    const a = f.agent(id)
    f.created(a, 'compact')
    for (let i = 0; i < 2; i++) assert.deepEqual(await f.pre(a, [], undefined, { step: 2 }), enter([]))
  }
  assert.equal(f.calls().length, 6)
})

test('unusable commands do not block the host or capture through a shell', async t => {
  const bad = await fixture(t, config => { config.commands.SessionStart = ['python', 'hook'] })
  assert.deepEqual(Object.keys(bad.listeners), [])
  assert.equal(bad.warnings.length, 1)
  const f = await fixture(t, config => { config.commands.UserPromptSubmit = [join(config.project, 'missing.exe')] })
  const m = message('id', 'continue')
  assert.deepEqual(await f.pre(f.agent('no-exe'), [m]), enter([m]))
  assert.deepEqual(f.calls(), [])
})

test('a stalled helper cannot hold a step beyond the shared time budget', { timeout: 8000 }, async t => {
  const f = await fixture(t)
  const a = f.agent('hang')
  f.compact(a, 'id')
  const m = message('id', 'continue')
  assert.deepEqual(await f.pre(a, [m]), enter([m]))
  assert.equal(f.calls().length, 1)
})

test('turn cancellation kills the helper and an interrupted claim can retry', { timeout: 2500 }, async t => {
  const f = await fixture(t)
  const a = f.agent('pause-once')
  const m = message('id', 'continue')
  const control = new AbortController()
  f.created(a, 'resume')
  const result = f.pre(a, [m], undefined, { signal: control.signal })
  await f.started()
  control.abort()
  assert.deepEqual(await result, enter([m]))
  assert.equal((await f.pre(a, [m], undefined, { turn: 2 })).messages[0].source.kind, 'constraint-relay')
  assert.deepEqual(f.calls().map(([point]) => point), ['SessionStart', 'SessionStart', 'UserPromptSubmit'])
})

test('disposal stops in-flight calls and prevents capture', { timeout: 2500 }, async t => {
  const f = await fixture(t)
  const a = f.agent('hang')
  const m = message('id', 'continue')
  f.compact(a, 'manual')
  const result = f.pre(a, [m])
  await f.started()
  f.dispose()
  assert.deepEqual(await result, enter([m]))
  assert.equal(f.calls().length, 1)
})

test('a workspace move during restore drops the response and the remaining capture', async t => {
  const f = await fixture(t)
  const a = f.agent('move')
  const m = message('id', 'do not send')
  f.created(a, 'resume')
  const result = f.pre(a, [m])
  await Promise.resolve() // downstream decision accepted, child still running
  a.session.current = join(f.project, 'other')
  f.event(a, 'workspace-root/change', { cwd: a.session.current })
  assert.deepEqual(await result, enter([m]))
  assert.deepEqual(f.calls().map(([point]) => point), ['SessionStart'])
})
