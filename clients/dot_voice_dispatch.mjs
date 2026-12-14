// Offline integration boundary. Instantiate once per authenticated native route,
// *before* receiving signals. No Slack credentials, connector creation or polling.
// The host verifies the publisher and route, owns the SELF admission and finish,
// and never passes a tool handle, authority or source text to the recognizer.
import {sha256} from './dot_voice_host.mjs'

const FRESH=30*60*1000, CAPACITY=256, RESERVE=15000, PAGE=196608
const LAUNCH_BUDGET=90000, READ_BUDGET=75000
const PILOT_LIMIT_MS=15000
const PILOT_FIELDS=('part parts part_start_ms part_end_ms mime_type byte_offset byte_count '+
  'part_bytes part_complete part_sha256 chunk_sha256 audio_base64 lease_expires gaps').split(' ')
const PUBLIC='2d6c573f05c293861d0af18856308c7fea3b775bcc79193fb2387128230bd2e5'
const ANCHOR='fe5e6363a56ebef074bdf3c2250f94e3add4c296320b210ea4985c4854461c4f'
const record=x=>x!==null && typeof x==='object' && !Array.isArray(x)
const match=(x,re)=>typeof x==='string' && re.test(x)
const digest=x=>match(x,/^[0-9a-f]{64}$/)
const id=x=>match(x,/^[A-Za-z0-9_-]{1,128}$/)
const exact=(v,expected)=>record(v) && Object.keys(v).length===Object.keys(expected).length &&
  Object.entries(expected).every(([k,x])=>Object.hasOwn(v,k)&&v[k]===x)
function check(ok) { if(!ok) throw Error('dispatch') }

// Hosted isolates need not supply atob, Buffer or a filesystem. The host SHA
// implementation is shared with dot_voice_host. Its Base64 helper is private.
const alphabet='ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/'
function decode64(body) {
  const padding=body.endsWith('==')?2:body.endsWith('=')?1:0
  const output=new Uint8Array(body.length/4*3-padding)
  let n=0
  for(let i=0;i<body.length;i+=4){
    const a=alphabet.indexOf(body[i]),b=alphabet.indexOf(body[i+1])
    const c=body[i+2]==='='?0:alphabet.indexOf(body[i+2])
    const d=body[i+3]==='='?0:alphabet.indexOf(body[i+3])
    output[n++]=(a<<2)|(b>>4)
    if(n<output.length)output[n++]=(b<<4)|(c>>2)
    if(n<output.length)output[n++]=(c<<6)|d
  }
  return output
}

// slack_transport.post_signal emits text and two redundant plain-text blocks.
// A host may project text alone. Never trust an event_ref parsed from a quote.
function reference(wake,label) {
  const marker='DOT-WA-INVOKE '+label+' SELF'
  const line=wake.text?.split('\n')
  check(line?.length===2 && line[0]===marker && /^event_ref=[a-f0-9]{32}$/.test(line[1]))
  if ('blocks' in wake) {
    const [head,context]=wake.blocks
    check(wake.blocks.length===2 && head.type==='section' && head.text.type==='plain_text' &&
      head.text.text===marker && context.type==='context' && context.elements.length===1 &&
      context.elements[0].type==='plain_text' && context.elements[0].text===line[1])
  }
  return line[1].slice(10)
}

function equivalent(a,b) {
  if(a===b)return true
  if(!a||!b||typeof a!=='object'||typeof b!=='object'||Array.isArray(a)!==Array.isArray(b))return false
  return Object.keys(a).length===Object.keys(b).length &&
    Object.keys(a).every(k=>Object.hasOwn(b,k)&&equivalent(a[k],b[k]))
}

// Require authenticated structured content. A text sibling contains metadata only.
function result(raw,page=false) {
  const valid=x=>record(x)&&!x.error&&!x.truncated&&!x.isError
  check(valid(raw)&&!('state' in raw)&&!('error_code' in raw))
  const inner=raw.structuredContent
  check(valid(inner))
  const value='structuredContent' in inner?inner.structuredContent:inner
  if(value!==inner)check(!('state' in inner)&&!('error_code' in inner))
  check(valid(value) && (!value.error_code || (page && value.state==='processing' &&
    value.error_code==='TRANSCRIPTION_PREPARING')) && (page || !('audio_base64' in value)))
  const {audio_base64,...metadata}=value
  for(const envelope of value===inner?[raw]:[raw,inner]){
    if(!('content' in envelope))continue
    const blocks=envelope.content
    check(Array.isArray(blocks)&&blocks.length===1&&blocks[0].type==='text'&&
      typeof blocks[0].text==='string'&&equivalent(metadata,JSON.parse(blocks[0].text)))
  }
  return value
}

