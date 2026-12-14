// Offline provider simulation. Only the public two-page speech fixture is read.
// Exercise the installed caller's checks independently of either terminal peer.
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {createHash} from 'node:crypto'
import {runInstalledVoice} from '../../clients/dot_voice_installed.mjs'

const wide=readFileSync(new URL('../../whatsapp_mcp/audio_check_wide.ogg',import.meta.url))
const bytes=196608, block=32000
const hash=data=>createHash('sha256').update(data).digest('hex')
const line=o=>JSON.stringify(o)+'\n'
const proof=hash('the green bus arrived at seven oclock')
const bad='f'.repeat(64), manifest='b'.repeat(64)
const short=wide.subarray(0,13978) // Framing only. No decoder or private input.
const identity={part:0,part_sha256:hash(short)}
const calls=[
  {progress_action:'read',part:0,byte_offset:0,byte_limit:bytes,window:8},
  ...['verify','verify','recognized'].map(progress_action=>({...identity,progress_action}))
]
const commands=[['next',0,0],...['check','check','result'].map(op=>[op,0,identity.part_sha256])]

function page(audio,offset,end) {
  const chunk=audio.subarray(offset,offset+bytes)
  const complete=offset+chunk.length===audio.length
  return {part:0,parts:1,mime_type:'audio/ogg',byte_offset:offset,byte_count:chunk.length,
    part_start_ms:0,part_end_ms:end,part_bytes:audio.length,part_complete:complete,
    part_sha256:hash(audio),chunk_sha256:hash(chunk),audio_base64:chunk.toString('base64'),
    ...(!complete?{next_byte_offset:offset+chunk.length}:{})}
}

function trial(fault='') {
  const now=Math.floor(Date.now()/1000), lease_expires=now+240, deadline=now+600
  const controller=new AbortController()
  let current=true, nonceCount=0, seq=0, active, sent=0
  const result={parts:1,completed:1,gaps:0,last_part:0,last_part_sha256:identity.part_sha256,
    lease_expires,results:[{part:0,start_ms:0,end_ms:11000,text:'synthetic result'}]}
  const replies=[
    {...page(short,0,11000),window:8,lease_expires},
    {...identity,state:'authorized'},{...identity,state:'authorized'},
    {...identity,state:'reported',stage:'recognition',completed:1,gaps:0,progress_percent:100,lease_expires}
  ]
  const expectedFrames=[]
  for(const [index,offset] of [0,bytes].entries()){
    const data=page(wide,offset,35048).audio_base64
    for(let i=0;i<data.length;i+=block){
      const body=data.slice(i,i+block)
      expectedFrames.push({line:index+':'+i+':'+body+'\n',page:index,received:i+body.length})
    }
  }
  const stats={fetches:[],launches:[],stops:[],frames:0,polls:0,calls:[],renewals:0,events:[]}
  const options={
    manifest,accepted:{epoch:1,lease_expires},deadline,width:8,language:'he',
    now:()=>Date.now(),current:()=>current,signal:controller.signal,
    nonce:()=>String(++nonceCount).padStart(32,'0'),
    renew(){stats.renewals++;throw Error('unnecessary renewal')},
    async fixture({byte_offset,byte_limit}) {
      stats.fetches.push(byte_offset)
      assert.equal(byte_limit,bytes)
      const data=page(wide,byte_offset,35048)
      if(fault==='page' && byte_offset===0)data.chunk_sha256=bad
      return data
    },
    async launch({op,mode,nonce,language,width,lease_expires:expiry,deadline:limit}){
      assert.equal(op,'launch')
      assert.equal(active,undefined)
      const first=stats.launches.length===0
      assert.equal(mode,first?'public-v1':'relay-v1')
      assert.equal(language,first?'en':'he')
      assert.equal(width,8)
      assert.equal(limit,deadline)
      assert.equal(expiry,lease_expires)
      assert.equal(nonce,String(stats.launches.length+1).padStart(32,'0'))
      if(!first) assert.deepEqual(stats.stops,['public-v1'])
      stats.launches.push(mode)
      active={mode,nonce,session_id:first?51:52}
      return {session_id:active.session_id,output:line({state:'ready',mode,nonce,manifest,
        language,width,lease_expires,deadline})}
    },
    async call(args){
      stats.calls.push(args)
      assert.equal(active.mode,'relay-v1')
      assert.deepEqual(stats.stops,['public-v1'])
      const index=stats.calls.length-1
      assert.deepEqual(args,calls[index])
      if(fault==='bad-content' && index===0)return {...replies[0],chunk_sha256:bad}
      if(fault==='receipt' && index===3)return {...replies[index],part_sha256:bad}
      return replies[index]
    },
    async exchange({op,session_id,chars}){
      assert.equal(op,'exchange')
      assert.equal(session_id,active.session_id)
      const {mode,nonce}=active, first=mode==='public-v1'
      if(chars==='!\n'){
        stats.stops.push(mode)
        stats.events.push('stop')
        active=undefined
        if(!first && fault==='revoke')current=false
        if(!first && fault==='abort-exit')controller.abort()
        const stopped=first?['public-exit','ack'].includes(fault):['frame','sequence','abort-read'].includes(fault)
        return {exit_code:0,output:line({state:'closed',nonce,node:0,worker:stopped?2:0,
          ...(!first?{peer:fault==='peer-exit'?1:0}:{})})}
      }
      if(first){
        if(chars==='P\n'){
          stats.polls++
          assert.equal(stats.frames,10)
          return {session_id,output:line({state:'public_result',reads:2,checks:2,reports:1,
            phrase_sha256:fault==='proof'?bad:proof})}
        }
        const expected=expectedFrames[stats.frames++]
        assert.equal(hash(chars),hash(expected.line))
        return {session_id,output:line({page:expected.page,received:expected.received+(fault==='ack'?1:0),
          complete:stats.frames===10})}
      }
      assert.ok(chars.length<=32768 && chars.endsWith('\n'))
      const frame=JSON.parse(chars)
      assert.equal(frame.seq,++seq)
      assert.equal(frame.sha256,hash(frame.data))
      if(fault==='abort-read'){
        controller.abort()
        await new Promise(resolve=>setTimeout(resolve,5))
        stats.events.push('settled')
      }
      let data=''
      if(seq===1) {
        assert.equal(frame.data,'')
        data=line({id:1,command:commands[0]})
      } else if(frame.data){
        const reply=JSON.parse(frame.data)
        assert.equal(reply.id,++sent)
        assert.deepEqual(reply.reply,replies[sent-1])
        data=sent===4?line({op:'done',outcome:result}):line({id:sent+1,command:commands[sent]})
      }
      return {session_id,output:line({seq:seq+(fault==='sequence'?1:0),data,
        sha256:fault==='frame'?bad:hash(data)})}
    }
  }
  return {run:()=>runInstalledVoice(options),options,stats,result}
}

