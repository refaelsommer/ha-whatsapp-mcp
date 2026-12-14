// Parent stdin/stdout carry synthetic service calls. The child is the private worker.
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { createInterface } from 'node:readline'
import { createVoicePTY } from '../../clients/dot_voice_pty.mjs'
import { runVoiceHost, sha256 } from '../../clients/dot_voice_host.mjs'

const [python, script, mode] = process.argv.slice(2)
const worker = spawn(python, [script, '--worker', mode], { stdio: ['pipe', 'pipe', 'inherit'] })
const exited = once(worker, 'exit')
const source = createInterface({ input: worker.stdout })[Symbol.asyncIterator]()
const replies = createInterface({ input: process.stdin })
let nextId = 0
const pending = new Map()
replies.on('line', line => {
  const { id, value } = JSON.parse(line)
  const resolve = pending.get(id)
  pending.delete(id)
  resolve(value)
})

// Hold the eighth part's first page until report 0 is in flight, then let
// its continuation reach the host before the report receipt comes back.
let pageReady, reportStarted, continuation
const waiting = new Promise(resolve => { pageReady = resolve })
const release = new Promise(resolve => { reportStarted = resolve })
const observed = new Promise(resolve => { continuation = resolve })

async function call(args) {
  const id = ++nextId
  const value = await new Promise(resolve => {
    pending.set(id, resolve)
    process.stdout.write(JSON.stringify({ id, args }) + '\n')
  })
  if (mode === 'overlap') {
    if (args.progress_action === 'verify' && args.part === 6) await waiting
    if (args.progress_action === 'read' && args.part === 7 && args.byte_offset === 0) {
      pageReady()
      await release
    }
    if (args.progress_action === 'recognized' && args.part === 0) {
      reportStarted()
      await observed
    }
  }
  return value
}

const terminal = mode.startsWith('pty')
async function close() {
  worker.stdin.end(terminal ? '!\n' : undefined)
  await exited
}

async function writeLine(line) {
  if (!worker.stdin.write(line)) await once(worker.stdin, 'drain')
}

const io = terminal ? createVoicePTY({
  hash: sha256, terminate: close,
  async exchange(raw) {
    await writeLine(raw)
    return (await source.next()).value + '\n'
  },
}) : { readLine: async () => (await source.next()).value, writeLine, close }

try {
  const work = runVoiceHost({
    call, ...io, leaseExpires: Date.now() / 1000 + 240, signal: AbortSignal.timeout(mode === 'pty-boundary' ? 100000 : 40000), width: 8,
    readLine: async () => {
      const line = await io.readLine()
      if (line && mode === 'overlap') {
        const frame = JSON.parse(line)
        if (frame.op === 'read' && frame.part === 7 && frame.byte_offset === 196608) continuation()
      }
      return line
    },
  })
  if (mode.endsWith('wrong-receipt') || mode === 'revoke') {
    await assert.rejects(work, err => {
      assert.equal(err.code, mode === 'revoke' ? 'denied' : 'receipt')
      assert.equal(err.partial, undefined)
      return true
    })
  } else {
    const result = await work
    const boundary = mode === 'pty-boundary'
    assert.equal(result.completed, boundary ? 20 : 19)
    assert.equal(result.gaps, boundary ? 0 : 1)
    assert.equal(result.results.length, 20)
    // Translation belongs to the caller only after ordered recognition and cleanup.
    assert.equal(result.last_part, 19)
    const handoff = await call({progress_action: 'translating', part: result.last_part,
      part_sha256: result.last_part_sha256})
    assert.equal(handoff.state, 'reported')
    assert.equal(handoff.stage, 'translate')
    assert.equal(handoff.part, result.last_part)
    assert.equal(handoff.part_sha256, result.last_part_sha256)
    assert.equal(handoff.completed, result.completed)
    assert.equal(handoff.gaps, result.gaps)
    assert.equal(handoff.progress_percent, null)
    let start = 0
    for (const [index, part] of result.results.entries()) {
      const seconds = boundary ? 135 : index === 7 ? 71 : index || 70
      assert.equal(part.part, index)
      assert.equal(part.start_ms, start)
      start += seconds * 1000
      assert.equal(part.end_ms, start)
      if (!boundary && index === 1) {
        assert.equal(part.failure_stage, 'recognition')
        assert.equal(part.text, undefined)
      } else {
        assert.equal(part.text, 'קול ' + seconds * 16000)
      }
    }
  }
  assert.equal((await exited)[0], 0)
} finally {
  replies.close()
  process.stdin.pause()
  if (!worker.stdin.writableEnded) await close()
}