// Return only call authority for this original note. The verified host worker
// independently checks byte length, hash, order and receipt before release.
function noteCalls(invoke,guard,clock,decode,stock){
  let offset=0,bytes,digestHex,duration,complete=false,checks=0,reported=false,retryAt=0
  let closed=false,pending=false
  const fresh=x=>Number.isSafeInteger(x)&&x*1000>clock()+RESERVE&&x*1000<=clock()+305000
  const call=async args=>{
    try {
      guard()
      check(!closed&&!pending&&!reported&&clock()>=retryAt)
      pending=true
      const op=args.progress_action, identity={part:0,part_sha256:digestHex}
      const read=op==='read', verify=op==='verify'
      const expected=read?{progress_action:op,part:0,byte_offset:offset,byte_limit:PAGE}:
        {progress_action:op,...identity}
      check(exact(args,expected) && (read?!complete:complete&&(verify?checks<2:op==='recognized'&&checks===2)))
      const value=await invoke(stock?expected:{...expected,early_note:true,...(read?{whole:true}:{})},read)
      guard()
      check(!closed)
      if(read){
        check(fresh(value.lease_expires))
        if(value.state==='processing'){
          check(value.error_code==='TRANSCRIPTION_PREPARING'&&!('audio_base64' in value)&&
            Number.isSafeInteger(value.retry_after_seconds)&&value.retry_after_seconds>0)
          retryAt=clock()+value.retry_after_seconds*1000
        } else {
          const {part_bytes:size,byte_count:count,part_end_ms:end,audio_base64:body}=value
          if(stock)check(offset===0&&end<=PILOT_LIMIT_MS&&size===count&&value.part_complete===true&&
            Object.keys(value).length===PILOT_FIELDS.length&&PILOT_FIELDS.every(k=>Object.hasOwn(value,k)))
          check(!('state' in value)&&!('window' in value)&&!('next_part' in value)&&value.part===0&&value.parts===1&&
            value.part_start_ms===0&&Number.isSafeInteger(end)&&end>0&&end<=120000&&
            value.byte_offset===offset&&value.gaps===0&&value.mime_type==='audio/ogg'&&
            Number.isSafeInteger(size)&&size>offset&&size<=512000&&count===Math.min(PAGE,size-offset)&&
            digest(value.part_sha256)&&typeof body==='string'&&body.length===4*Math.ceil(count/3)&&
            /^[A-Za-z0-9+/]+={0,2}$/.test(body))
          if(!offset){bytes=new Uint8Array(size);digestHex=value.part_sha256;duration=end}
          check(bytes.length===size&&digestHex===value.part_sha256&&duration===end)
          const tail=count%3
          check(tail===0?!body.endsWith('='):tail===1?/[AQgw]==$/.test(body):/[AEIMQUYcgkosw048]=$/.test(body))
          const data=decode(body)
          check(data instanceof Uint8Array&&data.length===count&&sha256(data)===value.chunk_sha256)
          bytes.set(data,offset)
          offset+=count
          complete=offset===size
          check(value.part_complete===complete&&(complete?!('next_byte_offset' in value):value.next_byte_offset===offset))
          if(complete){check(sha256(bytes)===digestHex);bytes.fill(0);bytes=undefined}
        }
      } else if(verify){
        check(exact(value,{state:'authorized',...identity}))
        checks++
      } else {
        check(fresh(value.lease_expires)&&exact(value,{state:'reported',stage:'recognition',...identity,
          progress_percent:100,completed:1,gaps:0,lease_expires:value.lease_expires}))
        reported=true
      }
      guard()
      pending=false
      return value
    } catch { closed=true; throw Error('note_incomplete') }
  }
  return {call,reported:hash=>reported&&!closed&&digestHex===hash,canCancel:()=>!pending&&!reported,
    close:()=>{closed=true;bytes?.fill(0)}}
}

// Parse only the trusted field's documented clock. Never infer a unit by
// magnitude, round a wake into the future or substitute the time of inspection.
function instantMs(value){
  const m=typeof value==='string'&&/^(\d{4}-\d\d-\d\d)T([01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d{1,9})?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)$/.exec(value)
  if(!m||value.endsWith('-00:00'))return NaN
  const day=Date.parse(m[1]+'T00:00:00Z')
  if(!Number.isFinite(day)||new Date(day).toISOString().slice(0,10)!==m[1])return NaN
  return Date.parse(value)
}