test('fresh wide control exits before the one-page relay and one ordered recognition receipt',async()=>{
  const t=trial()
  assert.deepEqual(await t.run(),t.result)
  assert.deepEqual(t.stats.fetches,[0,bytes])
  assert.deepEqual(t.stats.launches,['public-v1','relay-v1'])
  assert.deepEqual(t.stats.stops,t.stats.launches)
  assert.deepEqual([t.stats.frames,t.stats.polls,t.stats.renewals],[10,1,0])
  assert.deepEqual(t.stats.calls,calls)
})

for(const fault of ['page','ack','proof','public-exit']){
  test(fault+' prevents private launch and scoped calls',async()=>{
    const t=trial(fault)
    await assert.rejects(t.run())
    assert.equal(t.stats.launches.includes('relay-v1'),false)
    assert.deepEqual(t.stats.calls,[])
    assert.deepEqual(t.stats.stops,t.stats.launches)
    if(fault==='proof'||fault==='public-exit')assert.equal(t.stats.polls,1)
  })
}

test('bad private page digest stops before verify or report',async()=>{
  const t=trial('bad-content')
  await assert.rejects(t.run())
  assert.deepEqual(t.stats.calls,calls.slice(0,1))
  assert.deepEqual(t.stats.stops,['public-v1','relay-v1'])
})

for(const fault of ['sequence','frame','abort-read','receipt','revoke','abort-exit','peer-exit']){
  test(fault+' stops without exposing the outcome or replaying a report',async()=>{
    const t=trial(fault)
    await assert.rejects(t.run())
    assert.deepEqual(t.stats.stops,['public-v1','relay-v1'])
    assert.deepEqual(t.stats.calls,['sequence','frame','abort-read'].includes(fault)?[]:calls)
    if(fault==='abort-read')assert.deepEqual(t.stats.events,['stop','settled','stop'])
  })
}

import {bindVoiceDelivery} from '../../clients/dot_voice_installed.mjs'
test('delivery is one shot even after loss of scope, expiry or an uncertain finish',()=>{
  for(const mode of ['expire','revoke','uncertain','success']){
    let valid=true,now=1000,calls=0
    const finish=bindVoiceDelivery({lease_expires:300},()=>valid,200,()=>now)
    const consume=()=>{calls++; if(mode==='uncertain') throw Error('uncertain')}
    if(mode==='revoke')valid=false
    if(mode==='expire')now=185000
    if(mode==='success')finish(consume)
    else assert.throws(()=>finish(consume),mode==='uncertain'?/uncertain/:/authorization/)
    assert.throws(()=>finish(consume),/already_consumed/)
    assert.equal(calls,['success','uncertain'].includes(mode)?1:0)
  }
})

