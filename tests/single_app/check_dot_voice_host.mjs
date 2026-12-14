// Synthetic host protocol only. No credentials, recordings or live RPCs.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createHash, webcrypto } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { runInNewContext } from 'node:vm'
import { runVoiceHost, sha256 } from '../../clients/dot_voice_host.mjs'

const wide = 196608
const digest = bytes => createHash('sha256').update(bytes).digest('hex')
const now = () => Math.floor(Date.now() / 1000)
function fixture(parts = 1, firstSize = 12) {
  const clips = Array.from({length: parts}, (_, i) => Buffer.alloc(i === 0 ? firstSize : 12, i + 1))
  const ids = clips.map(digest)
  let seq = 0, waiter, closed = 0, writing = 0, completed = 0, gaps = 0
  const queue = [], calls = [], abort = new AbortController()
  const reply = args => {
    const {part, progress_action: action, byte_offset: offset} = args
    const identity = {part, part_sha256: ids[part]}
    if (action === 'read') {
      const clip = clips[part], bytes = clip.subarray(offset, offset + wide)
      const end = offset + bytes.length, complete = end === clip.length
      return {...identity, mime_type:'audio/ogg', parts, part_start_ms:part*1000, part_end_ms:(part+1)*1000,
        window:8, byte_offset:offset, byte_count:bytes.length, audio_base64:bytes.toString('base64'),
        chunk_sha256:digest(bytes), part_bytes:clip.length, part_complete:complete, lease_expires:now()+290,
        ...(!complete ? {next_byte_offset:end} : part+1 < parts ? {next_part:part+1} : {})}
    }
    if (action === 'verify') return {...identity, state:'authorized'}
    if (action === 'gap') gaps++
    else completed++
    return {...identity, state:'reported', stage:'recognition', completed, gaps, lease_expires:now()+290,
      progress_percent:Math.floor(100*completed/parts),
      ...(action === 'gap' ? {failure_stage:args.failure_stage} : {})}
  }
  function dispatch(value) {
    const line = typeof value === 'string' ? value : JSON.stringify(value)
    if (!waiter) queue.push(line)
    else {
      const ready = waiter
      waiter = null
      ready(line)
    }
  }
  function send(op, part = 0, fields = {}) {
    dispatch({op, id:++seq, part, ...(op === 'read' ? {byte_offset:0} : {part_sha256:ids[part]}), ...fields})
  }
  const api = {
    abort, calls, send, dispatch, ids,
    run: async options => {
      const {provider = reply, receive, ...other} = options
      try {
        return await runVoiceHost({
          signal:abort.signal, leaseExpires:now()+240,
          async call(args, {signal}) {
            assert.ok(!signal.aborted)
            calls.push({...args})
            return {...await provider(args, reply), executor_token:'redacted', other_private:'hidden'}
          },
          async readLine() {
            if (queue.length) return queue.shift()
            return new Promise(r => { waiter = r })
          },
          async writeLine(line) {
            assert.equal(++writing, 1)
            assert.equal(line.at(-1), '\n')
            assert.ok(!line.includes('redacted') && !line.includes('hidden'))
            await Promise.resolve()
            const {id, reply} = JSON.parse(line)
            receive?.(id, reply)
            writing--
          },
          close() { closed++; waiter?.(null) },
          ...other,
        })
      } finally { assert.equal(closed, 1) }
    },
  }
  return api
}

test('real pending shape followed by ordered wide pages with exact lease and digest', {timeout:4000}, async () => {
  const f = fixture(1, wide+1)
  f.send('read')
  const r = await f.run({
    provider(args, reply) {
      if (f.calls.length === 1) return {window:8,state:'processing',error_code:'TRANSCRIPTION_PREPARING',
        lease_expires:now()+290,retry_after_seconds:1}
      return reply(args)
    },
    receive(id, reply) {
      if (id === 1) f.send('read', 0, {byte_offset:reply.next_byte_offset})
      if (id === 2 || id === 3) f.send('verify')
      if (id === 4) f.send('result', 0, {text:'test'})
      if (id === 5) f.dispatch({op:'done',completed:1,gaps:0})
    },
  })
  assert.deepEqual(f.calls[0], f.calls[1])
  assert.deepEqual(f.calls[2], {part:0, byte_offset:wide, byte_limit:wide, window:8, progress_action:'read'})
  assert.equal(r.results[0].text,'test')
  assert.equal(r.last_part_sha256,f.ids[0])
  assert.deepEqual(f.calls.slice(3).map(c => Object.keys(c).sort()),
    Array(3).fill(['part','part_sha256','progress_action']))
})

