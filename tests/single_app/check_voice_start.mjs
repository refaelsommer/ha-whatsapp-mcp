import {strict as assert} from 'node:assert'
import {voiceStartLease} from '../../clients/dot_voice_start.mjs'
const start=1800000000, accepted={epoch:3,lease_expires:start+60}
const clock=()=>start*1000, ok={epoch:3,expires:start+300}
const text=data=>({content:[{type:'text',text:JSON.stringify(data)}]})
let calls=0
for (const seconds of [222,300,76]) {
  const lease_expires=start+seconds
  assert.equal(await voiceStartLease({...accepted,lease_expires},()=>calls++,clock),lease_expires)
}
for (const seconds of [0,15,306,start*1000]) {
  await assert.rejects(voiceStartLease({...accepted,lease_expires:start+seconds},()=>calls++,clock),/lease_deadline/)
}
assert.equal(calls,0)
for (const response of [text(ok),{structuredContent:ok},{structuredContent:{structuredContent:ok}},
  {...text(ok),structuredContent:ok}]) {
  assert.equal(await voiceStartLease(accepted,async()=>{calls++;return response},clock),ok.expires)
}
assert.equal(calls,4)
for (const bad of [{}, {...text(ok),isError:true},text({...ok,epoch:4}),text({epoch:3,lease_expires:ok.expires}),
  text({...ok,expires:ok.expires*1000}),text({...ok,expires:start+60}),
  {...text(ok),structuredContent:{...ok,expires:start+295}}, {content:[{type:'text',text:'invalid'}]}]) {
  let count=0
  await assert.rejects(voiceStartLease(accepted,async()=>{count++;return bad},clock),/renew_/)
  assert.equal(count,1)
}
let time=clock()
await assert.rejects(voiceStartLease(accepted,async()=>{time+=46000;return text(ok)},()=>time),/lease_deadline/)
await assert.rejects(voiceStartLease(accepted,async()=>{throw Error('secret')},clock),/^Error: renew_transport$/)

import {readVoiceReady} from '../../clients/dot_voice_ready.mjs'
const ready=output=>({session_id:7,output})
const options={deadlineMs:20000,now:()=>0,live:()=>true,attest:(line,id)=>line==='READY\n'&&id===7}
assert.equal(await readVoiceReady(ready('READY\n'),options),7)
let drains=0
assert.equal(await readVoiceReady(ready(''),{...options,drain:async args=>{
  assert.deepEqual(args,{session_id:7,chars:'',yield_time_ms:1500})
  return ready(++drains===1?'RE':'ADY\n')
}}),7)
assert.equal(drains,2)
for(const invalid of [{...ready('READY\n'),exit_code:0},{...ready('READY\n'),truncated:true},
    ready('READY\nextra'),ready('different\n'),ready('READY\nREADY\n'),ready('x'.repeat(32769))]){
  await assert.rejects(readVoiceReady(invalid,options),/startup_unconfirmed/)
}
for(const changes of [{live:()=>false},{deadlineMs:0},{attest:()=>false},
    {attest:()=>{throw Error('private')}}])
  await assert.rejects(readVoiceReady(ready('READY\n'),{...options,...changes}),/^Error: startup_unconfirmed$/)
drains=0
await assert.rejects(readVoiceReady(ready('R'),{...options,drain:async()=>{
  drains++
  return {session_id:8,output:'EADY\n'}
}}),/startup_unconfirmed/)
assert.equal(drains,1)
drains=0
await assert.rejects(readVoiceReady(ready(''),{...options,drain:async()=>{drains++;return ready('')}}),
  /startup_unconfirmed/)
assert.equal(drains,2)
let stamp=0
await assert.rejects(readVoiceReady(ready('READY\n'),{...options,now:()=>stamp,
  attest:async()=>{stamp=21000;return true}}),/startup_unconfirmed/)
