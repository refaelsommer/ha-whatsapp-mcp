// Synthetic MCP envelopes only. No live catalog, connector or recording.
import assert from 'node:assert/strict'
import {test} from 'node:test'
import {createHash} from 'node:crypto'
import {bindInvocationAudio} from '../../clients/dot_voice_binding.mjs'
import {voiceStartLease} from '../../clients/dot_voice_start.mjs'
import {voiceAuthority} from '../../clients/dot_voice_authority.mjs'

const start=1800000000, expiry=start+300
const token='synthetic-executor-'.repeat(3)
const generation_stamp='a'.repeat(64),event_ref='b'.repeat(32)
const chat_jid='10000000000@s.whatsapp.net',message_id='SOURCE_1'
const prefixes=['person_a__','person_b__','paired_phone__']
const bytes=Buffer.from('synthetic only')
const digest=createHash('sha256').update(bytes).digest('hex')
const identity={part:0,part_sha256:digest}
const pre={state:'preflight',notice_confirmed:true}
const page={...identity,parts:1,window:8,lease_expires:expiry,mime_type:'audio/ogg',
  part_start_ms:0,part_end_ms:11000,part_complete:true,byte_offset:0,part_bytes:bytes.length,
  byte_count:bytes.length,chunk_sha256:digest,audio_base64:bytes.toString('base64')}
const read={progress_action:'read',part:0,byte_offset:0,byte_limit:196608,window:8}
const check={...identity,progress_action:'verify'}
const authorized={...identity,state:'authorized'}
const receipt={...identity,state:'reported',stage:'recognition',completed:1,gaps:0,
  progress_percent:100,lease_expires:expiry}
const gap={...receipt,completed:0,gaps:1,progress_percent:0,failure_stage:'decode'}
const text=value=>({content:[{type:'text',text:JSON.stringify(value)}]})
// The real media response omits the base64 body from the text sibling.
function envelope(value) {
  const {audio_base64,...metadata}=value
  return {structuredContent:value,...text(metadata)}
}

function trial(prefix=prefixes[0],{reaction=false,seconds=300}={}) {
  const paired=prefix===prefixes[2]
  const account_ref=['person-a','person-b','person-c'][prefixes.indexOf(prefix)]
  const key=paired?'owner-phone-'+account_ref:'fixture-native'
  const route={prefix,account_ref,generation_stamp,revision:7,executor_token:token}
  const audio_id=reaction?message_id:'QUOTE_2'
  const scope={intent:true,account_ref,generation_stamp,chat_jid,message_id,event_ref,audio_id}
  const accepted={state:'preparing',epoch:3,lease_expires:start+seconds,caller_kind:'owner',
    account_ref,chat_id:chat_jid,chat_jid,message_id,event_ref,executor_token:token,
    ...(reaction?{trigger_kind:'reaction',target_message:{id:audio_id,media_type:'audio'}}:
      {trigger_kind:'new',reply_to:{status:'available',media_type:'audio',message_id:audio_id}}),
    ...(paired?{generation_stamp,owner_reply_scope:'approved_chat'}:{})}
  const account={account_ref,generation_stamp,scope:paired?'self_only':'approved_routes',
    invocation_configured:true,responder_keys:[key],
    ...(paired?{stable_tool_prefix:prefix,tool_prefix:'fixture__'}:{tool_prefix:prefix})}
  const snapshot={revision:7,direct_responder:'dot',accounts:[account]}
  const fence={chat_jid,message_id,event_ref,epoch:3,executor_token:token,
    ...(paired?{account_ref,generation_stamp}:{})}
  const calls=[],renewals=[],responses=[envelope(pre)]
  let snapshots=0,time=start*1000,valid=true
  const now=()=>time
  const tools={
    snapshot:async()=>{snapshots++;return snapshot},
    renew:async args=>{renewals.push(args);return text({epoch:3,expires:expiry})}}
  for(const name of prefixes) tools[name+'get_invocation_audio']=async args=>{
    calls.push([name,{...args}])
    const reply=responses.shift()
    if(!reply)throw Error('unexpected operation')
    return typeof reply==='function'?reply():reply
  }
  const config={accepted,route,scope,tools,current:()=>valid,now}
  return {config,calls,renewals,responses,fence,snapshot,key,now,
    snapshots:()=>snapshots,revoke:()=>{valid=false},advance:ms=>{time+=ms},
    bind:()=>bindInvocationAudio(config)}
}
async function refused(fn){
  await assert.rejects(async()=>fn(),error=>{
    assert.ok(!String(error).includes(token))
    assert.ok(!String(error).includes('private details'))
    return true
  })
}

