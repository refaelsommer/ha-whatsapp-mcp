/**
 * One invocation per process. The attested supervisor owns the raw no-echo
 * terminal, network seal, child deadlines and final reaping. fd3/fd4 are the
 * inherited nonblocking read/write ends of two pipes to dot_voice_bridge.run.
 * The supervisor sets O_NONBLOCK on Node's ends only, before exec.
 * Only the hosted proxy can bind MCP calls. Never pass credentials here.
 */
import { closeSync, read, write, writeSync } from 'node:fs'
import { createHash } from 'node:crypto'
import { runVoiceHost } from './dot_voice_host.mjs'

const WIRE = 32768, IN = 32000, OUT = 15000, LINE = 512 * 1024
// Allow the hosted 45 s exchange, 30 s cleanup and 5 s scheduling margin.
// The independent authorization and per-slot timers still stop private work.
const IDLE_MS = 80000, MAX_MS = 3600000, IO_RETRY_MS = 5
const MAX_REQUESTS = 16
// Only wait when the worker owns the next move. A ready frame wakes the
// exchange immediately. Keep the cap below a typical hosted round trip.
const WORKER_TURN_MS = 200
const codes = new Set(['transport', 'cleanup', 'protocol', 'denied', 'decode',
  'recognition', 'integrity', 'authorization', 'lease_deadline', 'receipt',
  'cancelled', 'processing', 'timers'])
const stages = new Set(['mcp_read', 'mcp_verify', 'mcp_report', 'bridge_read',
  'bridge_write', 'bridge_frame', 'bridge_cleanup', 'controller', 'worker_transport'])
const digest = data => createHash('sha256').update(data).digest('hex')
const ascii = obj => JSON.stringify(obj).replace(/[^\x20-\x7e]/g,
  ch => '\\u' + ch.charCodeAt(0).toString(16).padStart(4, '0')) + '\n'
function requireValid(ok) {
  if (!ok) throw new Error('protocol')
}

// fs calls operate on supervisor-supplied descriptors only. An inherited
// nonblocking descriptor may not be ready yet. Retry only that syscall when
// no byte moved, never a request with an uncertain outcome.
function transfer(operation, fd, buffer, offset = 0) {
  return new Promise((resolve, reject) => {
    function start() {
      if (closed && (fd === 3 || fd === 4)) {
        reject(new Error('cancelled'))
        return
      }
      operation(fd, buffer, offset, buffer.length - offset, null, (err, count) => {
        if (err?.code === 'EAGAIN' || err?.code === 'EWOULDBLOCK') {
          setTimeout(start, IO_RETRY_MS)
        } else if (err || !count) reject(new Error('transport'))
        else resolve(count)
      })
    }
    start()
  })
}

async function send(fd, line, limit) {
  requireValid(typeof line === 'string' && line.length <= limit && /^[ -~]+\n$/.test(line))
  const bytes = Buffer.from(line, 'ascii')
  let offset = 0
  while (offset < bytes.length) offset += await transfer(write, fd, bytes, offset)
}

function reader(fd, limit) {
  const bytes = Buffer.alloc(16384)
  let tail = ''
  return async () => {
    while (!tail.includes('\n')) {
      const count = await transfer(read, fd, bytes)
      const piece = bytes.toString('latin1', 0, count)
      requireValid(!/[^ -~\n]/.test(piece))
      tail += piece
      requireValid(tail.length < limit || tail.indexOf('\n') >= 0)
    }
    const end = tail.indexOf('\n') + 1
    requireValid(end > 1 && end <= limit)
    const line = tail.slice(0, end)
    tail = tail.slice(end)
    return line
  }
}

const pending = new Map()
const cancel = new AbortController()
let outgoing = '', incoming = '', id = 0, closed = false, terminal = false
let wake
function waitForWorker() {
  if (outgoing || incoming || pending.size || terminal || closed) return
  return new Promise(resolve => {
    wake = () => {
      clearTimeout(timer)
      wake = undefined
      resolve()
    }
    const timer = setTimeout(wake, WORKER_TURN_MS)
  })
}

// The fixed-v1 proxy supplies its own pinned page size and window. Reject
// unexpected host options rather than silently dropping them on conversion.
const FIXED_PAGE = 192 * 1024
function fixedCommand(args, width) {
  const {progress_action: action, part, byte_offset: offset, part_sha256: sha, failure_stage: stage} = args
  const exact = (...fields) => Object.keys(args).length === fields.length &&
    fields.every(field => Object.hasOwn(args, field))
  requireValid(Number.isInteger(part) && part >= 0 && part < 20)
  if (action === 'read') {
    requireValid(exact('progress_action', 'part', 'byte_offset', 'byte_limit', 'window') &&
      args.window === width && args.byte_limit === FIXED_PAGE &&
      [0, FIXED_PAGE, 2 * FIXED_PAGE].includes(offset))
    return ['next', part, offset]
  }
  requireValid(typeof sha === 'string' && /^[0-9a-f]{64}$/.test(sha))
  if (action === 'gap') {
    requireValid(exact('progress_action', 'part', 'part_sha256', 'failure_stage') &&
      (stage === 'decode' || stage === 'recognition'))
    return ['gap', part, sha, stage]
  }
  requireValid(exact('progress_action', 'part', 'part_sha256') &&
    (action === 'verify' || action === 'recognized'))
  return [action === 'verify' ? 'check' : 'result', part, sha]
}

function call(args, fixedWidth) {
  requireValid(!closed && pending.size < MAX_REQUESTS)
  const key = ++id
  const next = ascii(fixedWidth ? {id:key, command:fixedCommand(args, fixedWidth)} : {id:key, args})
  requireValid(outgoing.length + next.length <= LINE)
  outgoing += next
  wake?.()
  return new Promise((resolve, reject) => pending.set(key, {resolve, reject}))
}

