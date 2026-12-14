// No actual terminal, network, credentials, recording or model required.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { runInNewContext } from 'node:vm'
import { sha256 } from '../../clients/dot_voice_host.mjs'
import { createVoicePTY } from '../../clients/dot_voice_pty.mjs'

const digest = s => createHash('sha256').update(s, 'ascii').digest('hex')
const packet = (seq, data) => JSON.stringify({seq, data, sha256: digest(data)}) + '\n'
const transport = {code: 'transport'}
function deferred() {
  let resolve
  const promise = new Promise(r => { resolve = r })
  return {promise, resolve}
}

test('wide page, concurrent control frames and escaped Hebrew in a restricted JS context', async () => {
  const code = readFileSync(new URL('../../clients/dot_voice_pty.mjs', import.meta.url), 'utf8')
  const create = runInNewContext(code.replace('export function', 'function') + '\ncreateVoicePTY')
  let seq = 0, input = '', active = 0, closed = 0
  const first = '{"id":1,"reply":{"audio_base64":"' + 'A'.repeat(262144) + '"}}\n'
  const second = '{"id":2,"reply":{"state":"authorized"}}\n'
  const text = '{"text":"' + '\\u05d0'.repeat(5700) + '"}\n'
  const notice = '{"op":"done"}\n'
  let outgoing = text + notice
  const io = create({
    hash: sha256, setTimer: setTimeout, clearTimer: clearTimeout,
    terminate() { closed++; assert.equal(active, 0) },
    async exchange(line) {
      assert.equal(++active, 1)
      assert.ok(line.endsWith('\n') && line.length <= 32768)
      const request = JSON.parse(line)
      assert.equal(request.seq, ++seq)
      assert.equal(request.sha256, digest(request.data))
      assert.ok(request.data.length <= 32000)
      input += request.data
      const fragment = outgoing.slice(0, 14999)
      outgoing = outgoing.slice(fragment.length)
      await Promise.resolve()
      active--
      return packet(seq, fragment)
    },
  })
  const [a, b] = await Promise.all([io.readLine(), io.readLine(), io.writeLine(first), io.writeLine(second)])
  assert.equal(a, text)
  assert.equal(JSON.parse(a).text, 'א'.repeat(5700))
  assert.equal(b, notice)
  assert.equal(input, first + second)
  assert.equal(seq, 11) // one idle request, 9 page fragments and one control
  await Promise.all([io.close(), io.close()])
  assert.equal(closed, 1)
})

test('one pending read allows a queued write without a second exchange or an empty call', async () => {
  const started = deferred(), resume = deferred()
  const sent = []
  const io = createVoicePTY({
    hash: sha256, terminate() {},
    async exchange(raw) {
      const {seq, data} = JSON.parse(raw)
      sent.push(data)
      if (seq === 1) {
        started.resolve()
        await resume.promise
      }
      return packet(seq, data ? '{}\n' : '')
    },
  })
  const received = io.readLine()
  await started.promise
  const sentLine = io.writeLine('{"id":7}\n')
  assert.deepEqual(sent, [''])
  resume.resolve()
  assert.equal(await received, '{}\n')
  await sentLine
  await io.close()
  assert.deepEqual(sent, ['', '{"id":7}\n'])
})

test('incomplete physical response drains the same frame without repeating a write', async () => {
  const response = packet(1, '{"op":"read"}\n')
  const fragments = ['', response.slice(0, 8), response.slice(8, -1), '\n']
  let calls = 0
  const io = createVoicePTY({
    hash: sha256, terminate() {},
    exchange(raw) {
      assert.equal(raw, calls++ === 0 ? packet(1, '{}\n') : '?\n')
      return fragments.shift()
    },
  })
  await io.writeLine('{}\n')
  assert.equal(await io.readLine(), '{"op":"read"}\n')
  await io.close()
  assert.equal(calls, 4)
})