for(const prefix of prefixes) {
  for(const missed of [false,true]) {
    test(prefix+' exact '+(missed?'reaction gap':'quote receipt')+' under the original source',async()=>{
      const f=trial(prefix,{reaction:missed})
      f.responses.push(...[page,authorized,authorized,missed?gap:receipt].map(envelope))
      const b=f.bind()
      assert.deepEqual(await b.preflight(),pre)
      const a=voiceAuthority({width:8,leaseExpires:expiry,current:()=>true,now:f.now,call:b.call})
      assert.deepEqual(await a.request(1,['next',0,0]),page)
      for(const id of [2,3])assert.deepEqual(await a.request(id,['check',0,digest]),authorized)
      const report=missed?['gap',0,digest,'decode']:['result',0,digest]
      assert.deepEqual(await a.request(4,report),missed?gap:receipt)
      const end=missed?{progress_action:'gap',...identity,failure_stage:'decode'}:
        {progress_action:'recognized',...identity}
      assert.deepEqual(f.calls,[{progress_action:'preflight'},read,check,check,end]
        .map(args=>[prefix,{...f.fence,...args}]))
      assert.equal(f.snapshots(),0)
      assert.equal(f.renewals.length,0)
    })
  }
  test(prefix+' one conditional renewal on the original key, epoch and token',async()=>{
    const f=trial(prefix,{seconds:65})
    const b=f.bind()
    await b.preflight()
    assert.equal(await voiceStartLease(f.config.accepted,b.renew,f.now),expiry)
    assert.equal(f.snapshots(),1)
    assert.deepEqual(f.renewals,[{operation:'renew',key:f.key,epoch:3,executor_token:token}])
    await refused(b.renew)
    assert.equal(f.renewals.length,1)
    const stale=trial(prefix,{seconds:65})
    stale.snapshot.accounts[0].generation_stamp='f'.repeat(64)
    const invalid=stale.bind()
    await invalid.preflight()
    await refused(invalid.renew)
    assert.equal(stale.renewals.length,0)
  })
}

test('preflight is required, once only, and an unconfirmed notice is never retried',async()=>{
  const early=trial()
  await refused(()=>early.bind().call(read))
  assert.equal(early.calls.length,0)
  const f=trial()
  const notice={state:'preflight',notice_confirmed:false}
  f.responses[0]=envelope(notice)
  const b=f.bind()
  assert.deepEqual(await b.preflight(),notice)
  await refused(b.preflight)
  assert.equal(f.calls.length,1)
})

test('scope, caller, account, chat, trigger, generation and attachment are independently bound',async()=>{
  for(const [section,patch] of [
    ['scope',{intent:false}],['scope',{audio_id:'OTHER'}],['scope',{message_id:'OTHER'}],
    ['scope',{event_ref:'d'.repeat(32)}],['scope',{chat_jid:'10000000001@s.whatsapp.net'}],
    ['accepted',{chat_id:'10000000001@s.whatsapp.net'}],['accepted',{caller_kind:'member'}],
    ['accepted',{executor_token:'other'.repeat(9)}],['accepted',{state:'confirmed'}],['accepted',{account_ref:'other'}],
    ['accepted',{reply_to:{status:'unavailable',media_type:'audio',message_id:'QUOTE_2'}}],
    ['accepted',{reply_to:{status:'available',media_type:'image',message_id:'QUOTE_2'}}],
    ['accepted',{owner_reply_scope:'other'}],['accepted',{generation_stamp:'e'.repeat(64)}],
    ['route',{generation_stamp:'e'.repeat(64)}],['route',{prefix:'unknown__'}]
  ]){
    const f=trial(prefixes[2])
    Object.assign(f.config[section],patch)
    await refused(()=>f.bind().preflight())
    assert.equal(f.calls.length,0)
  }
})

