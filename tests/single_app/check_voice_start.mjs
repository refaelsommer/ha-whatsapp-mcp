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

import {bindVoiceRenewal} from '../../clients/dot_voice_renew.mjs'
for(const prefix of ['person_a__','person_b__','paired_phone__']){
  const paired=prefix==='paired_phone__', key=paired?'fixture-paired':'fixture-native'
  const route={account_ref:'fixture',generation_stamp:'a'.repeat(64),prefix,revision:5,executor_token:'x'.repeat(32)}
  const entry={account_ref:route.account_ref,generation_stamp:route.generation_stamp,tool_prefix:paired?'other__':prefix,stable_tool_prefix:paired?prefix:undefined,
    invocation_configured:true,scope:paired?'self_only':'approved_routes',responder_keys:[key]}
  const a={accounts:[entry],revision:5,direct_responder:'dot'}
  const original={...accepted,state:'preparing'}
  let reads=0,writes=0
  const make=(data=a,live=()=>true)=>bindVoiceRenewal(original,route,async()=>{reads++;return data},live,args=>{
    writes++
    assert.deepEqual(args,{operation:'renew',key,executor_token:route.executor_token,epoch:3})
    return text(ok)
  },clock)
  const callback=make()
  assert.equal(await voiceStartLease({...original,lease_expires:start+222},callback,clock),start+222)
  assert.equal(reads,0)
  assert.equal(callback.attempted,false)
  assert.equal(await voiceStartLease(original,callback,clock),ok.expires)
  assert.equal(callback.attempted,true)
  await assert.rejects(callback(),/renew_binding/)
  for(const bad of [{revision:6},{direct_responder:'other'},{pending_context_activation:{}},
      {accounts:[entry,entry]},{accounts:[]}, ...[{generation_stamp:'b'.repeat(64)},
      {account_ref:'different'},{responder_keys:[]},{responder_keys:[key,key]},
      {invocation_configured:false},{scope:'other'},paired?{stable_tool_prefix:null}:{tool_prefix:'other__'}]
      .map(change=>({accounts:[{...entry,...change}]}))]){
    const refused=make({...a,...bad})
    await assert.rejects(voiceStartLease(original,refused,clock),/renew_transport/)
    assert.equal(refused.attempted,false)
  }
  let checked=0
  await assert.rejects(make(a,()=>++checked===1)(),/renew_binding/)
  assert.equal(writes,1)
}
