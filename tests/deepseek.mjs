import test from 'node:test'
import assert from 'node:assert/strict'
import {
  copyFileSync, existsSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, writeFileSync,
} from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'
import { pathToFileURL } from 'node:url'

// A real argv/stdio peer in place of the packaged EXE. No Harness or Python dependencies.
const peer = String.raw`
  const fs = require('node:fs')
  const [point, literal] = process.argv.slice(1)
  const body = JSON.parse(fs.readFileSync(0, 'utf8'))
  if (literal !== 'literal & # % ! | $' || body.cwd !== process.cwd()) process.exit(2)
  const first = !fs.existsSync('calls.jsonl')
  fs.appendFileSync('calls.jsonl', JSON.stringify([point, body]) + '\n')
  const id = body.session_id
  if (id === 'lease') {
    // Simulate Python's one-shot expiry only after a same-turn compact offered an override.
    const offer = 'offer.json'
    const lease = fs.existsSync(offer) ? JSON.parse(fs.readFileSync(offer, 'utf8')) : {}
    const reply = additionalContext => process.stdout.write(JSON.stringify({
      hookSpecificOutput: { hookEventName: point, additionalContext },
    }))
    if (point === 'SessionStart' && body.source === 'compact' && body.turn_id && body.turn_id === lease.turn) {
      lease.offered = true
      reply('For this reply only, answer in English.')
    } else if (point === 'UserPromptSubmit') {
      if (lease.offered && body.turn_id && body.turn_id !== lease.turn) {
        lease.offered = false
        reply('[Constraint Relay expiry: prior turn-only excerpts are expired.]\nAlways reply in Chinese.')
      }
      if (body.event_id === 'override') lease.turn = body.turn_id
    }
    fs.writeFileSync(offer, JSON.stringify(lease))
  } else if ((id === 'both' || id === 'quiet-start') && point === 'UserPromptSubmit') {
    process.stdout.write(JSON.stringify({ hookSpecificOutput: {
      hookEventName: point, additionalContext: 'expiry ' + body.event_id,
    } }))
  } else if (id === 'interrupt-submit' && point === 'UserPromptSubmit' &&
             fs.readFileSync('calls.jsonl', 'utf8').trim().split('\n').length === 2) {
    setInterval(() => {}, 1000)
  } else if (id === 'hang' || (id === 'pause-once' && first)) setInterval(() => {}, 1000)
  else if (id === 'malformed') process.stdout.write('plain text')
  else if (id === 'oversize') process.stdout.write(' '.repeat(300000))
  else if (id !== 'silent' && id !== 'quiet-start') {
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
function turnId(body) {
  assert.equal(typeof body.turn_id, 'string')
  assert.match(body.turn_id, /^[0-9a-f-]{36}$/)
  return body.turn_id
}

async function fixture(t, edit = () => {}) {
  const root = realpathSync.native(mkdtempSync(join(tmpdir(), 'deepseek-test # % ')))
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
  async function started(count = 1) {
    for (let i = 0; i < 150; i++) {
      if (existsSync(callsFile) && readFileSync(callsFile, 'utf8').split('\n').length > count) return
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
  assert.equal(await f.pre(a, claimed, () => {
    second.content[0].text = 'in-place expansion by another plugin'
    return downstream
  }), downstream)
  await f.pre(a, [first, second])
  await f.pre(a, [{ ...message('guest', 'guest'), source: { kind: 'user', principal: { id: 'guest' } } }])
  const base = { cwd: f.project, session_id: a.id, turn_id: turnId(f.calls()[0][1]) }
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
  const base = { cwd: f.project, session_id: a.id, turn_id: turnId(f.calls()[0][1]) }
  assert.deepEqual(f.calls(), [
    ['SessionStart', { ...base, source: 'resume' }],
    ['UserPromptSubmit', { ...base, prompt: 'continue', event_id: m.id }],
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
  const base = { cwd: f.project, session_id: a.id, turn_id: turnId(f.calls()[0][1]) }
  assert.deepEqual(f.calls(), Array(2).fill(['SessionStart', { ...base, source: 'compact' }]))
})

test('a compact replays the live override and only the first new-turn submit expires it', async t => {
  const f = await fixture(t)
  const a = f.agent('lease')
  const prompt = message('override', 'For this reply only, answer in English.')
  assert.deepEqual(await f.pre(a, [prompt]), enter([prompt]))
  f.compact(a, 'pressure', { turn: 1 })
  const active = await f.pre(a, [], undefined, { step: 2 })
  assert.equal(active.messages[0].content[0].text, prompt.content[0].text)
  const steer = message('more', 'Also include a table.')
  assert.deepEqual(await f.pre(a, [steer], undefined, { step: 3 }), enter([steer]))
  const next = message('new', 'Inspect the draft.')
  const result = await f.pre(a, [next], undefined, { turn: 2 })
  assert.deepEqual(result.messages.slice(1), [next])
  assert.equal(result.messages[0].source.kind, 'constraint-relay')
  assert.match(result.messages[0].content[0].text, /expired\.\]\nAlways reply in Chinese\.$/)
  assert.ok(!result.messages[0].content[0].text.includes('Inspect the draft.'))
  assert.deepEqual(await f.pre(a, [next], undefined, { turn: 2 }), enter([next]))
  const later = message('later', 'Continue.')
  assert.deepEqual(await f.pre(a, [later], undefined, { turn: 3 }), enter([later]))
  const ids = f.calls().map(([, data]) => turnId(data))
  assert.deepEqual(ids, [ids[0], ids[0], ids[0], ids[3], ids[4]])
  assert.equal(new Set(ids).size, 3)
})

test('a restore wins over submit output and a batch can add at most one expiry', async t => {
  const f = await fixture(t)
  const a = f.agent('both')
  for (const source of ['resume', 'compact']) {
    if (source === 'resume') f.created(a, source)
    else f.compact(a, 'c1')
    const prompts = [message(source + '-1', 'One.'), message(source + '-2', 'Two.')]
    const result = await f.pre(a, prompts, undefined, { turn: source })
    assert.equal(result.messages[0].content[0].text, 'old goals both 🐋')
    assert.deepEqual(result.messages.slice(1), prompts)
  }
  const prompts = [message('three', 'Three.'), message('four', 'Four.')]
  const result = await f.pre(a, prompts, undefined, { turn: 'another' })
  assert.equal(result.messages[0].content[0].text, 'expiry three')
  assert.deepEqual(result.messages.slice(1), prompts)
  assert.deepEqual(f.calls().map(([, body]) => body.source ?? body.event_id),
    ['resume', 'resume-1', 'resume-2', 'compact', 'compact-1', 'compact-2', 'three', 'four'])
  const quiet = f.agent('quiet-start')
  f.compact(quiet, 'quiet')
  assert.deepEqual(await f.pre(quiet, prompts), enter(prompts))
  assert.deepEqual(f.calls().slice(-3).map(([point]) => point), ['SessionStart', 'UserPromptSubmit', 'UserPromptSubmit'])
})

test('turn identity is local to a contiguous run, session object, and plugin instance', async t => {
  const f = await fixture(t)
  let a = f.agent('same-id')
  let n = 0
  const submit = turn => f.pre(a, [message(String(++n), 'Keep it.')], undefined, { turn })
  for (const turn of [0, '0', 0]) await submit(turn)
  f.created(a, 'resume')
  await submit(0)
  a = f.agent('same-id')
  await submit(0)
  f.event(a, 'workspace-root/change', { cwd: f.project })
  await submit(0)
  const ids = f.calls().map(([, body]) => turnId(body))
  assert.deepEqual(ids, [ids[0], ids[1], ids[2], ids[3], ids[3], ids[5], ids[6]])
  assert.equal(new Set(ids).size, 6)
  const other = await fixture(t)
  await other.pre(other.agent('same-id'), [message('1', 'Keep it.')], undefined, { turn: 0 })
  assert.ok(!ids.includes(turnId(other.calls()[0][1])))
})

test('unidentified turns never guess a live turn or accept a submit replay', async t => {
  const f = await fixture(t)
  const a = f.agent('both')
  await f.pre(a, [message('start', 'One.')])
  const invalid = [undefined, null, false, true, -1, 1.5, NaN, Infinity, 2 ** 53, '', '  ', {}, []]
  for (const [i, turn] of invalid.entries()) {
    const m = message('m' + i, 'Continue.')
    assert.deepEqual(await f.pre(a, [m], undefined, { turn }), enter([m]))
  }
  f.compact(a, 'missing', { turn: 1 })
  await f.pre(a, [], undefined, { step: 2, turn: undefined })
  await f.pre(a, [message('end', 'Two.')])
  const bodies = f.calls().map(([, data]) => data)
  assert.equal(bodies.length, invalid.length + 3)
  for (const body of bodies.slice(1, -1)) assert.ok(!Object.hasOwn(body, 'turn_id'))
  assert.notEqual(turnId(bodies[0]), turnId(bodies.at(-1)))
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

test('a guest in either admission view blocks the entire turn and preserves the owner restore', async t => {
  const f = await fixture(t)
  const a = f.agent('access')
  f.created(a, 'resume')
  for (const [index, kind] of ['added', 'stripped', 'mutated', 'mixed', 'empty', 'relabeled'].entries()) {
    const turn = index + 1
    const direct = message('m' + turn, 'private')
    const guest = { ...direct, source: { kind: 'user', principal: { id: 'guest' } } }
    const claimed = kind === 'relabeled' ? [message(direct.id, 'private')] :
      ['added', 'mixed'].includes(kind) ? [direct] : [guest]
    const decision = enter(kind === 'added' ? [guest] : kind === 'mixed' ? [direct, guest] :
      kind === 'empty' ? [] : [direct])
    assert.equal(await f.pre(a, claimed, () => {
      if (kind === 'mutated') delete guest.source.principal
      if (kind === 'relabeled') claimed[0].source.principal = guest.source.principal
      return decision
    }, { turn }), decision)
    f.compact(a, 'compact-' + turn, { turn })
    assert.deepEqual(await f.pre(a, [], undefined, { step: 2, turn }), enter([]))
    const steer = message('steer' + turn, 'not an owner turn')
    assert.deepEqual(await f.pre(a, [steer], undefined, { step: 3, turn }), enter([steer]))
    assert.deepEqual(f.calls(), [], kind)
  }
  const result = await f.pre(a, [message('owner', 'resume')], undefined, { turn: 7 })
  assert.equal(result.messages[0].source.kind, 'constraint-relay')
  assert.deepEqual(f.calls().map(([, data]) => data.source ?? data.event_id), ['compact', 'owner'])
})

test('a missing turn never opens a guest continuation or loses the pending owner handoff', async t => {
  const f = await fixture(t)
  const a = f.agent('guest-without-turn')
  f.created(a, 'resume')
  const guest = message('guest', 'guest')
  guest.source.principal = { id: 'guest' }
  await f.pre(a, [guest], undefined, { turn: undefined })
  for (const turn of [undefined, 1]) {
    assert.deepEqual(await f.pre(a, [], undefined, { step: 2, turn }), enter([]))
  }
  assert.deepEqual(f.calls(), [])
  const result = await f.pre(a, [message('owner', 'continue')], undefined, { turn: 2 })
  assert.equal(result.messages[0].source.kind, 'constraint-relay')
  assert.deepEqual(f.calls().map(([, data]) => data.source ?? data.event_id), ['resume', 'owner'])
})

test('stripping a guest principal cannot spend the pending resume or poison a later owner turn', async t => {
  const f = await fixture(t)
  const a = f.agent('owner-resume')
  f.created(a, 'resume')
  const guest = message('g', 'Private guest text')
  guest.source.principal = { id: 'guest' }
  const decision = enter([message('g', 'Rewritten guest text')])
  assert.equal(await f.pre(a, [guest], () => decision), decision)
  for (const turn of [undefined, 1]) {
    assert.deepEqual(await f.pre(a, [], undefined, { turn, step: 2 }), enter([]))
  }
  assert.deepEqual(f.calls(), [])
  const restored = await f.pre(a, [message('owner', 'Continue.')], undefined, { turn: 2 })
  assert.equal(restored.messages[0].source.kind, 'constraint-relay')
  assert.deepEqual(f.calls().map(([, body]) => body.source ?? body.event_id), ['resume', 'owner'])
})

test('a resumed owner can reuse the previous guest counter only after explicit admission', async t => {
  const f = await fixture(t)
  const a = f.agent('guest-reset')
  const guest = message('guest', 'private')
  guest.source.principal = { id: 'guest' }
  await f.pre(a, [guest])
  f.created(a, 'resume')
  assert.deepEqual(await f.pre(a, [], undefined, { step: 2 }), enter([]))
  const result = await f.pre(a, [message('owner', 'Continue.')])
  assert.equal(result.messages[0].source.kind, 'constraint-relay')
  assert.deepEqual(f.calls().map(([, body]) => body.source ?? body.event_id), ['resume', 'owner'])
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

test('completed compact IDs survive session reconstruction only in their own scope', async t => {
  const f = await fixture(t)
  const a = f.agent('original')
  const b = f.agent('original')
  const next = actor => f.pre(actor, [], undefined, { step: 2 })
  f.compact(a, 'first')
  f.compact(a, 'second')
  f.compact(b, 'second') // queued before the first object returned
  assert.equal((await next(a)).messages.length, 1)
  assert.deepEqual(await next(b), enter([]))
  const rebuilt = f.agent('original')
  for (const id of ['first', 'second']) f.compact(rebuilt, id)
  assert.deepEqual(await next(rebuilt), enter([]))
  f.compact(rebuilt, 'distinct')
  assert.equal((await next(rebuilt)).messages.length, 1)
  const other = f.agent('different')
  f.compact(other, 'first')
  assert.equal((await next(other)).messages.length, 1)
  const resumed = f.agent('original')
  f.created(resumed, 'resume')
  f.compact(resumed, 'second')
  assert.equal((await next(resumed)).messages.length, 1)
  assert.deepEqual(f.calls().map(([, body]) => [body.session_id, body.source]), [
    ['original', 'compact'], ['original', 'compact'], ['different', 'compact'], ['original', 'resume'],
  ])
})

test('a cancelled compact may retry after the helper starts or after it already returned', async t => {
  for (const [id, count] of [['pause-once', 1], ['interrupt-submit', 2]]) {
    const f = await fixture(t)
    const a = f.agent(id)
    const control = new AbortController()
    const m = message('retry-me', 'Continue.')
    f.compact(a, 'interrupted')
    const attempted = f.pre(a, [m], undefined, { signal: control.signal })
    await f.started(count)
    control.abort()
    assert.deepEqual(await attempted, enter([m]))
    const retry = count === 1 ? a : f.agent(id)
    if (retry !== a) f.compact(retry, 'interrupted')
    const result = await f.pre(retry, [m], undefined, { turn: 2 })
    assert.equal(result.messages[0].source.kind, 'constraint-relay')
    assert.deepEqual(result.messages.slice(1), [m])
    // Re-delivery of the same event, including a still queued retry, is now redundant.
    const rebuilt = f.agent(id)
    f.compact(rebuilt, 'interrupted')
    for (const actor of [a, rebuilt]) {
      assert.deepEqual(await f.pre(actor, [], undefined, { step: 2, turn: 2 }), enter([]))
    }
    const starts = f.calls().filter(([point]) => point === 'SessionStart')
    assert.equal(starts.length, 2)
    assert.notEqual(turnId(starts[0][1]), turnId(starts[1][1]))
  }
})

test('overlapping reconstructions never return two recalls for one compact', async t => {
  const f = await fixture(t)
  const actors = [f.agent('one-session'), f.agent('one-session')]
  for (const a of actors) f.compact(a, 'one-event')
  const decisions = await Promise.all(actors.map(a => f.pre(a, [], undefined, { step: 2 })))
  assert.equal(decisions.flatMap(d => d.messages).length, 1)
  assert.equal(f.calls().length, 1)
})

test('a rebuilt session can retry an overlapping compact if the first admission is cancelled', async t => {
  const f = await fixture(t)
  const a = f.agent('pause-once'), b = f.agent('pause-once')
  for (const actor of [a, b]) f.compact(actor, 'aborted')
  const control = new AbortController()
  const first = f.pre(a, [], undefined, { step: 2, signal: control.signal })
  await f.started()
  const retry = f.pre(b, [], undefined, { step: 2 })
  await Promise.resolve()
  control.abort()
  assert.deepEqual(await first, enter([]))
  assert.equal((await retry).messages[0].source.kind, 'constraint-relay')
  assert.deepEqual(await f.pre(a, [], undefined, { step: 2 }), enter([]))
  assert.equal(f.calls().length, 2)
})

test('cancelling a duplicate waiter leaves the original restore intact', async t => {
  const f = await fixture(t)
  const a = f.agent('one'), b = f.agent('one')
  for (const actor of [a, b]) f.compact(actor, 'same')
  const first = f.pre(a, [], undefined, { step: 2 })
  const control = new AbortController()
  const second = f.pre(b, [], undefined, { step: 2, signal: control.signal })
  await Promise.resolve()
  control.abort()
  assert.deepEqual(await second, enter([]))
  assert.equal((await first).messages[0].source.kind, 'constraint-relay')
  assert.deepEqual(await f.pre(b, [], undefined, { step: 2 }), enter([]))
  assert.equal(f.calls().length, 1)
})

test('a session replacement cannot redirect a prompt or its in-flight handoff', async t => {
  const f = await fixture(t)
  const a = f.agent('before')
  const m = message('owner', 'Do not forward.')
  assert.deepEqual(await f.pre(a, [m], () => {
    a.session = f.agent('after').session
    return enter([m])
  }), enter([m]))
  assert.deepEqual(f.calls(), [])
  f.compact(a, 'in-flight')
  const attempt = f.pre(a, [m])
  await Promise.resolve()
  a.session = f.agent('after').session // even an identical session ID is a new object
  assert.deepEqual(await attempt, enter([m]))
  assert.deepEqual(f.calls().map(([event]) => event), ['SessionStart'])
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