test('child-controlled identity, option and operation overrides never reach the connector',async()=>{
  for(const args of [
    ...Object.keys(trial(prefixes[2]).fence).map(k=>({...read,[k]:'other'})),
    {...read,tool:'other'}, {...read,window:9}, {...read,byte_limit:65536},
    {...read,part:20}, {...read,byte_offset:1}, {...check,window:8},
    {...check,part_sha256:'bad'}, {...check,progress_action:'gap',failure_stage:'transfer'},
    {...check,progress_action:'renew'}, {progress_action:'preflight'}
  ]){
    const f=trial(prefixes[2])
    const b=f.bind()
    await b.preflight()
    await refused(()=>b.call(args))
    assert.equal(f.calls.length,1)
  }
})

test('authorization must survive the entire request and reserve',async()=>{
  for(const fault of ['before','during','expiry']){
    const f=trial()
    const b=f.bind()
    await b.preflight()
    f.responses.push(()=>{
      if(fault==='during')f.revoke()
      if(fault==='expiry')f.advance(285000)
      return envelope(page)
    })
    if(fault==='before')f.revoke()
    await refused(()=>b.call(read))
    assert.equal(f.calls.length,fault==='before'?1:2)
  }
})

test('denied grant is terminal, preserving only approved failure information',async()=>{
  const f=trial()
  const b=f.bind()
  await b.preflight()
  const denied={state:'failed',error_code:'READ_NOT_GRANTED',failed_stage:'authorization'}
  f.responses.push({...envelope({...denied,detail:'private details',secret:token}),isError:true})
  assert.deepEqual(await b.call(read),denied)
  await refused(()=>b.call(read))
  assert.equal(f.calls.length,2)
})

test('conflicting envelopes, untrusted text and uncertain transport stop without replay',async()=>{
  for(const response of [
    {...envelope(page),...text({...page,part:1})},text(page),{...envelope(page),isError:true},
    {content:[{type:'text',text:'private details'}]},()=>{throw Error('private details '+token)}
  ]){
    const f=trial()
    const b=f.bind()
    await b.preflight()
    f.responses.push(response)
    await refused(()=>b.call(read))
    await refused(()=>b.call(read))
    assert.equal(f.calls.length,2)
  }
})

test('native start with a compact quote and no trigger remains usable, direct target needs a trusted reaction',async()=>{
  for(const trigger of ['quote','direct','reaction']){
    const f=trial(prefixes[1],{reaction:trigger!=='quote'})
    delete f.config.accepted.trigger_kind
    if(trigger==='reaction')f.config.scope.trigger_kind='reaction'
    if(trigger==='direct'){
      await refused(()=>f.bind().preflight())
      assert.equal(f.calls.length,0)
    }else assert.deepEqual(await f.bind().preflight(),pre)
  }
})

test('native prefix cannot be borrowed even when both tools are available',async()=>{
  const f=trial(prefixes[0])
  f.config.route.prefix=prefixes[1]
  await refused(()=>f.bind().preflight())
  assert.equal(f.calls.length,0)
})

test('missing original credentials or current scope denies preflight before any provider action',async()=>{
  for(const fault of ['credentials','missing','revoked','expired']){
    const f=trial()
    if(fault==='credentials')delete f.config.route.executor_token
    if(fault==='missing')delete f.config.tools.person_a__get_invocation_audio
    if(fault==='revoked')f.revoke()
    if(fault==='expired')f.advance(305000)
    await refused(()=>f.bind().preflight())
    assert.equal(f.calls.length,0)
  }
})