test('verification and ordered gap progress continue while read is blocked', {timeout:2000}, async () => {
  const f = fixture(2)
  let resume
  const order = []
  f.send('read')
  const r = await f.run({
    provider(args, reply) {
      if (args.part === 1 && args.progress_action === 'read') {
        return new Promise(resolve => { resume = () => resolve(reply(args)) })
      }
      return reply(args)
    },
    receive(id) {
      order.push(id)
      if (id === 1) { f.send('read',1); f.send('verify') }
      if (id === 3 || id === 4) f.send('verify')
      if (id === 5) f.send('gap',0,{failure_stage:'recognition',start_ms:0,end_ms:1000})
      if (id === 6) resume()
      if (id === 2 || id === 7) f.send('verify',1)
      if (id === 8) f.send('result',1,{text:'second'})
      if (id === 9) f.dispatch({op:'done',completed:1,gaps:1})
    },
  })
  assert.deepEqual(order,[1,3,4,5,6,2,7,8,9])
  assert.deepEqual(r.results,[{part:0,start_ms:0,end_ms:1000,failure_stage:'recognition'},
    {part:1,start_ms:1000,end_ms:2000,text:'second'}])
})

for (const change of [
  {window:1}, {part:1}, {part_sha256:'a'.repeat(64)}, {chunk_sha256:'b'.repeat(64)},
  {byte_count:5}, {part_complete:false}, {next_part:null}, {byte_offset:1}, {lease_expires:now()-1},
  {isError:true}, {state:'processing',error_code:'TRANSCRIPTION_BUSY',retry_after_seconds:1},
  {state:'failed',error_code:'TRANSCRIPTION_PREPARING'}, {state:'processing',retry_after_seconds:0},
]) {
  test('refuse bad page without replay ' + Object.keys(change).join(','), async () => {
    const f = fixture()
    f.send('read')
    await assert.rejects(f.run({provider:(args, reply) => ({...reply(args),...change})}))
    assert.equal(f.calls.length,1)
  })
}

test('a lost or mismatched receipt cannot expose the unconfirmed result or retry',async () => {
  for (const patch of [null,{completed:0},{part:1},{part_sha256:'different'},{gaps:1},
    {progress_percent:0},{stage:'other'},{failure_stage:'decode'},{error_code:'denied'}]) {
    const f = fixture()
    f.send('read')
    await assert.rejects(f.run({
      provider(args, reply) {
        if (args.progress_action !== 'recognized') return reply(args)
        if (!patch) throw new Error('raw private payload')
        return {...reply(args),...patch}
      },
      receive(id) {
        if (id <= 2) f.send('verify')
        else f.send('result',0,{text:'private transcript'})
      },
    }), err => !err.partial && !String(err).includes('private'))
    assert.equal(f.calls.filter(c => c.progress_action === 'recognized').length,1)
  }
})

test('only conclusive local failure allows earlier confirmed partials', async () => {
  for (const stage of ['decode','recognition','lease_deadline','transport','authorization','cancelled','integrity','receipt']) {
    const f = fixture(2)
    f.send('read')
    await assert.rejects(f.run({
      receive(id) {
        if (id <= 2) f.send('verify')
        if (id === 3) f.send('result',0,{text:'first'})
        if (id === 4) f.dispatch({op:'failed',stage})
      },
    }), err => err.code === stage && (['decode','recognition'].includes(stage) ?
      err.partial.results[0].text === 'first' : !err.partial))
  }
})

test('abort promptly with outstanding RPC and no retries', {timeout:1000}, async () => {
  const f = fixture()
  f.send('read')
  await assert.rejects(f.run({provider() {
    queueMicrotask(() => f.abort.abort())
    return new Promise(() => {})
  }}), {code:'cancelled'})
  assert.equal(f.calls.length,1)
})
test('never contact HA after expiry, bad ID or oversized lines', async () => {
  for (const [line, options] of [
    ['x'.repeat(524289),{}], [{op:'read',part:0,id:2,byte_offset:0},{}],
    [{op:'read',part:0,id:1,byte_offset:0},{leaseExpires:now()+5}],
  ]) {
    const f = fixture()
    f.dispatch(line)
    await assert.rejects(f.run(options))
    assert.equal(f.calls.length,0)
  }
})
test('verify denial and unverified result stop before any report',async () => {
  for (const kind of ['verify','result']) {
    const f = fixture()
    f.send('read')
    await assert.rejects(f.run({
      provider(args,reply) {
        if (args.progress_action === 'verify') return {state:'authorized',part:0,part_sha256:f.ids[0]+'wrong'}
        return reply(args)
      },
      receive() { f.send(kind,0,kind==='result'?{text:'unauthorized'}:{}) },
    }))
    assert.equal(f.calls.some(c=>c.progress_action==='recognized'),false)
  }
})