test('tampered, malformed, out-of-order, non-ASCII and oversized frames stop and reap', async () => {
  for (const output of [packet(2, ''), packet(1, 'x').replace('"x"', '"y"'), packet(1, 'א'),
    packet(1, 'a'.repeat(15001)), 'x'.repeat(32769), 'not JSON\n', packet(1, '') + packet(1, '')]) {
    let closed = 0, calls = 0
    const io = createVoicePTY({
      hash: sha256, exchange() { calls++; return output }, terminate() { closed++ },
    })
    await assert.rejects(io.readLine(), transport)
    await assert.rejects(io.writeLine('{}\n'), transport)
    await io.close()
    assert.equal(closed, 1)
    assert.equal(calls, 1)
  }
})

test('closing during a request drops unsent bytes and waits for the active exchange', async () => {
  const started = deferred(), resume = deferred()
  let calls = 0, closed = 0
  const io = createVoicePTY({
    hash: sha256, terminate() { closed++ },
    async exchange() { calls++; started.resolve(); await resume.promise; return packet(1, '') },
  })
  const cancelled = {...transport, substage: 'pty_closed'}
  const pending = Promise.all([assert.rejects(io.readLine(), cancelled),
    assert.rejects(io.writeLine('{}\n'), cancelled)])
  await started.promise
  const closing = io.close()
  await pending
  assert.equal(closed, 0)
  resume.resolve()
  await closing
  assert.equal(calls, 1)
  assert.equal(closed, 1)
})

test('timed-out physical exchange settles before termination, including partial drains', async () => {
  for (const drain of [false, true]) {
    const events = []
    let calls = 0
    const io = createVoicePTY({
      hash: sha256, timeoutMs: 40,
      async exchange(raw) {
        if (++calls === 1 && drain) return '{'
        assert.equal(raw === '?\n', drain)
        await new Promise(resolve => setTimeout(resolve, 170))
        events.push('settled')
        if (drain) throw Error('private provider error')
        return packet(1, 'late\n')
      },
      terminate() { events.push('terminated') },
    })
    await assert.rejects(io.readLine(), {...transport, substage: 'pty_timeout'})
    await Promise.all([io.close(), io.close()])
    assert.deepEqual(events, ['settled', 'terminated'])
    assert.equal(calls, drain ? 2 : 1)
  }
})

test('cleanup expiry never overlaps a stuck exchange; late settlement triggers one reap', async () => {
  const started = deferred(), resume = deferred(), reaped = deferred()
  let calls = 0, closed = 0
  const io = createVoicePTY({
    hash: sha256, timeoutMs: 20, cleanupTimeoutMs: 35,
    async exchange() {
      calls++
      started.resolve()
      await resume.promise
      throw Error('private provider error')
    },
    terminate() {
      closed++
      reaped.resolve()
      throw Error('private cleanup error')
    },
  })
  const pending = assert.rejects(io.readLine(), transport)
  await started.promise
  const closing = io.close()
  await pending
  await assert.rejects(closing, {message: 'cleanup', substage: 'pty_cleanup_timeout'})
  assert.equal(closed, 0)
  resume.resolve()
  await reaped.promise
  await assert.rejects(io.close(), {message: 'cleanup'})
  assert.equal(calls, 1)
  assert.equal(closed, 1)
})

test('transport and reaping failures stay bounded and keep provider text private', async () => {
  for (const slow of [true, false]) {
    let calls = 0, closed = 0
    const io = createVoicePTY({
      hash: sha256, timeoutMs: 30, cleanupTimeoutMs: 35,
      exchange() { calls++; throw Error('sensitive') },
      async terminate() {
        closed++
        if (slow) await new Promise(resolve => setTimeout(resolve, 70))
        throw Error('sensitive')
      },
    })
    await assert.rejects(io.readLine(), {message: 'transport', substage: 'pty_provider'})
    await assert.rejects(io.close(), {message: 'cleanup', code: 'cleanup',
      substage: slow ? 'pty_cleanup_timeout' : 'pty_cleanup_provider'})
    assert.equal(calls, 1)
    assert.equal(closed, 1)
  }
})