test('a conflicting provider receipt never counts as ordered completion',async()=>{
  for(const change of [{part:1},{part_sha256:'0'.repeat(64)},{progress_percent:50},{completed:0}]){
    const f=trial()
    f.responses.push(...[page,authorized,authorized,{...receipt,...change}].map(envelope))
    const b=f.bind()
    await b.preflight()
    const a=voiceAuthority({width:8,leaseExpires:expiry,current:()=>true,now:f.now,call:b.call})
    await a.request(1,['next',0,0])
    await a.request(2,['check',0,digest])
    await a.request(3,['check',0,digest])
    await refused(()=>a.request(4,['result',0,digest]))
    assert.equal(a.live(),false)
    assert.equal(f.calls.length,5)
  }
})

test('no lookup or renewal while original lease has room for startup',async()=>{
  const f=trial(prefixes[2])
  const b=f.bind()
  await b.preflight()
  assert.equal(await voiceStartLease(f.config.accepted,b.renew,f.now),expiry)
  assert.equal(f.snapshots(),0)
  assert.equal(f.renewals.length,0)
})

test('a changed quote, credential or generation after dispatch cannot release returned audio',async()=>{
  for(const edit of [
    f=>{f.config.accepted.reply_to.message_id='OTHER'},
    f=>{f.config.route.executor_token='changed'.repeat(8)},
    f=>{f.config.route.generation_stamp='f'.repeat(64)},
    f=>{f.config.accepted.epoch++},
    f=>{f.config.scope.intent=false},
  ]){
    const f=trial(prefixes[2])
    const b=f.bind()
    await b.preflight()
    f.responses.push(()=>{edit(f);return envelope(page)})
    await refused(()=>b.call(read))
    assert.equal(f.calls.length,2)
  }
})

test('malformed preflight or an extra audio payload cannot start an audio read',async()=>{
  for(const response of [envelope({...pre,lease_expires:expiry}),envelope({...pre,notice_confirmed:1}),
      envelope({...pre,audio_base64:page.audio_base64}),{...envelope(pre),isError:true},
      {...envelope(pre),...text({...pre,notice_confirmed:false})}]){
    const f=trial()
    f.responses[0]=response
    const b=f.bind()
    await refused(b.preflight)
    await refused(()=>b.call(read))
    assert.equal(f.calls.length,1)
  }
})

test('nested connector response stays scoped through the last recognition and translation acknowledgment',async()=>{
  const f=trial(prefixes[2])
  const translate={...receipt,stage:'translate',progress_percent:null}
  f.responses.splice(0,1,...[pre,page,authorized,authorized,receipt,translate].map(value=>({
    structuredContent:{structuredContent:value},content:envelope(value).content})))
  const b=f.bind()
  assert.deepEqual(await b.preflight(),pre)
  const a=voiceAuthority({width:8,leaseExpires:expiry,current:()=>true,now:f.now,call:b.call})
  await a.request(1,['next',0,0])
  for(const i of [2,3])await a.request(i,['check',0,digest])
  await a.request(4,['result',0,digest])
  const request={...identity,progress_action:'translating'}
  assert.deepEqual(await b.call(request),translate)
  assert.deepEqual(f.calls.at(-1),[prefixes[2],{...f.fence,...request}])
  await refused(()=>b.call(request))
  assert.equal(f.calls.length,6)
})

test('a stopped transfer reports the exact accepted digest once',async()=>{
  const f=trial()
  const stopped={...receipt,stage:'stop_transfer',progress_percent:null,completed:0}
  f.responses.push(envelope(page),envelope(stopped))
  const b=f.bind()
  await b.preflight()
  await b.call(read)
  const stop={...identity,progress_action:'stopped',failure_stage:'transfer'}
  assert.deepEqual(await b.call(stop),stopped)
  await refused(()=>b.call(stop))
  assert.equal(f.calls.length,3)
})
