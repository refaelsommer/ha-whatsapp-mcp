// Synthetic Slack and MCP envelopes. No transport or private host is invoked.
import assert from 'node:assert/strict'
import {test} from 'node:test'
import {createHash} from 'node:crypto'
import {createVoiceDispatch,createStockNoteDispatch,stockClockBounds} from '../../clients/dot_voice_dispatch.mjs'

const epoch=1800000000, event_ref='1'.repeat(32), marker='DOT-WA-INVOKE PERSONAL_A SELF'
const self='10000000000@s.whatsapp.net', source='SOURCE_1', token='synthetic_'.repeat(4)
const phrase='transcribe this voice note'
const fence={chat_jid:self,message_id:source,event_ref,epoch:21,executor_token:token}
const hash=b=>createHash('sha256').update(b).digest('hex')
const PAGE=196608
function envelope(data){
  const {audio_base64,...publicFields}=data
  return {structuredContent:data,content:[{type:'text',text:JSON.stringify(publicFields)}]}
}
function fixture(fault='',stock=false,journal=[]){
  let time=epoch*1000, valid=true, trusted=true, calls=[], reconciled=[], ordinary=0
  const signal={aborted:false}
  const stamp='d'.repeat(64), account_ref='person-a'
  const route={prefix:'person_a__',account_ref,generation_stamp:stamp,revision:32,updated_at:new Date(epoch*1000-3600000).toISOString(),
    self_jid:self,account_label:'PERSONAL_A',language:'he'}
  const wake={...(stock?{received_at_utc:new Date(time-14).toISOString()}:{received_ms:time-14}),text:marker+'\nevent_ref='+event_ref,blocks:[
    {type:'section',text:{type:'plain_text',text:marker}},
    {type:'context',elements:[{type:'plain_text',text:'event_ref='+event_ref}]}]}
  const accepted={...fence,account_ref,chat_id:self,requester_id:'c'.repeat(64),
    state:'preparing',caller_kind:'owner',action:'invoke.'+'a'.repeat(64),trigger_kind:'new',
    checkpoint:{},checkpoint_revision:4,source_text:phrase,lease_expires:epoch+300,
    ack:null,reactions:{'🤔':'accepted'},reply_to:{media_type:'audio',status:'available',message_id:'QUOTE_1'}}
  let release
  const gate=new Promise(resolve=>{release=resolve})
  const proof={verified:true,public_closed:true,close:async()=>{calls.push('close')},
    public_sha256:'2d6c573f05c293861d0af18856308c7fea3b775bcc79193fb2387128230bd2e5',
    phrase_sha256:'fe5e6363a56ebef074bdf3c2250f94e3add4c296320b210ea4985c4854461c4f'}
  const bytes=Buffer.alloc(fault==='wide'?PAGE+14:13978,36)
  const identity={part:0,part_sha256:hash(bytes)}
  let pending=fault==='pending'||fault==='early'
  let retained
  const command=phrase+(stock?' NOTE2':'')
  accepted.source_text=command
  const input={route,now:()=>time,trust:x=>trusted&&x===wake,current:()=>valid,
    listen:text=>text===command,
    ordinary:async a=>{ordinary++;assert.equal(a.action,accepted.action)},
    reconcile:async x=>{reconciled.push(x)},
    tools:{
      person_a__message_context:async args=>{
        calls.push(['quote',args])
        assert.deepEqual(args,{chat_jid:self,message_id:'QUOTE_1',before:0,after:0})
        const row={chat_jid:self,id:'QUOTE_1',from_me:true,media_type:'audio',
          timestamp:new Date(epoch*1000-5000).toISOString()}
        if(fault==='revoked_quote')valid=false
        if(fault==='age_limit'||fault==='just_inside'){
          const receipt=Date.parse(wake.received_at_utc)
          row.timestamp=new Date(receipt-1800000+(fault==='just_inside'?1:0)).toISOString()
        }
        if(fault==='old_quote')row.timestamp=route.updated_at
        if(fault==='future_quote')row.timestamp=new Date(time+10000).toISOString()
        if(fault==='whole_seconds')row.timestamp=row.timestamp.replace('.000Z','Z')
        if(fault==='bad_date')row.timestamp='not-a-date'
        if(fault==='offset')row.timestamp=new Date(epoch*1000-5000+7200000).toISOString().replace('Z','+02:00')
        if(fault==='missing_date')delete row.timestamp
        if(fault==='wrong_quote')row.id='OTHER'
        if(fault==='forwarded')row.forwarded=true
        if(fault==='other_author')row.from_me=false
        if(fault==='denied_quote')return {isError:true}
        return envelope({chat_jid:self,target_index:0,messages:fault==='neighbours'?[row,row]:[row]})
      },
      checkpoint_get:async({key})=>{
        assert.equal(key,'personal-whatsapp-assistant')
        calls.push(['snapshot'])
        const name=':'+('b'.repeat(64))
        const parent={action_key:accepted.action,state:'reserved',evidence:{}}
        const lane={actions:[parent,...journal],checkpoint_revision:fault==='stale'?3:4,checkpoint:{}}
        const lanes={[name]:lane}
        if(fault==='ambiguous_lane')lanes[':'+'c'.repeat(64)]=lane
        return {...envelope({invocation_lanes:lanes}),truncated:fault==='cut'}
      },
      automation_action:async args=>{
        const {operation:op,evidence,action_key}=args
        assert.deepEqual(args,{key:'personal-whatsapp-assistant',operation:op,evidence:{note2_release:'r82-7d513a4c'},
          action_key:'note2-r82',epoch:21,executor_token:token})
        calls.push([op])
        if(op==='reserve'){
          journal.push({action_key:'sub.'+hash(accepted.action+'|'+action_key),state:'reserved',evidence})
          if(fault==='revoked_reserve')valid=false
          return envelope({state:'reserved',may_execute:fault!=='refused'})
        }
        if(fault==='uncertain')throw Error('lost')
        journal[0].state='complete'
        if(fault==='bad_child')journal[0].action_key='sub.'+'e'.repeat(64)
        return envelope({state:'complete',may_execute:false})
      },
      person_a__invocation_finish:async args=>{
        calls.push(['finish',args])
        if(fault==='finish')throw Error(token)
        return envelope({action_state:'complete',lease_released:fault!=='held',
          receipt:'synthetic-receipt',reactions:{'✅':'accepted'}})
      },
      person_a__invocation_start:async args=>{
        calls.push(['start',args])
        time+=12
        if(fault==='ambiguous') throw Error(token)
        if(fault==='pending_start') await gate
        if(fault==='bad_envelope')return {...envelope(accepted),content:envelope({...accepted,action:'other'}).content}
        return envelope(accepted)
      },
      person_a__get_invocation_audio:async args=>{
        const op=args.progress_action
        calls.push([op,args])
        if(op==='preflight'){
          time+=17
          return envelope({state:'preflight',notice_confirmed:fault!=='notice'})
        }
        if(op==='prepare_note'){
          if(fault==='unknown_prepare') throw Error(token)
          await gate // host must be underway for this to complete
          if(fault==='cancel')signal.aborted=true
          if(fault==='revoked')valid=false
          if(fault==='reassigned')route.revision++
          return envelope({state:'note_accepted'})
        }
        if(op==='cancel_note')return envelope({state:'note_cancelled'})
        if(op==='read'){
          if(fault==='read_ambiguous') throw Error(token)
          const lease_expires=epoch+301
          if(pending){
            pending=false
            return envelope({state:'processing',error_code:'TRANSCRIPTION_PREPARING',retry_after_seconds:1,lease_expires})
          }
          const offset=args.byte_offset, data=bytes.subarray(offset,offset+PAGE)
          const next=offset+data.length
          const r=envelope({...identity,parts:1,gaps:0,lease_expires,part_start_ms:0,
            part_end_ms:fault==='long'?15001:11000,mime_type:'audio/ogg',byte_offset:offset,byte_count:data.length,
            ...(fault==='extra'?{duration:11}:{}),
            part_bytes:bytes.length,part_complete:next===bytes.length,
            ...(next<bytes.length?{next_byte_offset:next}:{}),
            chunk_sha256:fault==='chunk'?'0'.repeat(64):hash(data),audio_base64:data.toString('base64')})
          if(fault==='contradict') r.structuredContent.gaps=1
          if(fault==='padding') r.structuredContent.audio_base64=data.toString('base64').slice(0,-3)+'B=='
          return r
        }
        if(op==='verify')return envelope({...identity,state:'authorized'})
        if(op==='recognized')return envelope({...identity,state:'reported',stage:'recognition',
          completed:1,gaps:0,progress_percent:fault==='receipt'?95:100,lease_expires:epoch+301})
        throw Error('unexpected')
      }
    },
    host:async options=>{
      calls.push(['host',options])
      time+=55
      release()
      if(fault==='late_proof')time=(epoch+225)*1000
      if(fault==='setup') throw Error('public_proof')
      if(fault==='host')proof.public_closed=false
      if(fault==='anchor')proof.phrase_sha256='0'.repeat(64)
      return proof
    },
    run:async({call,host,current})=>{
      calls.push(['run'])
      retained=call
      assert.ok(current())
      const read={progress_action:'read',part:0,byte_offset:0,byte_limit:PAGE}
      if(fault==='inject')read.chat_jid='10000000001@s.whatsapp.net'
      if(fault==='order')await call({progress_action:'verify',...identity})
      let page=await call(read)
      if(fault==='abort_read'){
        signal.aborted=true
        await host.close()
        throw Error('cancelled')
      }
      if(page.state==='processing'){
        if(fault!=='early')time+=1000
        page=await call(read)
      }
      if(!page.part_complete)page=await call({...read,byte_offset:page.next_byte_offset})
      assert.equal(page.part_sha256,identity.part_sha256)
      if(fault==='deadline')time=(epoch+285)*1000
      if(fault==='rollback')time-=100
      await call({progress_action:'verify',...identity})
      if(fault==='during')valid=false
      await call({progress_action:'verify',...identity})
      await call({progress_action:'recognized',...identity})
      await host.close()
      if(fault==='revoked_after_close')valid=false
      return {closed:fault!=='open',exit_code:fault==='exit'?1:0,
        part_sha256:fault==='wrong_part'?'0'.repeat(64):identity.part_sha256,text:fault==='empty'?' ':'test'}
    }}
  const dispatch=(stock?createStockNoteDispatch:createVoiceDispatch)(input)
  return {wake,accepted,route,calls,gate,release,signal,reconciled,dispatch,
    actions:()=>calls.map(a=>Array.isArray(a)?a[0]:a), ordinary:()=>ordinary,
    untrust:()=>{trusted=false},advance:ms=>{time+=ms},after:()=>retained({progress_action:'recognized',...identity}),
    go:()=>dispatch(wake,{signal})}
}

