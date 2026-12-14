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