test('a scrubbed substage reaches all waiters without provider claims or parser text', async () => {
  const hostile = new Proxy({code:'cleanup', substage:'pty_timeout', text:'private'}, {
    get() { assert.fail('inspected hostile provider output') }
  })
  for (const [expected, exchange, hash = sha256] of [
    ['pty_provider', () => { throw hostile }],
    ['pty_provider', async () => { throw {substage:'pty_digest',message:'private'} }],
    ['pty_frame', () => 'private\n'],
    ['pty_frame', () => packet(99, 'private')],
    ['pty_digest', () => packet(1, 'private').replace('private', 'changed')],
    ['pty_digest', () => packet(1, ''), () => { throw hostile }],
  ]) {
    const io = createVoicePTY({hash, exchange, terminate() {}})
    const check = error => {
      assert.equal(error.message, 'transport')
      assert.deepEqual({...error}, {code:'transport', substage:expected})
      assert.equal(error.cause, undefined)
      assert.ok(!error.stack.includes('private'))
      return true
    }
    await Promise.all([assert.rejects(io.readLine(), check), assert.rejects(io.writeLine('{}\n'), check)])
    await io.close()
    await assert.rejects(io.readLine(), {...transport, substage:'pty_closed'})
  }
})

test('quoted input falls back to smaller physical fragments', async () => {
  const text = JSON.stringify({text: '"'.repeat(32768)}) + '\n'
  let input = ''
  const io = createVoicePTY({
    hash: sha256, terminate() {},
    exchange(raw) {
      assert.ok(raw.length <= 32768)
      const {seq, data} = JSON.parse(raw)
      input += data
      return packet(seq, '')
    },
  })
  await io.writeLine(text)
  assert.equal(input, text)
  await io.close()
})

test('a never-settling exchange reports cleanup uncertainty without a competing write', async () => {
  let calls = 0, closed = 0
  const io = createVoicePTY({
    hash: sha256, timeoutMs: 20, cleanupTimeoutMs: 25,
    exchange() { calls++; return new Promise(() => {}) },
    terminate() { closed++ },
  })
  await assert.rejects(io.readLine(), transport)
  await assert.rejects(io.close(), {code: 'cleanup'})
  await assert.rejects(io.writeLine('{}\n'), transport)
  assert.equal(calls, 1)
  assert.equal(closed, 0)
})

test('a slow nonempty write inside the explicit hosted budget is delivered once', {timeout: 35000}, async () => {
  let calls = 0, stops = 0
  const io = createVoicePTY({
    hash:sha256, timeoutMs:25000, cleanupTimeoutMs:30000,
    async exchange(raw) {
      assert.ok(raw.endsWith('\n'))
      const frame = JSON.parse(raw)
      assert.equal(++calls, 1)
      await new Promise(resolve => setTimeout(resolve,12559))
      return packet(frame.seq, 'ready\n')
    },
    async terminate() { stops++ },
  })
  assert.equal(await io.readLine(), 'ready\n')
  await io.close()
  assert.deepEqual([calls,stops],[1,1])
})

import {profileVoiceExchange} from '../../clients/dot_voice_profile.mjs'

test('per-session telemetry separates physical writes, partial drains and idle checks without content', async () => {
  let time = 0, calls = 0
  const privateValue = 'must-never-appear'
  const fault = new Error(privateValue)
  const profile = profileVoiceExchange(async line => {
    time += ++calls
    if (calls === 6) throw fault
    return line
  }, () => time)
  const lines = [packet(1, '{"id":1,'), '?\n', packet(2, '"reply":{}}\n'),
    packet(3, JSON.stringify({reply: {audio_base64: privateValue}}) + '\n'),
    packet(4, '{"reply":{"state":"authorized"}}\n')]
  for (const line of lines) assert.equal(await profile.exchange(line), line)
  const before = profile.snapshot()
  await assert.rejects(profile.exchange(packet(5, '')), e => e === fault)
  const result = profile.snapshot()
  assert.equal(before.ping.calls, 0)
  assert.deepEqual(Object.values(result).map(b => b.calls), [3,1,1,1])
  assert.equal(result.data.elapsed_ms, 8)
  assert.equal(result.data.max_ms, 4)
  assert.equal(result.drain.elapsed_ms, 2)
  assert.equal(result.ping.failures, 1)
  assert.equal(result.ping.output, 0)
  assert.equal(calls, 6)
  for (const bucket of Object.values(result)) assert.ok(Object.values(bucket).every(Number.isFinite))
  assert.ok(!JSON.stringify(result).includes(privateValue))
})