test('diagnostics contain only approved codes and numeric durations',async () => {
  const f = fixture(), metrics = []
  f.send('read')
  await assert.rejects(f.run({
    timing(metric) { metrics.push(metric); throw new Error('ignored') },
    provider() { return {state:'failed',error_code:'AUDIO_TOO_LARGE',failed_stage:'download',
      limit_bytes:838860800, detail:'private string'} },
  }), err => err.code === 'denied' && err.error_code === 'AUDIO_TOO_LARGE' &&
    err.failed_stage === 'download' && err.limit_bytes === 838860800 &&
    !JSON.stringify(err).includes('private string'))
  assert.equal(metrics.length,1)
  assert.deepEqual(Object.keys(metrics[0]),['read_ms'])
  assert.ok(Number.isFinite(metrics[0].read_ms))
})

test('no web AbortController, injected hashing and decoder, timing callbacks can reject', async () => {
  const f = fixture(), metrics = [], NativeController = globalThis.AbortController
  f.send('read')
  try {
    globalThis.AbortController = undefined
    await f.run({
      hash:digest, unbase64:value => Buffer.from(value,'base64'),
      async timing(metric) { metrics.push(metric); throw Error('observer') },
      receive(id) {
        if (id <= 2) f.send('verify')
        if (id === 3) f.send('result',0,{text:'test'})
        if (id === 4) f.dispatch({op:'done',completed:1,gaps:0})
      },
    })
  } finally { globalThis.AbortController = NativeController }
  assert.deepEqual(metrics.flatMap(Object.keys),
    ['read_ms','verify_ms','verify_ms','verify_to_result_ms','report_ms'])
  assert.ok(metrics.flatMap(Object.values).every(Number.isFinite))
})

const source = readFileSync(new URL('../../clients/dot_voice_host.mjs', import.meta.url), 'utf8')
// Bare VM supplies only ECMAScript builtins, matching restricted Code Mode.
const bare = runInNewContext(source.replace(/^export /gm, '') +
  '\n;({runVoiceHost, size, decode, sha256})')
test('plain JavaScript helpers match Node and WebCrypto across padding and page boundaries', async () => {
  for (const length of [0,1,2,3,4,55,56,57,63,64,65,119,120,12345,wide-1,wide,wide+1,512000]) {
    const bytes = Buffer.alloc(length)
    for (let i = 0; i < length; i++) bytes[i] = (i*131+255) % 256
    const check = Buffer.from(await webcrypto.subtle.digest('SHA-256', bytes)).toString('hex')
    assert.equal(sha256(bytes), digest(bytes))
    assert.equal(bare.sha256(bytes), check)
    if (length <= wide) assert.deepEqual(Buffer.from(bare.decode(bytes.toString('base64'))), bytes)
  }
  for (const text of ['','ascii','🤖 עברית','\ud83d','\ud83d\ud83d\ude00','א'.repeat(65537)]) {
    assert.equal(bare.size(text), Buffer.byteLength(text,'utf8'))
  }
  for (const token of ['AA','AAa=','AB==','A=AA','A===','💬AA','AA\n=','____']) {
    assert.throws(() => bare.decode(token), {code:'integrity'})
  }
})

test('restricted host executes the whole loop with injected timers only', async () => {
  const bytes = Buffer.from('whatsapp synthetic audio')
  const part_sha256 = digest(bytes)
  const identity = {part:0, part_sha256}
  let index = 0, closed = false
  const lines = [
    {id:1,op:'read',part:0,byte_offset:0},
    {id:2,op:'verify',...identity}, {id:3,op:'verify',...identity},
    {id:4,op:'result',...identity,text:'🤖 שלום'},
    {op:'done',completed:1,gaps:0},
  ]
  let emit
  const ready = []
  function publish() {
    const frame = JSON.stringify(lines[index++])
    if (emit) { emit(frame); emit = undefined }
    else ready.push(frame)
  }
  publish()
  const r = await bare.runVoiceHost({
    leaseExpires:now()+200, setTimer:setTimeout, clearTimer:clearTimeout,
    call:async ({progress_action: action}) => {
      if (action === 'read') return {...identity,parts:1,window:8,mime_type:'audio/ogg',
        part_start_ms:0,part_end_ms:1000,byte_offset:0,byte_count:bytes.length,part_bytes:bytes.length,
        part_complete:true,chunk_sha256:part_sha256,audio_base64:bytes.toString('base64'),lease_expires:now()+240}
      if (action === 'verify') return {...identity,state:'authorized'}
      return {...identity,state:'reported',stage:'recognition',completed:1,gaps:0,
        progress_percent:100,lease_expires:now()+240}
    },
    readLine:async () => ready.length ? ready.shift() : new Promise(r => { emit = r }),
    writeLine:async () => publish(),
    close:async () => { closed = true },
  })
  assert.equal(r.results[0].text,'🤖 שלום')
  assert.ok(closed)
  await assert.rejects(bare.runVoiceHost({leaseExpires:now()+200,close:async () => {}}), {code:'timers'})
})

