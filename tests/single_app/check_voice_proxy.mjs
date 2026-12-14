// No network, audio, secrets or live messages. Challenge the credential boundary.
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {runVoiceProxy} from '../../clients/dot_voice_proxy.mjs'

const read={part:0,progress_action:'read',byte_offset:0,byte_limit:196608,window:8}
const leaseExpires=()=>Math.floor(Date.now()/1000)+290
async function probe(message, options={}) {
  let sent=false,closed=0
  try {
    return await runVoiceProxy({leaseExpires:leaseExpires(),width:8,
      readLine:async()=>{ if(sent) return new Promise(()=>{})
        sent=true; return JSON.stringify(message) },
      writeLine:()=>{},...options,close(){closed++; return options.close?.()}})
  } finally {assert.equal(closed,1)}
}

test('child cannot select source, bind credentials or issue writes',async()=>{
  let calls=0
  for(const change of [{account_ref:'forged'}, {executor_token:'forged'}, {chat_jid:'other'},
    {window:9}, {byte_limit:0}, {part:1}, {progress_action:'preflight'}, {progress_action:'stopped'},
    {progress_action:'recognized'}, {progress_action:'translating'}, {progress_action:'verify'}]){
    await assert.rejects(probe({id:1,args:{...read,...change}},{call:()=>{calls++}}),
      e=>['integrity','authorization'].includes(e.code)&&!e.partial)
  }
  assert.equal(calls,0)
})

test('no release from a premature final, unauthorized data or arbitrary provider error',async()=>{
  await assert.rejects(probe({op:'done',outcome:{results:[]}}),{code:'receipt'})
  await assert.rejects(probe({id:1,args:read},{call(){throw Error('private')}}),
    e=>e.code==='transport'&&e.substage==='mcp_read'&&!JSON.stringify(e).includes('private'))
  await assert.rejects(probe({}, {readLine(){throw Object.assign(Error('private'),
    {code:'transport',accepted_parts:0,substage:'private'})}}),e=>e.substage==='bridge'&&!String(e).includes('private'))
})

test('expired launch never starts a call', async()=>{
  let calls=0
  await assert.rejects(probe({id:1,args:read},{leaseExpires:leaseExpires()-280,call(){calls++}}),
    {code:'lease_deadline'})
  assert.equal(calls,0)
})

test('public server reasons survive a second cleanup failure without leaking payloads', async()=>{
  for (const clean of [false,true]) {
    const call=async()=>({state:'failed',error_code:'AUDIO_DURATION_UNSUPPORTED',
      failed_stage:'decode',limit_seconds:2700,limit_bytes:1234,detail:'private'})
    await assert.rejects(probe({id:1,args:read},{call,...(clean?{}:{close(){throw Error('private')}})}),
      e=>e.code===(clean?'denied':'cleanup') && e.failed_stage==='decode' &&
        e.substage==='mcp_read' && e.error_code==='AUDIO_DURATION_UNSUPPORTED' &&
        e.limit_seconds===2700 && !('limit_bytes' in e) && !JSON.stringify(e).includes('private'))
  }
  const call=()=>({state:'failed',error_code:'private',failed_stage:'private',limit_seconds:23})
  await assert.rejects(probe({id:1,args:read},{call}),e=>!e.error_code && !e.failed_stage &&
    !e.limit_seconds && !JSON.stringify(e).includes('private'))
})

test('a pending first read needs no terminal poll and a late reply cannot resume after abort',async()=>{
  const controller=new AbortController()
  let reads=0,writes=0,calls=0,release,entered
  const started=new Promise(r=>{entered=r})
  const pending=new Promise(r=>{release=r})
  const result=probe({},{
    signal:controller.signal,
    readLine:async()=>{reads++;return JSON.stringify({id:1,args:read})},
    writeLine(){writes++},
    call(){calls++;entered();return pending}
  })
  await started
  await new Promise(r=>setImmediate(r))
  assert.equal(reads,1)
  controller.abort()
  await assert.rejects(result,{code:'cancelled',cleanup_confirmed:true})
  release({state:'processing',window:8,lease_expires:leaseExpires(),retry_after_seconds:1})
  await new Promise(r=>setImmediate(r))
  assert.deepEqual([calls,reads,writes],[1,1,0])
})

for (const expired of [true,false]) {
  test(expired ? 'lease reserve interrupts a quiet first read' :
    'quiet budget resumes the reader without resubmitting the pending RPC', {timeout:30000},async()=>{
    let calls=0,reads=0,writes=0,release
    const pending=new Promise(r=>{release=r})
    const began=Date.now()
    const result=probe({},{
      leaseExpires:expired ? began/1000+15.5 : leaseExpires(),
      readLine:async()=>{
        if (++reads===1) return JSON.stringify({id:1,args:read})
        return JSON.stringify({op:'failed',code:'integrity'})
      },
      writeLine(){writes++},
      call(){calls++;return pending}
    })
    await assert.rejects(result,{code:expired?'lease_deadline':'integrity',cleanup_confirmed:true})
    const elapsed=Date.now()-began
    if (expired) assert.ok(elapsed<5000)
    else assert.ok(elapsed>=19900)
    release({state:'processing',window:8,lease_expires:leaseExpires(),retry_after_seconds:1})
    await new Promise(r=>setImmediate(r))
    assert.deepEqual([calls,reads,writes],[1,expired?1:2,0])
  })
}