// The native envelope's authenticated receipt is distinct from Slack's
// message_ts and event_ts. No event clock or local-time fallback.
export function stockClockBounds(updatedAt,wake){
  const activated_ms=instantMs(updatedAt)
  const received_ms=instantMs(wake?.received_at_utc)
  check(Number.isSafeInteger(activated_ms)&&Number.isSafeInteger(received_ms)&&
    activated_ms>0&&received_ms>activated_ms)
  return {activated_ms,received_ms}
}

// The journal tools on 0.0.249 use a single JSON text block. Media operations
// still require structuredContent. Never parse quoted text as a journal.
function journal(raw){
  if(raw?.structuredContent)return result(raw)
  check(record(raw)&&!raw.error&&!raw.error_code&&!raw.truncated&&!raw.isError&&
    Array.isArray(raw.content)&&raw.content.length===1&&raw.content[0].type==='text')
  const data=JSON.parse(raw.content[0].text)
  check(record(data)&&!data.error&&!data.error_code&&!data.truncated&&!data.isError)
  return data
}

// This is the reviewed compatibility profile only. Bind it at installation,
// never choose modes from user input or fall back after a failed early read.
// An invocation child key alone is parent-specific. Check the release marker
// across parents while the original exclusive SELF executor is held.
export function createStockNoteDispatch(options){
  const {checkpoint_get:snapshot,automation_action:action,person_a__message_context:context}=options.tools
  const activated=instantMs(options.route.updated_at) // trusted release boundary, never supplied by Slack
  check([snapshot,action,context].every(f=>typeof f==='function')&&Number.isSafeInteger(activated)&&activated>=1e12&&activated<1e13)
  const key='personal-whatsapp-assistant', action_key='note2-r82'
  const evidence=Object.freeze({note2_release:'r82-7d513a4c'})
  const admit=async(a,guard,received,stage)=>{
    const child='sub.'+sha256(Uint8Array.from(a.action+'|'+action_key,c=>c.charCodeAt(0)))
    const inspect=async()=>{
      guard()
      const lanes=journal(await snapshot({key})).invocation_lanes
      guard()
      check(record(lanes))
      const hits=Object.entries(lanes).filter(([,lane])=>lane.actions.some(x=>x.action_key===a.action))
      check(hits.length===1)
      const [name,lane]=hits[0]
      check(/^:[a-f0-9]{64}$/.test(name)&&lane.checkpoint_revision===a.checkpoint_revision&&
        equivalent(lane.checkpoint,a.checkpoint)&&!lane.truncated&&
        lane.actions.every(x=>record(x.evidence)&&typeof x.action_key==='string'&&
          x.state===(x.action_key===a.action?'reserved':'complete'))&&
        new Set(lane.actions.map(x=>x.action_key)).size===lane.actions.length)
      return {name,markers:lane.actions.filter(x=>Object.hasOwn(x.evidence,'note2_release')||x.action_key===child)}
    }
    const before=await inspect()
    check(!before.markers.length)
    // The server authenticates the request and quote relationship at start.
    // It strips the timestamp from the quote. Check only that row, under the
    // existing SELF message-context grant, before consuming the release.
    guard()
    const quote=a.reply_to.message_id
    const view=result(await context({chat_jid:a.chat_jid,message_id:quote,before:0,after:0}))
    guard()
    check(view.chat_jid===a.chat_jid&&view.target_index===0&&Array.isArray(view.messages)&&view.messages.length===1)
    const row=view.messages[0]
    check(row.id===quote&&row.chat_jid===a.chat_jid&&row.media_type==='audio'&&row.from_me===true&&
      !row.edited_at&&!row.deleted&&!row.revoked&&!row.forwarded&&!row.forwarded_many_times)
    stage('quote_time_missing')
    check(typeof row.timestamp==='string'&&row.timestamp.length>0)
    stage('quote_time_format')
    const sent=instantMs(row.timestamp)
    check(Number.isFinite(sent))
    stage('quote_before_or_at_release')
    check(sent>activated)
    stage('quote_after_wake')
    check(sent<=received)
    stage('quote_age_limit')
    check(received-sent<FRESH)
    stage('admit')
    for(const operation of ['reserve','complete']){
      guard()
      const ack=journal(await action({key,action_key,operation,evidence,
        executor_token:a.executor_token,epoch:a.epoch}))
      guard()
      check(exact(ack,{state:operation==='reserve'?'reserved':'complete',may_execute:operation==='reserve'}))
    }
    const after=await inspect()
    return after.name===before.name&&after.markers.length===1&&
      after.markers[0].action_key===child&&exact(after.markers[0].evidence,evidence)
  }
  return bindDispatch({...options,admit},true)
}

export function createVoiceDispatch(options){
  return bindDispatch(options,false)
}