test('only conclusive local failure gives the verified unresolved head as a stop cursor', async () => {
  for (const stage of ['decode','recognition','authorization','lease_deadline','transport','integrity','receipt','cancelled']) {
    const f = fixture(3)
    f.send('read')
    await assert.rejects(f.run({
      receive(id) {
        if (id === 1 || id === 2) f.send('verify')
        if (id === 3) f.send('result',0,{text:'done'})
        if (id === 4) f.send('read',1)
        if (id === 5) f.send('verify',1)
        if (id === 6) f.send('read',2)
        if (id === 7) f.send('verify',2)
        if (id === 8) f.dispatch({op:'failed',stage})
      },
    }), err => {
      assert.equal(err.code,stage)
      if (stage === 'decode' || stage === 'recognition') {
        assert.deepEqual(err.stopped,{progress_action:'stopped',part:1,
          part_sha256:f.ids[1],failure_stage:stage})
        assert.equal(err.partial.results.length,1)
      } else assert.equal(err.stopped, undefined)
      return true
    })
    assert.ok(!f.calls.some(c => c.progress_action === 'stopped'))
  }
})

test('a loaded page alone never supplies a stop cursor', async () => {
  const f = fixture()
  f.send('read')
  await assert.rejects(f.run({receive() { f.dispatch({op:'failed',stage:'decode'}) }}),
    err => err.code === 'decode' && !err.stopped)
})

test('later page renewal cannot extend a pending part through its release reserve', async t => {
  let ms = Date.now()
  t.mock.method(Date, 'now', () => ms)
  const f = fixture(2)
  f.send('read')
  await assert.rejects(f.run({
    receive(id) {
      if (id === 1) { ms += 200000; f.send('read', 1) }
      if (id === 2) { ms += 76000; f.send('verify', 0) }
    },
  }), {code:'lease_deadline'})
  assert.deepEqual(f.calls.map(c => c.progress_action), ['read','read'])
})

test('long work can outlive the initial lease, but never the one-hour job budget', async t => {
  let ms = Date.now()
  t.mock.method(Date, 'now', () => ms)
  for (const [seconds, expected] of [[135, 20], [200, 17]]) {
    const f = fixture(20)
    f.send('read')
    const work = f.run({
      receive(id, reply) {
        const part = Math.floor((id-1) / 4)
        if (id % 4 === 1) f.send('verify', part)
        if (id % 4 === 2) { ms += seconds * 1000; f.send('verify', part) }
        if (id % 4 === 3) f.send('result', part, {text:'generated'})
        if (id % 4 === 0) {
          assert.equal(reply.completed, part+1)
          if (part === 19) f.dispatch({op:'done',completed:20,gaps:0})
          else f.send('read', part+1)
        }
      },
    })
    if (expected === 20) assert.equal((await work).completed, 20)
    else await assert.rejects(work, {code:'lease_deadline'})
    assert.equal(f.calls.filter(c => c.progress_action === 'recognized').length, expected)
  }
})

test('transport failure exposes only the failing boundary and verified receipt count', async () => {
  for (const [step, stage] of [['read','mcp_read'],['verify','mcp_verify'],['recognized','mcp_report']]) {
    const f = fixture(2)
    f.send('read')
    await assert.rejects(f.run({
      provider(args, reply) {
        if (args.part === 1 && args.progress_action === step) {
          if (step === 'verify') return {isError:true,error_code:'private',failed_stage:'private'}
          throw Error('private')
        }
        return reply(args)
      },
      receive(id) {
        const part = Math.floor((id-1)/4)
        if (id%4 === 1 || id%4 === 2) f.send('verify',part)
        else if (id%4 === 3) f.send('result',part,{text:'private'})
        else f.send('read',1)
      },
    }), e => e.code === 'transport' && e.substage === stage && e.accepted_parts === 1 &&
      e.elapsed_ms >= 0 && (step === 'read' || e.oldest_slot_remaining_ms > 0) &&
      !e.partial && !e.stopped && !JSON.stringify(e).includes('private'))
    assert.equal(f.calls.filter(c=>c.part===1 && c.progress_action===step).length,1)
  }
})

test('transport strips provider details and retains reviewed PTY stage', async () => {
  for (const [cause, expected] of [[{substage:'pty_timeout'},'pty_timeout'],
    [{substage:'private'},'bridge_read'], [{get substage(){throw Error('private')}},'bridge_read']]) {
    await assert.rejects(fixture().run({async readLine(){throw cause}}),
      e=>e.code==='transport' && e.substage===expected && e.accepted_parts===0 &&
        !JSON.stringify(e).includes('private'))
  }
})