test('stock pilot consumes the marker before preflight and never requests early or whole mode',async()=>{
  const entries=[]
  const f=fixture('pending',true,entries)
  assert.equal((await f.go()).state,'delivered')
  assert.deepEqual(f.actions(),['start','snapshot','quote','reserve','complete','snapshot','preflight','host','run',
    'read','read','verify','verify','recognized','close','finish'])
  for(const [,args] of f.calls.filter(c=>c[0]==='read'))
    assert.deepEqual(args,{...fence,progress_action:'read',part:0,byte_offset:0,byte_limit:PAGE})
  for(const [op,args] of f.calls.slice(11,14))
    assert.deepEqual(args,{...fence,progress_action:op,part:0,part_sha256:hash(Buffer.alloc(13978,36))})
  assert.equal((await f.go()).state,'duplicate')
  // A different parent and a new handler must still see the first attempt.
  const other=fixture('',true,entries)
  other.accepted.action='invoke.'+'f'.repeat(64)
  other.accepted.message_id='ANOTHER_REQUEST'
  other.accepted.event_ref='2'.repeat(32)
  other.wake.text=marker+'\nevent_ref='+other.accepted.event_ref
  delete other.wake.blocks
  assert.equal((await other.go()).state,'reconcile')
  assert.deepEqual(other.actions(),['start','snapshot'])
})

