import {test} from 'node:test'
import assert from 'node:assert/strict'
import {voiceAuthority} from '../../clients/dot_voice_authority.mjs'

const digest='a'.repeat(64), second='b'.repeat(64)
const next=['next',0,0], verify=['check',0,digest], report=['result',0,digest]
const page={part:0,parts:1,byte_offset:0,window:8,part_start_ms:0,part_end_ms:11000,
  part_complete:true,part_sha256:digest,lease_expires:300,secret:'private'}
function fixture(replies) {
  let t=1000,active=true,id=0
  const sent=[]
  const a=voiceAuthority({now:()=>t,current:()=>active,width:8,leaseExpires:300,
    call(args){sent.push(args);return replies.shift()}})
  return {a,sent,at:n=>{t=n},revoke:()=>{active=false},send:c=>a.request(++id,c)}
}
test('fixed vocabulary, exact offset and no routing or credential overrides',async()=>{
  for(const cmd of [[],['renew'],['read',0,0],['next',0,0,{}],['next',1,0],['next',0,196608],
    ['next',0,'0'],verify,report,{key:'other'},['check',-1,digest]]){
    const f=fixture([])
    await assert.rejects(f.send(cmd))
    assert.deepEqual(f.sent,[])
    assert.equal(f.a.live(),false)
  }
})
test('first complete page, two checks, exact gap receipt, no foreign or secret fields',async()=>{
  const part={part:0,part_sha256:digest}
  const ok={...part,state:'authorized',secret:'private'}
  const ack={...part,state:'reported',stage:'recognition',completed:0,gaps:1,
    progress_percent:0,failure_stage:'decode',lease_expires:300,secret:'private'}
  const f=fixture([page,ok,ok,ack])
  for (const cmd of [next,verify,verify,['gap',0,digest,'decode']]) {
    const task=f.send(cmd)
    assert.equal(task.quiet,true)
    assert.ok(!JSON.stringify(await task).includes('private'))
  }
  assert.deepEqual(f.sent[0],{part:0,progress_action:'read',window:8,byte_limit:196608,byte_offset:0})
  assert.deepEqual(f.sent[3],{...part,progress_action:'gap',failure_stage:'decode'})
  const outcome=f.a.finish({op:'done',outcome:{parts:1,completed:0,gaps:1,last_part:0,last_part_sha256:digest,
    results:[{part:0,start_ms:0,end_ms:11000,failure_stage:'decode'}]}})
  assert.equal(outcome.gaps,1)
  assert.equal(f.a.live(),false)
})
test('duplicate release, unverified report, changed digest or injected gap cannot reach MCP',async()=>{
  for (const cmd of [next,report,['check',0,second],['check',0,digest,'extra'],['gap',0,digest,'decode']]){
    const f=fixture([page])
    await f.send(next)
    await assert.rejects(f.send(cmd))
    assert.equal(f.sent.length,1)
  }
})
test('ambiguous or malformed reads cannot become ready pages during projection',async()=>{
  for (const reply of [null,undefined,0,'invalid',Object.assign([],page),
    ...['denied','unexpected','processing','failed',null,undefined].map(state=>({...page,state})),
    {...page,state:'processing',error_code:'TRANSCRIPTION_PREPARING',retry_after_seconds:1,audio_base64:'AA=='},
    {...page,error_code:'TRANSCRIPTION_PREPARING'}, {...page,isError:true}]) {
    const f=fixture([reply])
    await assert.rejects(f.send(next))
    assert.equal(f.a.live(),false)
    await assert.rejects(f.send(next))
    assert.equal(f.sent.length,1)
  }
})
test('non-pending error markers fail closed even on otherwise valid pages, checks and receipts',async()=>{
  const ok={part:0,part_sha256:digest,state:'authorized'}
  const ack={...ok,state:'reported',stage:'recognition',completed:1,gaps:0,
    progress_percent:100,lease_expires:300}
  for (const error_code of [null,'',false,0,undefined,'READ_NOT_GRANTED']) {
    for (const [index,substage] of [[0,'mcp_read'],[1,'mcp_verify'],[3,'mcp_report']]) {
      const replies=[page,ok,ok,ack], commands=[next,verify,verify,report]
      replies[index]={...replies[index],error_code}
      const f=fixture(replies)
      for (const cmd of commands.slice(0,index)) await f.send(cmd)
      await assert.rejects(f.send(commands[index]),{code:error_code?'denied':'transport',substage,accepted_parts:0})
      assert.equal(f.a.live(),false)
      assert.equal(f.sent.length,index+1)
    }
  }
})
test('processing delay, page integrity, revocation and independent slot expiry',async()=>{
  const preparing={state:'processing',error_code:'TRANSCRIPTION_PREPARING',retry_after_seconds:2,window:8,lease_expires:300}
  const f=fixture([preparing])
  await f.send(next)
  await assert.rejects(f.send(next))
  assert.equal(f.sent.length,1)
  const g=fixture([preparing,{...page,part_complete:false,next_byte_offset:196608},
    {...page,byte_offset:196608,part_sha256:second}])
  await g.send(next)
  g.at(3000)
  await g.send(next)
  await assert.rejects(g.send(['next',0,196608]))
  const h=fixture([{...page,parts:2,lease_expires:50},{...page,parts:2,part:1,part_start_ms:11000,
    part_end_ms:23000,part_sha256:second}])
  await h.send(next)
  const later=h.send(['next',1,0])
  assert.equal(later.quiet,false)
  await later
  h.at(35000)
  await assert.rejects(h.send(verify))
  assert.equal(h.sent.length,2)
  const revoked=fixture([page])
  const reply=revoked.send(next)
  revoked.revoke()
  await assert.rejects(reply)
  assert.equal(revoked.sent.length,1)
})