import {bindVoiceWake} from '../../clients/dot_voice_wake.mjs'

function hosted(prefix,fault='') {
  const {options:o,stats}=trial(fault)
  const paired=prefix==='paired_phone__'
  const account_ref=paired?'person-c':prefix==='person_a__'?'person-a':'person-b'
  const generation_stamp='a'.repeat(64),executor_token='z'.repeat(40)
  const chat_jid='10000000000@s.whatsapp.net',event_ref='a'.repeat(32),message_id='SOURCE_1'
  const route={prefix,account_ref,generation_stamp,revision:1,executor_token}
  const scope={intent:true,account_ref,generation_stamp,chat_jid,message_id,event_ref,audio_id:'QUOTE_2'}
  const accepted={...o.accepted,action:'synthetic-action',account_ref,chat_jid,chat_id:chat_jid,caller_kind:'owner',
    state:'preparing',message_id,event_ref,trigger_kind:'new',
    reply_to:{status:'available',media_type:'audio',message_id:'QUOTE_2'},
    ...(paired?{generation_stamp,owner_reply_scope:'approved_chat'}:{})}
  let wake,active=true,submitted=0
  const order=[]
  const fetched=new Promise(r=>{wake=r})
  const tools={snapshot:async()=>assert.fail(),renew:o.renew,
    [prefix+'get_invocation_audio']:async request=>{
      const {progress_action:action,...rest}=request
      order.push(action)
      const original={message_id,chat_jid,event_ref,executor_token,epoch:1,
        ...(paired?{account_ref,generation_stamp}:{})}
      for(const [k,v] of Object.entries(original)){
        assert.equal(rest[k]===v,true)
        delete rest[k]
      }
      if(action==='preflight') {
        if(fault==='denied')return {isError:true,structuredContent:{state:'failed',
          error_code:'READ_NOT_GRANTED',failed_stage:'authorization',info:'discard'}}
        assert.deepEqual(rest,{})
        return {structuredContent:{state:'preflight',notice_confirmed:fault!=='no-notice'}}
      }
      if(action==='translating') {
        assert.deepEqual(rest,identity)
        assert.equal(stats.stops.length,2)
        return {structuredContent:{state:'reported',...identity,stage:'translate',
          completed:1,gaps:0,progress_percent:null,lease_expires:o.accepted.lease_expires,
          ...(fault==='translation'?{part_sha256:bad}:{})}}
      }
      return {structuredContent:await o.call({progress_action:action,...rest})}
    }}
  const input={accepted,scope,route,tools,manifest,deadline:o.deadline,language:'he',
    current:()=>active&&o.current(),signal:o.signal,translate:true,
    async attest(){
      order.push('attest')
      await fetched
      order.push('attested')
      return {...o,verified:fault!=='host',unbase64:s=>Buffer.from(s,'base64')}
    },
    async fixture(args){
      order.push('public')
      wake()
      return o.fixture(args)
    },
    async render(result,{translate}){
      assert.ok(translate)
      assert.equal(result.completed,1)
      order.push('render')
      if(fault==='render')active=false
      if(fault==='quote-change')accepted.reply_to.message_id='CHANGED'
      if(fault==='action-change')accepted.action='OTHER'
      return fault==='prefix'?'invalid':'🤖 synthetic'
    },
    async finish(text) {
      order.push('finish')
      submitted++
      assert.equal(text,'🤖 synthetic')
      active=false
      return {receipt:'synthetic',reactions:{'✅':'accepted'},action_state:'complete',
        lease_released:fault!=='uncertain'}
    }}
  return {run:bindVoiceWake(input),input,stats,order,submitted:()=>submitted}
}
for(const prefix of ['person_a__','person_b__','paired_phone__']){
  test(prefix+'overlaps public acquisition with attestation and binds one exact finish',{timeout:2000},async()=>{
    const h=hosted(prefix)
    const ok=await h.run()
    assert.equal(ok.delivered,true)
    assert.equal(ok.notice_confirmed,true)
    assert.equal(ok.completed,1)
    assert.deepEqual(h.order,['preflight','attest','public','attested','public','read','verify',
      'verify','recognized','translating','render','finish'])
    await assert.rejects(h.run(),/already_consumed/)
    assert.equal(h.submitted(),1)
    assert.ok(!JSON.stringify(ok).includes('synthetic'))
  })
}
for(const f of ['host','translation','revoke','render','prefix','uncertain']){
  test('combined wake fails closed on '+f,{timeout:2000},async()=>{
    const h=hosted('person_a__',f)
    await assert.rejects(h.run())
    await assert.rejects(h.run(),/already_consumed/)
    if(f==='host')assert.deepEqual(h.stats.launches,[])
    assert.equal(h.submitted(),f==='uncertain'?1:0)
  })
}