test('stock quote failures identify the predicate without retaining date or content',async()=>{
  for(const [fault,stage] of Object.entries({missing_date:'quote_time_missing',bad_date:'quote_time_format',
    old_quote:'quote_before_or_at_release',future_quote:'quote_after_wake',age_limit:'quote_age_limit'})){
    const f=fixture(fault,true)
    const out=await f.go()
    assert.equal(out.stage,stage)
    assert.deepEqual(f.actions(),['start','snapshot','quote'])
    assert.ok(!JSON.stringify(out).includes('QUOTE_1'))
  }
  for(const fault of ['offset','just_inside'])assert.equal((await fixture(fault,true).go()).state,'delivered')
})

test('stock pilot checks just the quoted row before recording admission',async()=>{
  for(const fault of ['revoked_quote','missing_date','old_quote','future_quote','wrong_quote',
    'other_author','forwarded','neighbours','denied_quote']){
    const f=fixture(fault,true)
    assert.equal((await f.go()).state,'reconcile',fault)
    assert.deepEqual(f.actions(),['start','snapshot','quote'])
  }
})

test('stock pilot requires a single new authorized request and verified cross-message journal',async()=>{
  for(const fault of ['cut','ambiguous_lane','stale','refused','revoked_reserve','bad_child','uncertain']){
    const f=fixture(fault,true)
    assert.equal((await f.go()).state,'reconcile',fault)
    assert.ok(!f.actions().includes('preflight'))
    assert.equal(f.ordinary(),0)
  }
  for(const change of [{trigger_kind:'edit'},{reply_to:null},{reply_to:{status:'available',media_type:'audio',
    message_id:'wrong',chat_jid:'123@lid'}},{source_text:'NOTE2'},{source_text:phrase+' NOTE1 NOTE2'}]){
    const f=fixture('',true)
    Object.assign(f.accepted,change)
    assert.equal((await f.go()).state,'reconcile')
    assert.deepEqual(f.actions(),['start'])
    assert.equal(f.ordinary(),0)
  }
  const ordinary=fixture('',true)
  ordinary.accepted.source_text=phrase
  assert.equal((await ordinary.go()).state,'ordinary')
  assert.deepEqual(ordinary.actions(),['start'])
})