function accept(data) {
  incoming += data
  requireValid(incoming.length <= LINE)
  const end = incoming.indexOf('\n')
  if (end < 0) return
  requireValid(end === incoming.length - 1)
  const value = JSON.parse(incoming)
  requireValid(value && Object.keys(value).length === 2 &&
    Number.isSafeInteger(value.id) && pending.has(value.id) &&
    value.reply && typeof value.reply === 'object' && !Array.isArray(value.reply))
  const task = pending.get(value.id)
  incoming = ''
  pending.delete(value.id)
  task.resolve(value.reply)
}

function close() {
  if (closed) return
  closed = true
  for (const task of pending.values()) task.reject(new Error('cancelled'))
  pending.clear()
  incoming = ''
  outgoing = ''
  // Closing the input lets the worker stop a pending read and exit. The
  // supervisor independently requires actual worker exit before success.
  try { closeSync(4) } finally { closeSync(3) }
}

async function controller(width, leaseExpires, fixed) {
  try {
    const outcome = await runVoiceHost({width, leaseExpires, signal:cancel.signal,
      call:args => call(args, fixed ? width : undefined),
      readLine:reader(3, LINE), writeLine:line => send(4, line, LINE), close, hash:digest})
    const frame = ascii({op:'done', outcome})
    if (frame.length > LINE) {
      outgoing = ascii({op:'failed', code:'transport', substage:'bridge_frame',
        accepted_parts:outcome.results.length})
    } else outgoing = frame
  } catch (e) {
    const failure = {op:'failed', code:codes.has(e?.code) ? e.code : 'transport',
      substage:stages.has(e?.substage) ? e.substage : 'controller',
      accepted_parts:Number.isInteger(e?.accepted_parts) && e.accepted_parts >= 0 &&
        e.accepted_parts <= 20 ? e.accepted_parts : 0}
    // Preserve only the host's verified partials from conclusive local failures.
    // The proxy rechecks receipts and scope before exposing any text.
    if (failure.code === 'decode' || failure.code === 'recognition') {
      if (e.partial) failure.partial = e.partial
      if (e.stopped) failure.stopped = e.stopped
    }
    const frame = ascii(failure)
    outgoing = frame.length <= LINE ? frame : ascii({op:'failed', code:'transport',
      substage:'bridge_frame', accepted_parts:failure.accepted_parts})
  }
  terminal = true
  wake?.()
}

function quit(code) {
  cancel.abort()
  try { close() } catch { code = 1 }
  process.exit(code)
}

async function proofLoop(next, idle, width, leaseExpires) {
  const {publicIntake}=await import('./dot_voice_public.mjs')
  const proof=publicIntake()
  let job, result, delivered=false
  for (;;) {
    const line=await next()
    if (line==='!\n') {
      cancel.abort()
      await job
      quit(0)
    }
    if (line==='?\n') continue
    idle.refresh()
    requireValid(!delivered && Date.now()+15000<leaseExpires*1000)
    if (!job) {
      const ack=proof.push(line.slice(0,-1))
      await send(1,ascii(ack),WIRE)
      if (ack.complete) {
        job=proof.prove({width,leaseExpires,signal:cancel.signal,
          readLine:reader(3,LINE),writeLine:line=>send(4,line,LINE),close})
          .then(value=>{result=value},()=>{result={state:'public_failed'}})
      }
    } else {
      requireValid(line==='P\n')
      if (!result) await Promise.race([job,new Promise(resolve=>setTimeout(resolve,200))])
      delivered=!!result
      await send(1,ascii(result||{state:'pending'}),WIRE)
    }
  }
}

async function main() {
  const [width, expiry, mode] = process.argv.slice(2)
  requireValid((process.argv.length === 4 || (process.argv.length === 5 && ['fixed-v1','public-v1'].includes(mode))) &&
    /^[2-8]$/.test(width) &&
    /^\d{1,12}(?:\.\d{1,9})?$/.test(expiry))
  const next = reader(0, WIRE)
  const idle = setTimeout(() => quit(1), IDLE_MS)
  setTimeout(() => quit(1), MAX_MS)
  if (process.env.DOT_VOICE_READY==='1') {
    requireValid(writeSync(5,'R')===1)
    closeSync(5)
  }
  if (mode==='public-v1') return proofLoop(next,idle,Number(width),Number(expiry))
  const job = controller(Number(width), Number(expiry), mode === 'fixed-v1')
  let sequence = 0
  for (;;) {
    const line = await next()
    if (line === '!\n') {
      cancel.abort()
      await job
      quit(0)
    }
    if (line === '?\n') continue
    const request = JSON.parse(line)
    requireValid(request && Object.keys(request).length === 3 &&
      request.seq === ++sequence && typeof request.data === 'string' &&
      request.data.length <= IN && !/[^ -~\n]/.test(request.data) &&
      request.sha256 === digest(request.data))
    idle.refresh()
    if (request.data) {
      requireValid(!terminal && !closed)
      accept(request.data)
    }
    // Include the next callback or final result in this reply when ready.
    // Never wait on a partial input frame or an outstanding hosted RPC.
    await waitForWorker()
    // One response per sequence. A partial physical read is drained by '?'
    // on the same session and must never cause a second write.
    const data = outgoing.slice(0, OUT)
    outgoing = outgoing.slice(data.length)
    await send(1, ascii({seq:sequence, data, sha256:digest(data)}), WIRE)
  }
}

process.on('uncaughtException', () => quit(1))
process.on('unhandledRejection', () => quit(1))
main().catch(() => quit(1))
