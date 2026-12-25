// DeepSeek Harness host plugin. The project bundle supplies relay.json beside index.js.
import { spawn } from 'node:child_process'
import { randomUUID } from 'node:crypto'
import { readFileSync, realpathSync } from 'node:fs'
import { isAbsolute, relative } from 'node:path'
import { fileURLToPath } from 'node:url'

export const name = 'constraint-relay'
export const inject = ['agents', 'workingDirectory']

function config() {
  const file = fileURLToPath(new URL('./relay.json', import.meta.url))
  const { project, commands } = JSON.parse(readFileSync(file, 'utf8'))
  if (!isAbsolute(project) || relative(project, realpathSync.native(project))) throw Error()
  for (const argv of [commands.SessionStart, commands.UserPromptSubmit]) {
    if (!Array.isArray(argv) || !isAbsolute(argv[0]) ||
        !argv.every(arg => typeof arg === 'string' && !arg.includes('\0'))) throw Error()
  }
  return { project, commands }
}

async function run([file, ...args], payload, signal, expectedEvent) {
  const input = JSON.stringify(payload) + '\n'
  if (signal.aborted || Buffer.byteLength(input) > 2 * 1024 * 1024) return
  const output = await new Promise(resolve => {
    const child = spawn(file, args, {
      cwd: payload.cwd, shell: false, windowsHide: true, stdio: ['pipe', 'pipe', 'ignore'],
    })
    const chunks = []
    let bytes = 0
    let stopping
    function stop() {
      if (stopping) return
      // Wait for close (notably the cwd handle on Windows), but never for a stuck pipe.
      stopping = setTimeout(() => { child.unref(); resolve() }, 200)
      signal.removeEventListener('abort', stop)
      child.stdin.destroy()
      child.stdout.destroy()
      if (child.pid && child.exitCode === null) child.kill('SIGKILL')
    }
    signal.addEventListener('abort', stop, { once: true })
    child.on('error', stop)
    child.stdin.once('error', stop)
    child.stdout.once('error', stop)
    child.stdout.on('data', chunk => {
      bytes += chunk.length
      if (bytes > 256 * 1024) return stop()
      chunks.push(chunk)
    })
    child.once('close', code => {
      clearTimeout(stopping)
      signal.removeEventListener('abort', stop)
      resolve(!stopping && code === 0 && bytes ? Buffer.concat(chunks) : undefined)
    })
    child.stdin.end(input)
  })
  if (!expectedEvent || !output || signal.aborted) return
  const hook = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(output))?.hookSpecificOutput
  const text = hook?.additionalContext
  if (hook?.hookEventName === expectedEvent && typeof text === 'string' && text.trim() &&
      Buffer.byteLength(text) <= 32768) return text
}

function recall(text) {
  return Object.freeze({
    id: randomUUID(), role: 'user', source: Object.freeze({ kind: name, form: 'recall' }),
    content: Object.freeze([Object.freeze({ type: 'text', text })]),
  })
}

const hasPrincipal = m => m.source?.principal !== undefined
function ownerInputs(messages) {
  const inputs = []
  for (const m of messages) {
    if (m.role !== 'user' || m.source?.kind !== 'user' || typeof m.id !== 'string' ||
        !m.id || !Array.isArray(m.content)) continue
    const prompt = m.content.filter(b => b?.type === 'text' && typeof b.text === 'string')
      .map(b => b.text).join('')
    if (!prompt.trim() || /^\s*[!/]/u.test(prompt) || Buffer.byteLength(prompt) > 1024 * 1024) continue
    inputs.push({ prompt, event_id: m.id })
  }
  return inputs
}

function turnKey(value) {
  if ((Number.isSafeInteger(value) && value >= 0) ||
      (typeof value === 'string' && value.trim())) return value
}

function waitForRelease(released, signal) {
  if (signal.aborted) return
  return new Promise(resolve => {
    function done() {
      signal.removeEventListener('abort', done)
      resolve()
    }
    signal.addEventListener('abort', done, { once: true })
    released.then(done)
  })
}

