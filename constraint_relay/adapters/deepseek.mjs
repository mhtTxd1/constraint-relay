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

async function run([file, ...args], payload, signal) {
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
  if (!payload.source || !output || signal.aborted) return
  const hook = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(output))?.hookSpecificOutput
  const text = hook?.additionalContext
  if (hook?.hookEventName === 'SessionStart' && typeof text === 'string' && text.trim() &&
      Buffer.byteLength(text) <= 32768) return text
}

function recall(text) {
  return Object.freeze({
    id: randomUUID(), role: 'user', source: Object.freeze({ kind: name, form: 'recall' }),
    content: Object.freeze([Object.freeze({ type: 'text', text })]),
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
    if (!sessions.has(session)) sessions.set(session, { compactions: new Set(), prompts: new Set() })
    return sessions.get(session)
  }

  // AgentLoop announces resume, but live manual and automatic compactions are log events.
  // Coalesce until admission. Never wake an idle agent or replay its seed history.
  ctx.on('agent/created', ({ agent, source }) => {
    if ((source === 'resume' || source === 'compact') && local(agent.session)) {
      const s = state(agent.session)
      if (!s.created) s.pending = source
      s.created = true
    }
  })
  ctx.on('session/event', (session, { type, data }) => {
    if (type === 'workspace-root/change' && sessions.has(session)) state(session).pending = undefined
    if (type !== 'compaction/end' || data?.error !== undefined ||
        typeof data?.compactionId !== 'string' || !data.compactionId || !local(session)) return
    const s = state(session)
    if (s.compactions.has(data.compactionId)) return
    s.compactions.add(data.compactionId)
    s.pending = 'compact'
  })

  ctx.on('agent/pre-step', async ({ agent, messages, step, turn, signal }, next) => {
    const decision = await next()
    if (decision.kind !== 'enter' || signal.aborted || lifetime.signal.aborted ||
        (step === 1 && !decision.messages.length)) return decision
    const { session } = agent
    if (agent.options?.subagentDepth || !local(session)) return decision
    const s = state(session)
    if (messages.some(m => m.source?.principal !== undefined)) {
      s.guestTurn = turn
      return decision
    }
    if (turn !== undefined && s.guestTurn === turn) return decision
    // Session-reference can rewrite a direct message while preserving its id.
    const admitted = new Set(decision.messages.filter(m => m.source?.kind === 'user').map(m => m.id))
    const prompts = []
    for (const m of messages) {
      if (m.role !== 'user' || m.source?.kind !== 'user' || !m.id || !admitted.has(m.id)) continue
      const prompt = m.content.filter(b => b.type === 'text').map(b => b.text).join('')
      if (!prompt.trim() || /^\s*[!/]/u.test(prompt) || Buffer.byteLength(prompt) > 1024 * 1024) continue
      prompts.push({ prompt, event_id: m.id })
    }
    if (!prompts.length && (!s.pending || admitted.size)) return decision
    const batch = AbortSignal.any([signal, lifetime.signal, AbortSignal.timeout(3000)])
    const base = { cwd: project, session_id: session.header.id }
    let text
    // Restore before recording this step so a fresh prompt cannot echo as historical evidence.
    const source = s.pending
    s.pending = undefined
    if (source) {
      text = await run(commands.SessionStart, { ...base, source }, batch).catch(() => undefined)
    }
    for (const input of prompts) {
      if (s.prompts.has(input.event_id)) continue
      if (batch.aborted || !local(session)) break
      s.prompts.add(input.event_id)
      await run(commands.UserPromptSubmit, { ...base, ...input }, batch).catch(() => {})
      if (signal.aborted) s.prompts.delete(input.event_id)
    }
    // AgentLoop can return interrupted claims to the inbox before opening the step.
    if (signal.aborted && !lifetime.signal.aborted && local(session)) s.pending ??= source
    if (!text || signal.aborted || lifetime.signal.aborted || !local(session)) return decision
    return { ...decision, messages: [recall(text), ...decision.messages] }
  }, { prepend: true })
}
