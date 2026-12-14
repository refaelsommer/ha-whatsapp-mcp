// A real Node controller, a synthetic Python-side peer and a synthetic HA caller.
// No credentials, model, WhatsApp connection or private media are used.
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { createHash } from 'node:crypto'
import { once } from 'node:events'
import { createInterface } from 'node:readline'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { sha256 } from '../../clients/dot_voice_host.mjs'
import { createVoicePTY } from '../../clients/dot_voice_pty.mjs'
import { runVoiceProxy } from '../../clients/dot_voice_proxy.mjs'

import { voiceAuthority } from '../../clients/dot_voice_authority.mjs'
import { runVoiceCourier } from '../../clients/dot_voice_courier.mjs'

const nodeHost = fileURLToPath(new URL('../../clients/dot_voice_node.mjs', import.meta.url))
const width = 8, pageSize = 196608, parts = 20
const digest = bytes => createHash('sha256').update(bytes).digest('hex')
const expiry = () => Math.floor(Date.now()/1000) + 250
const longClips = Array.from({length:parts}, (_, part) =>
  Buffer.alloc(part % 10 === 0 ? pageSize + 31302 : 320 + part, part + 1))
const ids = longClips.map(digest)
const text = part => 'תמלול ' + (part + 1)

function session(t, mode, fixed=false) {
  const short = ['short','preparing','malformed','late-cancel'].includes(mode)
  const gapIndex = mode === 'gap' ? 2 : -1
  const missed = part => Number(gapIndex>=0 && part>=gapIndex)
  const parts = short ? 1 : 20
  const duration = short ? 11000 : 60500
  const clips = short ? [Buffer.alloc(34000, 1)] : longClips
  const ids = clips.map(digest)
  const identity = part => ({part, part_sha256:ids[part]})
  function page(part, offset) {
    const bytes = clips[part].subarray(offset, offset + pageSize)
    const end = offset + bytes.length, complete = end === clips[part].length
    return {...identity(part), parts, window:width, lease_expires:expiry(), mime_type:'audio/ogg',
      part_start_ms:part*duration, part_end_ms:(part+1)*duration,
      part_bytes:clips[part].length, part_complete:complete, byte_offset:offset,
      byte_count:bytes.length, chunk_sha256:digest(bytes), audio_base64:bytes.toString('base64'),
      ...(!complete ? {next_byte_offset:end} : part+1 < parts ? {next_part:part+1} : {})}
  }

  const leaseExpires = expiry()
  const child = spawn(process.execPath, [nodeHost, String(width), String(leaseExpires), ...(fixed ? ['fixed-v1'] : [])],
    {stdio:['pipe','pipe','pipe','pipe','pipe']})
  const exited = once(child,'exit')
  t.after(async () => {
    if (child.exitCode === null && child.signalCode === null) child.kill('SIGKILL')
    await exited
  })
  const terminal = createInterface({input:child.stdout})[Symbol.asyncIterator]()
  const worker = createInterface({input:child.stdio[4]})[Symbol.asyncIterator]()
  // Like the Python peer, exit on EOF from the controller and close our
  // writer. Linux can retain an outstanding blocking read after close(3)
  // until the peer releases its end. Production also uses nonblocking pipes.
  child.stdio[4].once('end', () => child.stdio[3].end())
  const abort = new AbortController()
  const received = [], calls = [], reports = []
  let stderr = 0, stops = 0, active = 0, seq = 0, current = 0
  let unblock, held = false, overlap = false
  const delayed = new Promise(resolve => { unblock = resolve })
  child.stderr.on('data', data => { stderr += data.length })
  let slow=false, emptyReplies=0, exchanges=0
  const binding = {
    hash:sha256, timeoutMs:45000, cleanupTimeoutMs:30000,
    async exchange(raw) {
      assert.equal(++active, 1)
      try {
        assert.ok(raw.endsWith('\n') && raw.length <= 32768)
        child.stdin.write(raw)
        if (short && active && process.env.DOT_TEST_SLOW === '1' && calls.length === 0 && !slow) {
          slow=true
          await new Promise(resolve=>setTimeout(resolve,32500))
        }
        const response = await terminal.next()
        assert.equal(response.done, false)
        if (process.env.DOT_TEST_RTT === '1') await new Promise(resolve=>setTimeout(resolve,300))
        exchanges++
        if (JSON.parse(response.value).data === '') emptyReplies++
        return response.value + '\n'
      } finally { active-- }
    },
    async terminate() {
      assert.equal(++stops, 1)
      assert.equal(active, 0)
      child.stdin.end('!\n')
      assert.deepEqual(await exited, [0,null])
      if (mode==='late-cancel') abort.abort()
    },
  }
  const config={call,leaseExpires,width,signal:abort.signal}
  const runController=()=>fixed ? runVoiceCourier({...binding,signal:abort.signal,
    ...voiceAuthority({...config,current:()=>!abort.signal.aborted})}) :
    runVoiceProxy({...createVoicePTY(binding),...config})

  async function call(args) {
    const {part, progress_action:action} = args
    calls.push(action)
    // Model the RPC times separately from the physical terminal round trip.
    if (short && process.env.DOT_TEST_RPC === '1')
      await new Promise(resolve => setTimeout(resolve, {read:1900, verify:2000, recognized:2100}[action]))
    if (mode === 'success' && action === 'read' && part === 1) {
      assert.equal(current,0)
      held = true
      await delayed
      held = false
    } else assert.equal(part, current)
    if (action === 'read') {
      assert.deepEqual(args, {part, byte_offset:args.byte_offset,
        byte_limit:pageSize, window:width, progress_action:'read'})
      if (mode==='malformed') return {...page(part,args.byte_offset),state:'denied'}
      if (mode==='preparing' && calls.length===1) return {
        state:'processing',error_code:'TRANSCRIPTION_PREPARING',window:width,
        retry_after_seconds:1,lease_expires:expiry()}
      return page(part, args.byte_offset)
    }
    const failure = part===gapIndex && action!=='verify' ? {failure_stage:'decode'} : {}
    assert.deepEqual(args, {...identity(part), progress_action:action, ...failure})
    if (action === 'verify') {
      if (held && part === 0) overlap = true
      if (mode === 'revoke') return {error_code:'READ_NOT_GRANTED'}
      if (mode === 'cancel') {
        abort.abort()
        return new Promise(() => {})
      }
      return {state:'authorized', ...identity(part)}
    }
    assert.equal(action,part===gapIndex?'gap':'recognized')
    if (mode === 'receipt') return {state:'reported', stage:'recognition', ...identity(part),
      part_sha256:ids[part+1], completed:1, progress_percent:5, gaps:0, lease_expires:expiry()}
    reports.push(part)
    current++
    return {state:'reported', stage:'recognition', ...identity(part), ...failure,
      completed:current-missed(part), progress_percent:(current-missed(part))*100/parts, gaps:missed(part), lease_expires:expiry()}
  }

  function send(fields) {
    const line = JSON.stringify(fields).replace(/[^\x00-\x7f]/g,
      c => '\\u' + c.charCodeAt(0).toString(16).padStart(4,'0')) + '\n'
    child.stdio[3].write(line)
  }

  async function receive(op, id) {
    const line = await worker.next()
    assert.equal(line.done, false)
    const frame = JSON.parse(line.value)
    assert.equal(frame.id, id)
    received.push(op)
    return frame.reply
  }

  function request(op, args) {
    const id = ++seq
    send({id, op, ...args})
    return receive(op, id)
  }

  async function runWorker() {
    if (mode==='malformed') {
      send({op:'read',id:++seq,part:0,byte_offset:0})
      return
    }
    let nextRead
    for (let part=0; part<parts; part++) {
      let offset = 0
      do {
        const reply = nextRead
          ? await receive('read', nextRead)
          : await request('read',{part, byte_offset:offset})
        nextRead = undefined
        const bytes = Buffer.from(reply.audio_base64, 'base64')
        assert.equal(reply.part_sha256, ids[part])
        assert.equal(reply.chunk_sha256, digest(bytes))
        assert.ok(bytes.equals(clips[part].subarray(offset, offset+pageSize)))
        offset += bytes.length
        assert.equal(reply.part_complete, offset === clips[part].length)
      } while (offset < clips[part].length)
      if (mode === 'revoke' || mode === 'cancel') {
        send({op:'verify',id:++seq,...identity(part)})
        return
      }
      // Hold part 1's read until both part 0 authorizations reach the
      // worker, then unblock it only once report 0 has been acknowledged.
      if (part === 0 && mode === 'success') {
        nextRead = ++seq
        send({op:'read', id:nextRead, part:1, byte_offset:0})
      }
      for (let check=0; check<2; check++)
        assert.deepEqual(await request('verify',identity(part)),{state:'authorized',...identity(part)})
      if (mode === 'receipt') {
        send({op:'result',id:++seq,...identity(part), text:text(part)})
        return
      }
      const receipt = part===gapIndex
        ? await request('gap',{...identity(part),start_ms:part*duration,end_ms:(part+1)*duration,failure_stage:'decode'})
        : await request('result',{...identity(part), text:text(part)})
      assert.equal(receipt.state,'reported')
      assert.equal(receipt.part,part)
      assert.equal(receipt.part_sha256,ids[part])
      assert.equal(receipt.progress_percent,(part+1-missed(part))*100/parts)
      if (nextRead) {
        assert.ok(overlap && held)
        unblock()
      }
    }
    send({op:'done',completed:parts-missed(parts),gaps:missed(parts)})
  }

  return {
    run: async () => {
      const [outcome] = await Promise.all([
        runController(), runWorker(),
      ])
      return outcome
    },
    calls, received, reports, counts:()=>({emptyReplies,exchanges}),
    async checkExit() {
      assert.deepEqual(await exited,[0,null])
      assert.equal(stops,1)
      assert.equal(stderr,0)
      assert.equal((await worker.next()).done, true)
    },
  }
}