test('stock pilot has no continuation, cancellation RPC, alternative mode or second attempt on failure',async()=>{
  for(const fault of ['long','extra','wide','early','receipt','host','late_proof','abort_read','deadline','during','chunk','exit']){
    const entries=[]
    const f=fixture(fault,true,entries)
    assert.equal((await f.go()).state,'reconcile',fault)
    assert.equal(entries[0].state,'complete')
    assert.ok(!f.actions().some(x=>['prepare_note','cancel_note','finish'].includes(x)))
    assert.ok(f.actions().filter(x=>x==='read').length<=1)
    if(['wide','long','extra','chunk'].includes(fault))assert.ok(!f.actions().includes('verify'))
    assert.equal(f.ordinary(),0)
  }
})

test('direct start in the same call stack, no credentials in start, joined prepare and public proof',
     {timeout:2000},async()=>{
  const f=fixture(),result=f.go()
  assert.deepEqual(f.calls,[['start',{event_ref,epoch:0,language:'he'}]])
  const out=await result
  assert.deepEqual(out,{state:'delivered',timing:{wake_to_call_ms:14,start_ms:12,notice_ms:17,
    notice_to_host_ms:0,prepare_ms:55,host_ms:55,read_ms:0,verify_ms:0,recognized_ms:0,
    run_ms:0,finish_ms:0,arrival_to_receipt_ms:98}})
  const {event_ref:ignored,...original}=fence
  assert.deepEqual(f.calls.at(-1),['finish',{...original,checkpoint:{},checkpoint_revision:4,
    release_lease:true,text:'🤖 test'}])
  assert.deepEqual(f.actions(),['start','preflight','prepare_note','host','run','read','verify','verify','recognized','close','finish'])
  for(const [op,args] of f.calls.slice(1,3))assert.deepEqual(args,{...fence,progress_action:op})
  assert.deepEqual(f.calls[3][1],{signal:f.signal,lease_expires:epoch+300})
  assert.deepEqual(f.calls[5][1],{...fence,progress_action:'read',part:0,byte_offset:0,
    byte_limit:PAGE,whole:true,early_note:true})
  for(const [op,args] of f.calls.slice(6,9))
    assert.deepEqual(args,{...fence,progress_action:op,part:0,part_sha256:hash(Buffer.alloc(13978,36)),early_note:true})
  await assert.rejects(f.after())
  assert.equal(f.reconciled.length,0)
})
test('withhold final text on unconfirmed exit, wrong part, revocation or empty text',async()=>{
  for(const fault of ['open','wrong_part','exit','revoked_after_close','empty','held']){
    const f=fixture(fault)
    assert.equal((await f.go()).state,'reconcile',fault)
    assert.equal(f.actions().filter(op=>op==='finish').length,fault==='held'?1:0)
    assert.equal(f.reconciled.length,1)
  }
})
test('45-second repeated notices deduplicate pending, completed and unknown starts',async()=>{
  const f=fixture('pending_start'), first=f.go()
  f.advance(45000)
  assert.deepEqual(await f.go(),{state:'duplicate'})
  f.release()
  assert.equal((await first).state,'delivered')
  assert.equal((await f.go()).state,'duplicate')
  const g=fixture('ambiguous')
  assert.equal((await g.go()).state,'reconcile')
  assert.equal((await g.go()).state,'duplicate')
  assert.deepEqual(g.actions(),['start'])
  assert.equal(g.reconciled.length,1)
  assert.equal(g.reconciled[0].accepted,undefined)
})