export function apply(ctx) {
  let settings
  try { settings = config() } catch {
    ctx.logger.warn('constraint-relay: invalid local relay.json, adapter disabled')
    return
  }
  const { project, commands } = settings
  const lifetime = new AbortController()
  ctx.effect(() => () => lifetime.abort(), 'constraint-relay: cancel pending hooks')
  const sessions = new WeakMap()
  // Reconstructed session objects can repeat log events. Keep a bounded set of
  // returned identities for this project/plugin lifetime, never the recall text.
  const returned = new Set()
  const inFlight = new Map()
  const alreadyReturned = pending => pending?.keys?.every(key => returned.has(key))
  function reserve(keys) {
    let release
    const released = new Promise(resolve => { release = resolve })
    for (const key of keys) inFlight.set(key, released)
    return () => {
      for (const key of keys) inFlight.delete(key)
      release()
    }
  }
  const matches = dir => typeof dir === 'string' && isAbsolute(dir) && relative(project, dir) === ''
  function local(session) {
    const h = session.header
    if (h?.isSeeded !== false || h.origin !== undefined || h.parentSession !== undefined ||
        h.delegationDepth || !matches(h.cwd) || typeof h.id !== 'string' || !h.id) return false
    try {
      return ctx.workingDirectory.host(session) === undefined && matches(ctx.workingDirectory.get(session))
    } catch { return false } // Unavailable workspace projection: never fall back to process.cwd().
  }
  function state(session) {
    const id = session.header.id
    if (sessions.get(session)?.id !== id) {
      sessions.set(session, { id, compactions: new Set(), prompts: new Set() })
    }
    return sessions.get(session)
  }

  // AgentLoop announces resume, but live manual and automatic compactions are log events.
  // Coalesce until admission. Never wake an idle agent or replay its seed history.
  ctx.on('agent/created', ({ agent, source }) => {
    if ((source === 'resume' || source === 'compact') && local(agent.session)) {
      const s = state(agent.session)
      if (source === 'resume') {
        s.active = undefined
        // Counters can restart. Require a new owner prompt after a guest.
        if (s.guest) s.guest.turn = undefined
      }
      if (!s.created) s.pending ??= { source }
      s.created = true
    }
  })
  ctx.on('session/event', (session, { type, data }) => {
    if (type === 'workspace-root/change' && sessions.has(session)) {
      const s = sessions.get(session)
      s.pending = s.active = undefined
    }
    if (type !== 'compaction/end' || data?.error !== undefined ||
        typeof data?.compactionId !== 'string' || !data.compactionId || !local(session)) return
    const s = state(session)
    const key = JSON.stringify([s.id, data.compactionId])
    if (s.compactions.has(data.compactionId) || returned.has(key)) return
    s.compactions.add(data.compactionId)
    if (!s.pending?.keys) s.pending = { source: 'compact', keys: [] }
    s.pending.keys.push(key)
  })

  ctx.on('agent/pre-step', async ({ agent, messages, step, turn: rawTurn, signal }, next) => {
    // Downstream plugins can rewrite a claim in place or return a different admission.
    const { session } = agent
    const id = session?.header?.id
    const sameSession = () => id && agent.session === session && session.header?.id === id &&
      !agent.options?.subagentDepth && local(session)
    if (!sameSession() || signal.aborted || lifetime.signal.aborted) return next()
    const claimedGuest = messages.some(hasPrincipal)
    const original = claimedGuest ? [] : ownerInputs(messages)
    const decision = await next()
    if (decision.kind !== 'enter' || signal.aborted || lifetime.signal.aborted || !sameSession()) return decision
    const s = state(session)
    const turn = turnKey(rawTurn)
    // Harness counters may restart after resume. Never correlate a missing turn,
    // a prior run of the same counter, or a reconstructed session with an old offer.
    if (turn === undefined || s.active?.turn !== turn) s.active = undefined
    if (claimedGuest || messages.some(hasPrincipal) || decision.messages.some(hasPrincipal)) {
      s.active = undefined
      s.guest = { turn }
      return decision
    }
    if (step === 1 && !decision.messages.length) return decision
    if (turn !== undefined && s.guest?.turn === turn) return decision
    // Session-reference can rewrite a direct message while preserving its id.
    const admitted = new Set(decision.messages.filter(m =>
      m.role === 'user' && m.source?.kind === 'user').map(m => m.id))
    const prompts = original.filter(m => admitted.has(m.event_id))
    // Without a reliable turn boundary, require a fresh owner admission before restoring.
    if (s.guest && (s.guest.turn === undefined || turn === undefined) &&
        !(step === 1 && prompts.length)) return decision
    s.guest = undefined
    if (alreadyReturned(s.pending)) s.pending = undefined
    if (!prompts.length && (!s.pending || admitted.size)) return decision
    const batch = AbortSignal.any([signal, lifetime.signal, AbortSignal.timeout(3000)])
    const base = { cwd: project, session_id: s.id }
    if (turn !== undefined) {
      s.active ??= { turn, id: randomUUID() }
      base.turn_id = s.active.id
    }
    // An overlapping reconstruction waits within its own budget. A cancellation
    // releases the reservation without marking the compaction as returned.
    let pending = s.pending
    s.pending = undefined
    while (pending?.keys) {
      const busy = pending.keys.find(key => inFlight.has(key))
      if (!busy) break
      await waitForRelease(inFlight.get(busy), batch)
      if (lifetime.signal.aborted || !sameSession()) return decision
      if (batch.aborted || s.guest) {
        s.pending ??= pending
        return decision
      }
      if (alreadyReturned(pending)) pending = undefined
    }
    const release = pending?.keys && reserve(pending.keys)
    try {
      let text
      // Restore before capture so the new prompt cannot echo as history.
      if (pending) {
        const payload = { ...base, source: pending.source }
        text = await run(commands.SessionStart, payload, batch, 'SessionStart').catch(() => undefined)
      }
      for (const input of prompts) {
        if (s.prompts.has(input.event_id)) continue
        if (batch.aborted || !sameSession() || s.guest) break
        s.prompts.add(input.event_id)
        // Python alone knows whether a previous turn-only offer needs expiry.
        // Always capture every prompt, but allow just one reply for the whole step.
        const expected = !pending && !text && base.turn_id ? 'UserPromptSubmit' : undefined
        const expiry = await run(commands.UserPromptSubmit, { ...base, ...input }, batch, expected)
          .catch(() => undefined)
        text ??= expiry
        if (signal.aborted) s.prompts.delete(input.event_id)
      }
      if (lifetime.signal.aborted || !sameSession()) return decision
      if (signal.aborted || s.guest) {
        s.pending ??= pending
        return decision
      }
      if (!text) return decision
      const result = { ...decision, messages: [recall(text), ...decision.messages] }
      // A Python event_id would be consumed before an interrupted claim can retry.
      // Mark only at the point where we actually return the admitted recall.
      for (const key of pending?.keys ?? []) {
        returned.add(key)
        if (returned.size > 1024) returned.delete(returned.values().next().value)
      }
      return result
    } finally {
      release?.()
    }
  }, { prepend: true })
}