test('private Node bridge carries wide pages, verifies twice per part and returns 20 ordered results',
  {timeout:30000}, async t => {
    const f = session(t,'success')
    const value = await f.run()
    await f.checkExit()
    assert.deepEqual(f.reports, Array.from({length:parts}, (_, i) => i))
    assert.equal(f.calls.filter(op => op==='read').length,22)
    assert.equal(f.calls.filter(op => op==='verify').length,40)
    t.diagnostic(JSON.stringify(f.counts()))
    assert.ok(f.counts().exchanges < 140)
    assert.equal(value.completed,parts)
    assert.equal(value.gaps,0)
    assert.deepEqual(value.results.map(item => item.text), longClips.map((_, i) => text(i)))
    assert.equal(value.last_part_sha256,ids[19])
  })

for (const [mode,code] of [['revoke','denied'],['cancel','cancelled'],['receipt','receipt']]) {
  test('private Node bridge stops on ' + mode + ' without releasing text',
    {timeout:10000}, async t => {
      const f = session(t,mode)
      await assert.rejects(f.run(), err => err.code === code && err.partial === undefined)
      await f.checkExit()
      assert.deepEqual(f.calls,mode === 'receipt' ? ['read','read','verify','verify','recognized'] :
        ['read','read','verify'])
      assert.deepEqual(f.received,mode === 'receipt' ? ['read','read','verify','verify'] : ['read','read'])
      assert.deepEqual(f.reports,[])
    })
}