test('reject unauthenticated, other signals, conflicting context, extra fields in text, stale/future notices',async()=>{
  for(const change of [f=>f.untrust(),f=>f.signal.aborted=true,f=>f.route.generation_stamp='b'.repeat(64),
    f=>f.wake.text+='\ncredential=bad',f=>f.wake.text=f.wake.text.replace('PERSONAL_A','PERSONAL_B'),
    f=>f.wake.text=f.wake.text.replace('SELF','GROUP'),f=>f.wake.text=f.wake.text.replace('INVOKE','MEMBER'),
    f=>f.wake.blocks[1].elements[0].text='event_ref='+'e'.repeat(32),f=>f.wake.received_ms+=16,
    f=>f.advance(30*60*1000)]){
    const f=fixture();change(f)
    assert.equal((await f.go()).state,'ignored')
    assert.equal(f.calls.length,0)
  }
})

test('only accepted owner, original SELF and fresh start may reach preflight',async()=>{
  for(const change of [{caller_kind:'member'},{account_ref:'person-b'},{generation_stamp:'8'.repeat(64)},
    {event_ref:'e'.repeat(32)},{chat_jid:'2@g.us'},{chat_id:'2@lid'},{epoch:0},{executor_token:undefined},
    {checkpoint_revision:undefined},{state:'complete'},{lease_expires:epoch+10},{reactions:{}}]){
    const f=fixture()
    Object.assign(f.accepted,change)
    assert.equal((await f.go()).state,'reconcile')
    assert.deepEqual(f.actions(),['start'])
  }
})

test('admitted nonmatching requests return to original handler once without audio',async()=>{
  for(const change of [{source_text:''},{source_text:'hello'},{trigger_kind:'reaction'},
    {trigger_kind:'edit'},{reply_to:null},{reply_to:{status:'unavailable'}},
    {reply_to:{status:'available',media_type:'audio',message_id:source}},
    {reply_to:{status:'available',media_type:'audio',message_id:'OTHER',chat_jid:'2@lid'}}]){
    const f=fixture();Object.assign(f.accepted,change)
    assert.equal((await f.go()).state,'ordinary')
    assert.equal(f.ordinary(),1)
    assert.deepEqual(f.actions(),['start'])
    assert.equal((await f.go()).state,'duplicate')
  }
})

test('settle actual preparation before cancel, no media on missing proof or cancelled grant',async()=>{
  for(const fault of ['cancel','setup','host','anchor','late_proof']){
    const f=fixture(fault)
    assert.equal((await f.go()).state,'reconcile',fault)
    assert.deepEqual(f.calls.at(-1),['cancel_note',{...fence,progress_action:'cancel_note'}])
    assert.ok(!f.actions().includes('run'))
    assert.equal(f.actions().filter(s=>s==='cancel_note').length,1)
  }
  for(const fault of ['unknown_prepare','revoked','reassigned','notice']){
    const f=fixture(fault)
    assert.equal((await f.go()).state,'reconcile',fault)
    assert.ok(!f.actions().some(op=>['cancel_note','run','read'].includes(op)))
  }
})

test('the original startup reserve cannot be consumed by a slow notice',async()=>{
  const f=fixture()
  f.accepted.lease_expires=epoch+90
  assert.equal((await f.go()).state,'reconcile')
  assert.deepEqual(f.actions(),['start','preflight'])
})

test('pending read and wide transfer each keep one owner, one part, one report',async()=>{
  for(const fault of ['pending','wide']){
    const f=fixture(fault)
    assert.equal((await f.go()).state,'delivered')
    assert.deepEqual(f.calls.filter(c=>c[0]==='read').map(c=>c[1].byte_offset),[0,fault==='wide'?PAGE:0])
    assert.equal(f.actions().filter(s=>s==='recognized').length,1)
  }
})

