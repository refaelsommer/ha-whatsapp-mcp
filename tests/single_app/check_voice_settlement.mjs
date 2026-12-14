// Synthetic, in-process proxy and raw PTY. No live provider or content.
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {setTimeout as sleep} from 'node:timers/promises'
import {sha256} from '../../clients/dot_voice_host.mjs'
import {createVoicePTY} from '../../clients/dot_voice_pty.mjs'
import {runVoiceProxy} from '../../clients/dot_voice_proxy.mjs'

const lease = () => Math.floor(Date.now()/1000)+270
const run = io => runVoiceProxy({...io,width:8,leaseExpires:lease()})

for (const confirmed of [false,true]) {
  test('a late exchange retains the original timeout when cleanup is ' +
    (confirmed?'confirmed':'uncertain'), async () => {
    const events=[]
    const io=createVoicePTY({
      hash:sha256,timeoutMs:20,cleanupTimeoutMs:250,
      async exchange() {
        events.push('start')
        await sleep(60)
        events.push('settle')
        throw Error('private provider')
      },
      terminate() {
        events.push('stop')
        if (!confirmed) throw Error('private cleanup')
      }
    })
    await assert.rejects(run(io),e=>{
      assert.equal(e.code,confirmed?'transport':'cleanup')
      assert.equal(e.substage,'pty_timeout')
      assert.equal(e.cleanup_confirmed,confirmed)
      if (!confirmed) {
        assert.equal(e.primary_code,'transport')
        assert.equal(e.cleanup_substage,'pty_cleanup_provider')
      }
      assert.equal(e.accepted_parts,0)
      assert.equal(e.last_settled_seq,1)
      assert.equal(e.exchange_settled,true)
      assert.ok(e.exchange_elapsed_ms>=50)
      assert.ok(e.elapsed_ms>=15)
      assert.ok(!JSON.stringify(e).includes('private'))
      return true
    })
    assert.deepEqual(events,['start','settle','stop'])
  })
}

test('a stalled provider cannot compete with a stop even after the cleanup deadline', async () => {
  let release, stops=0
  const wait=new Promise(resolve=>{release=resolve})
  const io=createVoicePTY({hash:sha256,timeoutMs:20,cleanupTimeoutMs:30,
    exchange:()=>wait,terminate(){stops++}})
  await assert.rejects(run(io),{code:'cleanup',primary_code:'transport',substage:'pty_timeout',
    cleanup_confirmed:false,cleanup_substage:'pty_cleanup_timeout',
    exchange_settled:false,last_settled_seq:0})
  assert.equal(stops,0)
  release('')
  await sleep(0)
  assert.equal(stops,1)
  await assert.rejects(io.close(),{code:'cleanup'})
  assert.equal(stops,1)
})

const read={part:0,progress_action:'read',byte_offset:0,byte_limit:196608,window:8}
const id={part:0,part_sha256:'a'.repeat(64)}
const verify={...id,progress_action:'verify'}
async function badReceipt(validLease) {
  const requests=[read,verify,verify,{...id,progress_action:'recognized'}]
  let n=0,next,queued=false
  const pending=()=>new Promise(resolve=>{next=resolve})
  return run({readLine:async()=>{
    if (n && !queued) await pending()
    queued=false
    if (n===requests.length) throw Error('private wire')
    return JSON.stringify({id:n+1,args:requests[n++]})
  },writeLine(){if (next) { next(); next=undefined } else queued=true},close(){throw Error('private cleanup')},
  call({progress_action:op}) {
    if (op==='read') return {...id,window:8,parts:1,part_complete:true,byte_offset:0,
      lease_expires:lease(),part_start_ms:0,part_end_ms:9000}
    if (op==='verify') return {...id,state:'authorized'}
    return {...id,state:'reported',stage:'recognition',completed:1,gaps:0,progress_percent:100,
      lease_expires:validLease?lease():0}
  }})
}

test('late cleanup cannot mask receipt count, expired slot deadline or expose partials',async()=>{
  for (const valid of [true,false]) {
    await assert.rejects(badReceipt(valid),e=>{
      assert.equal(e.code,'cleanup')
      assert.equal(e.primary_code,valid?'transport':'lease_deadline')
      assert.equal(e.accepted_parts,valid?1:0)
      if (!valid) assert.ok(e.oldest_slot_remaining_ms>0 && e.oldest_slot_remaining_ms<=270000)
      assert.equal(e.cleanup_substage,'bridge_cleanup')
      assert.ok(!e.partial && !e.stopped && !JSON.stringify(e).includes('private'))
      return true
    })
  }
})