test('preflight refusal returns only safe details before starting either prerequisite',async()=>{
  const h=hosted('paired_phone__','denied')
  await assert.rejects(h.run(),e=>e.error_code==='READ_NOT_GRANTED' &&
    e.failed_stage==='authorization' && !('info' in e))
  assert.deepEqual(h.order,['preflight'])
  assert.equal(h.submitted(),0)
})

import {bindConnectedVoice} from '../../clients/dot_voice_connected.mjs'
function connected(prefix,fault=''){
  const h=hosted(prefix,fault)
  const {input,stats,order}=h
  const {accepted,route,tools}=input
  accepted.checkpoint_revision=17
  const host='private-fixture',installation={host,manifest,supervisorSha:bad,pythonSha:bad,
    python:'/bin/fixture-python',bundle:'/private/fixture'}
  let activeHost='desktop',proved,submitted=0
  const connector={
    ...tools,automation_assignments:tools.snapshot,automation_lease:tools.renew,
    check_audio_playback:async args=>({structuredContent:await input.fixture(args)}),
    [prefix+'invocation_finish']:async args=>{
      submitted++
      assert.deepEqual(args,{chat_jid:accepted.chat_jid,message_id:accepted.message_id,
        executor_token:route.executor_token,epoch:1,text:'🤖 synthetic',release_lease:true,
        checkpoint_revision:17,checkpoint:{synthetic:true},...(prefix==='paired_phone__'?
          {account_ref:route.account_ref,generation_stamp:route.generation_stamp}:{})})
      return {structuredContent:await input.finish(args.text)}
    }}
  const terminal={
    currentHost:()=>activeHost,
    attach:async id=>{
      assert.equal(id,host)
      assert.equal(order[0],'preflight')
      activeHost=fault==='wrong-host'?'desktop':host
    },
    async exec_command({cmd,tty}){
      assert.equal(activeHost,host)
      for(const secret of [route.executor_token,accepted.chat_jid,accepted.event_ref,accepted.message_id])
        assert.equal(cmd.includes(secret),false)
      if(!tty) {
        proved=await input.attest()
        return {exit_code:0,output:proved.nonce()+'\n'+proved.nonce()+'\n'}
      }
      const [pin,language,width,expiry,limit,nonce,mode]=cmd.split(' ').slice(-7)
      assert.equal(pin,manifest)
      return proved.launch({op:'launch',mode,language,nonce,width:+width,
        lease_expires:+expiry,deadline:+limit})
    },
    write_stdin:async({session_id,chars})=>{
      assert.ok(!chars.includes(route.executor_token))
      const r=await proved.exchange({op:'exchange',session_id,chars})
      if(fault==='drift'&&stats.stops.length===2)activeHost='desktop'
      return r
    }}
  return {run:bindConnectedVoice({...input,connector,installation,terminal,
    checkpoint:()=>({checkpoint:{synthetic:true},checkpoint_revision:fault==='lane'?16:17})}),
    submitted:()=>submitted,stats}
}
for(const prefix of ['person_a__','person_b__','paired_phone__']){
  test('connected '+prefix+' binds provider, proof, original MCP source, translation and finish',{timeout:2500},async()=>{
    const t=connected(prefix)
    assert.equal((await t.run()).delivered,true)
    assert.equal(t.submitted(),1)
    assert.equal(t.stats.stops.length,2)
    await assert.rejects(t.run(),/host_binding/)
  })
}
for(const fault of ['wrong-host','drift','lane','uncertain','quote-change','action-change','denied']){
  test('connected caller prevents fallback or resend on '+fault,{timeout:2500},async()=>{
    const t=connected('paired_phone__',fault)
    await assert.rejects(t.run(),e=>{
      if(fault==='uncertain')return e.disposition==='reconcile_finish'
      if(fault==='denied')return e.disposition==='check_original_before_failure_reply' &&
        e.error_code==='READ_NOT_GRANTED'
      if(['quote-change','action-change','drift'].includes(fault))return e.disposition==='stop'
      return e.disposition!=='reconcile_finish'
    })
    await assert.rejects(t.run(),/host_binding/)
    assert.equal(t.submitted(),fault==='uncertain'?1:0)
    if(fault==='wrong-host')assert.deepEqual(t.stats.launches,[])
  })
}

test('unconfirmed notice is never counted or resent under the .249 contract',async()=>{
  const t=hosted('person_a__','no-notice')
  assert.equal((await t.run()).notice_confirmed,false)
  assert.equal(t.order.filter(s=>s==='preflight').length,1)
})