test('a withdrawn runner cleans up a settled read once, uncertain reads only reconcile',async()=>{
  for(const fault of ['abort_read','read_ambiguous','finish']){
    const f=fixture(fault)
    const outcome=await f.go()
    assert.equal(outcome.state,'reconcile')
    assert.equal(outcome.cancelled,fault==='abort_read')
    assert.equal(f.actions().filter(s=>s==='cancel_note').length,fault==='abort_read'?1:0)
    assert.equal(f.actions().filter(s=>s==='read').length,1)
    await assert.rejects(f.after())
  }
})

test('fail closed, sanitize results and never resubmit a denied or ambiguous call',async()=>{
  for(const fault of ['bad_envelope','inject','order','deadline','rollback','during','contradict',
    'read_ambiguous','early','chunk','padding','receipt','finish']){
    const f=fixture(fault)
    const result=await f.go()
    assert.equal(result.state,'reconcile',fault)
    assert.equal(f.reconciled.length,1)
    for(const secret of [self,token,source,phrase,event_ref])assert.ok(!JSON.stringify(result).includes(secret))
    assert.equal(f.actions().filter(op=>op==='finish').length,fault==='finish'?1:0)
    assert.ok(f.actions().filter(op=>op==='read').length<=1)
    assert.equal((await f.go()).state,['rollback','during'].includes(fault)?'ignored':'duplicate',fault)
    assert.equal(f.actions().filter(op=>op==='start').length,1)
  }
})

test('bounded duplicate history never evicts a live source and expires with the HA freshness window',async()=>{
  const f=fixture('ambiguous')
  delete f.wake.blocks // a trusted text-only projection of the same publisher
  const notice=(i)=>{
    f.wake.text=marker+'\nevent_ref='+i.toString(16).padStart(32,'0')
    return f.go()
  }
  for(let i=1;i<=256;i++)assert.equal((await notice(i)).state,'reconcile')
  assert.equal((await notice(257)).state,'busy')
  assert.equal((await notice(1)).state,'duplicate')
  assert.equal(f.calls.length,256)
  f.advance(30*60*1000)
  assert.equal((await notice(1)).state,'ignored')
  f.wake.received_ms+=30*60*1000
  assert.equal((await notice(257)).state,'reconcile')
  assert.equal(f.calls.length,257)
})

test('stock clock binding preserves release milliseconds and uses only authenticated receipt time',async()=>{
  const release='2026-01-01T10:00:00.380Z', wake={received_at_utc:'2026-01-01T10:01:03.123999Z',message_ts:'123',event_ts:'456'}
  assert.deepEqual(stockClockBounds(release,wake),{activated_ms:1767261600380,received_ms:1767261663123})
  assert.deepEqual(stockClockBounds('2026-01-01T12:00:00.380+02:00',wake),stockClockBounds(release,wake))
  for(const bad of [{event_ts:'1767261663.123999'},{received_at_utc:release},
    {received_at_utc:'1767261663.123999'},1767261663.123999,'1767261663123','1767261663','1767261600.380000','bad'])
    assert.throws(()=>stockClockBounds(release,bad))
  for(const bad of ['2025-02-29T10:00:00Z','2026-01-01T10:00:00','2026-01-01T24:00:00Z',
    '2026-01-01T10:00:00-00:00','1767261600',null])
    assert.throws(()=>stockClockBounds(bad,wake))
  assert.equal((await fixture('whole_seconds',true).go()).state,'delivered')
})

test('stock dispatch itself binds the authenticated receipt and rejects clock substitutions',async()=>{
  for(const substitute of [undefined,epoch,String(epoch)+'.000000','yesterday']){
    const f=fixture('',true)
    Object.assign(f.wake,{received_at_utc:substitute,received_ms:epoch*1000-14,
      message_ts:String(epoch-1)+'.000000',event_ts:String(epoch-1)+'.000000'})
    assert.equal((await f.go()).state,'ignored')
    assert.deepEqual(f.actions(),[])
  }
  const conflict=fixture('',true)
  conflict.wake.received_ms=epoch*1000
  assert.equal((await conflict.go()).state,'ignored')
  assert.deepEqual(conflict.actions(),[])
  const exact=fixture('whole_seconds',true)
  exact.wake.received_at_utc=new Date(epoch*1000-5000).toISOString()
  assert.equal((await exact.go()).state,'delivered')
})