// trust(wake) authenticates the original Slack event and arrival time. current()
// checks the live generation, assignment and current owner fence. Both are local,
// synchronous host checks, never catalog reads. HA remains authoritative across
// restarts. A fresh instance cannot recover a lost execution or authorize replay.
function bindDispatch({route,tools,trust,current,listen,ordinary,reconcile,
  host,run,admit,now=Date.now,decode=decode64},stock) {
  const pinned={...route}, {prefix,account_ref,generation_stamp,self_jid,account_label,language,revision}=pinned
  check(prefix==='person_a__'&&account_ref==='person-a'&&digest(generation_stamp)&&
    match(self_jid,/^[0-9]{1,96}@(s\.whatsapp\.net|lid)$/)&&['en','he'].includes(language)&&
    match(account_label,/^[A-Z][A-Z0-9_-]{0,31}$/)&&Number.isSafeInteger(revision)&&revision>0)
  const start=tools[prefix+'invocation_start'],audio=tools[prefix+'get_invocation_audio']
  const finish=tools[prefix+'invocation_finish']
  check([start,audio,finish,trust,current,listen,ordinary,reconcile,host,run,now,decode].every(f=>typeof f==='function'))
  const seen=new Map()
  let last=0
  function clock(){
    const t=now()
    check(Number.isSafeInteger(t)&&t>=last)
    return last=t
  }
  return async function dispatch(wake,{signal}={}){
    const timing={}
    let event_ref,began,received
    try {
      check(trust(wake)===true&&!signal?.aborted&&exact(route,pinned)&&current()===true)
      event_ref=reference(wake,account_label)
      began=clock()
      if(stock){
        received=stockClockBounds(pinned.updated_at,wake).received_ms
        check(!('received_ms' in wake)||wake.received_ms===received)
      }else received=wake.received_ms
      check(Number.isSafeInteger(received)&&received<=began&&began-received<FRESH)
      for(const [key,expiry] of seen)if(expiry<=began)seen.delete(key)
      if(seen.has(event_ref))return {state:'duplicate'}
      if(seen.size>=CAPACITY)return {state:'busy'}
      seen.set(event_ref,Infinity)
    } catch { return {state:'ignored'} }

    let stage='start',accepted,prepared=false,proof,handed=false,notes
    const live=()=>exact(route,pinned)&&current(accepted)===true&&clock()+RESERVE<accepted.lease_expires*1000
    const guard=()=>check(!signal?.aborted&&live())
    const timed=async(key,fn)=>{
      const at=clock()
      try {return await fn()} finally {
        timing[key]=Math.min(FRESH,(timing[key]??0)+clock()-at)
      }
    }
    try {
      // No promise, model call, host selection or catalog read before start.
      timing.wake_to_call_ms=clock()-received
      const a=result(await timed('start_ms',()=>start({event_ref,epoch:0,language})))
      check(a.account_ref===account_ref&&a.caller_kind==='owner'&&a.event_ref===event_ref&&
        a.chat_jid===self_jid&&a.chat_id===self_jid&&id(a.message_id)&&
        (!('generation_stamp' in a)||a.generation_stamp===generation_stamp)&&!('owner_reply_scope' in a)&&
        a.state==='preparing'&&match(a.action,/^invoke\.[0-9a-f]{64}$/)&&a.reactions?.['🤔']==='accepted'&&
        Number.isSafeInteger(a.epoch)&&a.epoch>0&&match(a.executor_token,/^[\w-]{32,128}$/)&&
        Number.isSafeInteger(a.lease_expires)&&a.lease_expires*1000<=clock()+301000&&
        record(a.checkpoint)&&Number.isSafeInteger(a.checkpoint_revision)&&a.checkpoint_revision>=0)
      // Only compare timestamps from the same clock. Off-server time includes
      // both transport directions and any queuing outside the measured span.
      const handler=a.timings?.handler_entered_utc_ms,end=a.timings?.typing_accepted_utc_ms
      if(Number.isSafeInteger(handler)&&Number.isSafeInteger(end)&&end>=handler&&end-handler<=timing.start_ms){
        timing.ha_to_typing_ms=end-handler
        timing.outside_handler_ms=timing.start_ms-(end-handler)
      }
      const quote=a.reply_to
      accepted=Object.freeze({...a,...(quote?{reply_to:Object.freeze({...quote})}:{})})
      guard()
      stage='intent'
      const tags=stock&&typeof a.source_text==='string'?
        a.source_text.split(/\s+/u).filter(s=>/^(?:NOTE|SHORT)[12]$/.test(s)):[]
      const pilot=tags.includes('NOTE2')
      if(pilot)check(tags.length===1)
      if((stock&&!pilot)||a.trigger_kind!=='new'||a.target_message||quote?.status!=='available'||quote.media_type!=='audio'||
          !id(quote.message_id)||quote.message_id===a.message_id||
          ('chat_jid' in quote&&quote.chat_jid!==self_jid)||typeof a.source_text!=='string'||
          !a.source_text.trim()||listen(a.source_text)!==true){
        check(!pilot) // A malformed pilot must not reach ordinary transcription.
        guard()
        stage='ordinary'
        await ordinary(accepted)
        return {state:'ordinary',timing}
      }
      if(admit){stage='admit';check(await timed('admit_ms',()=>stock?admit(accepted,guard,received,label=>{stage=label}):admit(accepted))===true)}
      const fence={chat_jid:self_jid,message_id:a.message_id,event_ref,epoch:a.epoch,executor_token:a.executor_token}
      const invoke=async(args,page=false)=>{
        guard()
        if(stock&&page)check(clock()+READ_BUDGET<a.lease_expires*1000)
        const value=result(await audio({...fence,...args}),page)
        guard()
        return value
      }
      stage='preflight'
      check(exact(await timed('notice_ms',()=>invoke({progress_action:'preflight'})),
        {state:'preflight',notice_confirmed:true}))
      const confirmed=clock()
      stage=stock?'host':'prepare'
      guard()
      check(clock()+LAUNCH_BUDGET<a.lease_expires*1000)
      const [ack,setup]=await Promise.allSettled([
        stock?undefined:timed('prepare_ms',async()=>{
          guard()
          // Preserve a confirmed acceptance even if cancellation arrived
          // during this RPC. It allows one scoped cleanup after settlement.
          return result(await audio({...fence,progress_action:'prepare_note'}))
        }),
        timed('host_ms',()=>{
          guard()
          timing.notice_to_host_ms=clock()-confirmed
          return host({signal,lease_expires:a.lease_expires})
        })
      ])
      proof=setup.value
      if(!stock){
        prepared=ack.status==='fulfilled'&&exact(ack.value,{state:'note_accepted'})
        check(prepared)
      }
      stage='host'
      guard()
      check(proof?.verified===true&&proof.public_closed===true&&proof.public_sha256===PUBLIC&&
        proof.phrase_sha256===ANCHOR&&typeof proof.close==='function')
      check(clock()+READ_BUDGET<a.lease_expires*1000)
      stage='run'
      notes=noteCalls((args,page)=>timed(args.progress_action+'_ms',()=>invoke(args,page)),guard,clock,decode,stock)
      handed=true
      // The trusted adapter validates the original terminal session, the
      // checked close frame and actual child exit. Never give it finish args.
      const done=await timed('run_ms',()=>run({host:proof,call:notes.call,signal,
        current:()=>!signal?.aborted&&live()}))
      guard()
      check(done?.closed===true&&done.exit_code===0&&notes.reported(done.part_sha256)&&
        typeof done.text==='string'&&done.text.trim()&&!/[\x00-\x08\x0b-\x1f\x7f]/.test(done.text))
      const text='🤖 '+done.text.trim()
      check([...text].length<=4096)
      stage='finish'
      guard()
      const reply=result(await timed('finish_ms',()=>finish({chat_jid:self_jid,message_id:a.message_id,
        executor_token:a.executor_token,epoch:a.epoch,checkpoint:a.checkpoint,
        checkpoint_revision:a.checkpoint_revision,text,release_lease:true})))
      check(reply.action_state==='complete'&&reply.lease_released===true&&
        reply.reactions?.['✅']==='accepted'&&id(reply.receipt))
      timing.arrival_to_receipt_ms=Math.min(FRESH,clock()-received)
      return {state:'delivered',timing}
    } catch {
      // Never replay an ambiguous start, media operation or finish. Once handed
      // off, the trusted runner owns host closure, including abort paths.
      notes?.close()
      if(!handed&&proof)try{await proof.close()}catch{}
      let cancelled=false
      if(prepared&&(!handed||notes?.canCancel()))try{
        if(live())cancelled=exact(result(await audio({chat_jid:self_jid,message_id:accepted.message_id,
          epoch:accepted.epoch,executor_token:accepted.executor_token,event_ref,progress_action:'cancel_note'})),
          {state:'note_cancelled'})
      }catch{}
      try{await reconcile({event_ref,stage,accepted,cancelled})}catch{}
      return {state:'reconcile',stage,timing,cancelled}
    } finally {
      notes?.close()
      seen.set(event_ref,began+FRESH)
    }
  }
}