test('11-second single-page note closes after one exact receipt', {timeout:55000}, async t => {
  const f = session(t, 'short')
  const outcome = await f.run()
  await f.checkExit()
  assert.deepEqual(f.calls, ['read','verify','verify','recognized'])
  assert.deepEqual(f.reports, [0])
  t.diagnostic(JSON.stringify(f.counts()))
  assert.ok(f.counts().exchanges <= 8)
  assert.equal(outcome.completed, 1)
  assert.equal(outcome.results[0].text, text(0))
})

for (const mode of ['short','success','receipt','revoke','cancel']) {
  test('fixed commands under the real Node controller: '+mode,{timeout:60000},async t=>{
    const f=session(t,mode,true)
    if (mode==='short'||mode==='success') {
      const n=mode==='short'?1:20
      const result=await f.run()
      assert.equal(result.completed,n)
      assert.deepEqual(result.results.map(v=>v.text),Array.from({length:n},(_,i)=>text(i)))
      assert.deepEqual(f.reports,Array.from({length:n},(_,i)=>i))
      assert.equal(f.calls.filter(k=>k==='verify').length,2*n)
      assert.equal(f.calls.filter(k=>k==='read').length,n===1?1:22)
    } else {
      await assert.rejects(f.run(),e=>!e.partial && e.code===({receipt:'receipt',revoke:'denied',cancel:'cancelled'})[mode])
      assert.deepEqual(f.reports,[])
    }
    await f.checkExit()
    t.diagnostic(JSON.stringify(f.counts()))
  })
}

test('fixed commands preserve a confirmed gap, timestamps and all later parts',async t=>{
  const f=session(t,'gap',true)
  const result=await f.run()
  await f.checkExit()
  assert.equal(result.completed,19)
  assert.equal(result.gaps,1)
  assert.equal(f.calls.filter(k=>k==='gap').length,1)
  assert.deepEqual(result.results[2],{part:2,start_ms:121000,end_ms:181500,failure_stage:'decode'})
  assert.equal(result.results[19].text,text(19))
})
test('fixed commands wait for explicit preparation on the same page',async t=>{
  const f=session(t,'preparing',true)
  const result=await f.run()
  await f.checkExit()
  assert.equal(result.completed,1)
  assert.deepEqual(f.calls,['read','read','verify','verify','recognized'])
})
test('fixed commands discard success if cancelled at verified process exit',async t=>{
  const f=session(t,'late-cancel',true)
  await assert.rejects(f.run(),e=>e.code==='cancelled' && e.cleanup_confirmed && !e.partial)
  await f.checkExit()
  assert.deepEqual(f.reports,[0])
})
test('fixed commands refuse conflicting denied state before audio transfer',async t=>{
  const f=session(t,'malformed',true)
  await assert.rejects(f.run(),e=>e.cleanup_confirmed && !e.partial)
  await f.checkExit()
  assert.deepEqual(f.calls,['read'])
  assert.deepEqual(f.received,[])
})
