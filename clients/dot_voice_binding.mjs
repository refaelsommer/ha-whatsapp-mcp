// Trusted hosted side only. Supply the authenticated, unwrapped owner start,
// independent scope and current directory route. Never serialize this closure.
// runInstalledVoice owns public proof, page hashes and the voiceAuthority ledger.
import {bindVoiceRenewal} from './dot_voice_renew.mjs'
import {voiceStartLease} from './dot_voice_start.mjs'
import {voiceFailureDetail} from './dot_voice_host.mjs'

const RESERVE=15000, MAX_LEASE=301000, PAGE=196608
const fields='state error_code retry_after_seconds window lease_expires part parts byte_offset byte_count part_bytes part_start_ms part_end_ms part_sha256 part_complete chunk_sha256 mime_type next_part next_byte_offset audio_base64 stage completed gaps progress_percent failure_stage'.split(' ')
const record=x=>x!==null && typeof x==='object' && !Array.isArray(x)
const matches=(x,re)=>typeof x==='string' && re.test(x)
const id=x=>matches(x,/^[a-zA-Z0-9_-]{1,128}$/)
const digest=x=>matches(x,/^[a-f0-9]{64}$/)
const contains=(x,y)=>Object.keys(y).every(k=>Object.hasOwn(x,k) && x[k]===y[k])
const exact=(x,y)=>Object.keys(x).length===Object.keys(y).length && contains(x,y)
function check(ok) {
  if(!ok) throw Error('voice_binding')
}

function selectSource(accepted,route,scope) {
  const {prefix,account_ref,generation_stamp,executor_token}=route
  const paired=prefix==='paired_phone__'
  const {epoch,event_ref,message_id,chat_jid,reply_to,target_message}=accepted
  check(accepted.state==='preparing' && accepted.caller_kind==='owner' &&
    matches(account_ref,/^person-[a-j]$/) && digest(generation_stamp) &&
    accepted.account_ref===account_ref && accepted.chat_id===chat_jid &&
    matches(chat_jid,/^(?:[0-9]+(?:-[0-9]+)?@g\.us|[0-9]+@(?:lid|s\.whatsapp\.net))$/) &&
    chat_jid.length<=128 &&
    id(message_id) && matches(event_ref,/^[0-9a-f]{32}$/) &&
    (!('executor_token' in accepted)||accepted.executor_token===executor_token) &&
    (!('generation_stamp' in accepted)||accepted.generation_stamp===generation_stamp) &&
    (!('owner_reply_scope' in scope)||scope.owner_reply_scope===accepted.owner_reply_scope) &&
    scope.intent===true && contains(scope,{account_ref,generation_stamp,chat_jid,message_id,event_ref}) &&
    id(scope.audio_id))
  if(paired) check(accepted.generation_stamp===generation_stamp &&
    ['self','approved_chat'].includes(accepted.owner_reply_scope))
  else check(prefix===account_ref.replace('-','_')+'__' && !('owner_reply_scope' in accepted))

  // Match paired_audio.audio_source priority. Some native responses omit
  // trigger_kind. Do not infer a direct reaction from a target alone.
  if('trigger_kind' in accepted) check(['new','edit','reaction'].includes(accepted.trigger_kind))
  if('trigger_kind' in scope) check(['new','edit','reaction'].includes(scope.trigger_kind) &&
    (!accepted.trigger_kind||scope.trigger_kind===accepted.trigger_kind))
  const kind=accepted.trigger_kind??scope.trigger_kind
  check(!paired || accepted.trigger_kind)
  if(target_message?.media_type==='audio') {
    check(kind==='reaction' && target_message.id===message_id && scope.audio_id===message_id &&
      (!('chat_jid' in target_message)||target_message.chat_jid===chat_jid))
  } else {
    check(reply_to?.status==='available' && reply_to.media_type==='audio' &&
      reply_to.message_id===scope.audio_id && scope.audio_id!==message_id &&
      (!('chat_jid' in reply_to)||reply_to.chat_jid===chat_jid))
  }
  return Object.freeze({chat_jid,message_id,event_ref,epoch,executor_token,
    ...(paired?{account_ref,generation_stamp}:{})})
}

// The audio endpoint projects metadata only into the text sibling. A failed
// application result can additionally carry a human-readable hint. Never
// interpret hints, accept audio in text, or merge contradictory envelopes.
function unpack(raw) {
  const layers=[raw]
  for(const layer of layers) {
    check(record(layer) && !layer.error && !layer.truncated &&
      (!('isError' in layer)||typeof layer.isError==='boolean') &&
      !('state' in layer) && !('error_code' in layer))
    if(record(layer.structuredContent) && 'structuredContent' in layer.structuredContent) {
      check(layers.length===1)
      layers.push(layer.structuredContent)
    }
  }
  const failed=layers.some(x=>x.isError)
  let data=layers.at(-1).structuredContent
  for(const raw of layers) if('content' in raw) {
    const blocks=raw.content
    check(Array.isArray(blocks) && blocks.length>=1 && blocks.length<=2 &&
      blocks[0].type==='text' && typeof blocks[0].text==='string' && blocks[0].text.length<=8192)
    const metadata=JSON.parse(blocks[0].text)
    check(record(metadata) && !('audio_base64' in metadata))
    if(data===undefined) data=metadata
    else {
      check(record(data))
      const {audio_base64,...rest}=data
      check(exact(rest,metadata))
    }
    check(blocks.length===1 || (data.state==='failed' && blocks[1]?.type==='text'))
  }
  check(record(data) && !data.error && !data.isError)
  if(data.state==='failed'||(data.error_code && data.state!=='processing')){
    const detail=voiceFailureDetail(data)
    check(detail.error_code && !('audio_base64' in data))
    return {state:'failed',...detail}
  }
  check(!failed && (!('error_code' in data) ||
    (data.error_code==='TRANSCRIPTION_PREPARING' && data.state==='processing')))
  return data
}

function operation(args) {
  check(record(args))
  const {progress_action,part,byte_offset,byte_limit,window,part_sha256,failure_stage}=args
  check(Number.isInteger(part) && part>=0 && part<20)
  let op={progress_action,part}
  if(progress_action==='read') {
    check(Number.isInteger(window) && window>=2 && window<=8 &&
      byte_limit===PAGE && [0,PAGE,2*PAGE].includes(byte_offset))
    op={...op,window,byte_limit,byte_offset}
  } else {
    check(['verify','recognized','gap','translating','stopped'].includes(progress_action) &&
      digest(part_sha256))
    op.part_sha256=part_sha256
    if(progress_action==='gap' || (progress_action==='stopped' && 'failure_stage' in args)) {
      check(['decode','recognition'].includes(failure_stage) ||
        (progress_action==='stopped' && failure_stage==='transfer'))
      op.failure_stage=failure_stage
    }
  }
  check(exact(args,op))
  return op
}

export function bindInvocationAudio({accepted,route,scope,tools,current,now=Date.now}) {
  const fence=selectSource(accepted,route,scope)
  const start={epoch:accepted.epoch,lease_expires:accepted.lease_expires,state:accepted.state}
  const pinned={...route}, chosen={...scope}
  const original={owner_reply_scope:accepted.owner_reply_scope,trigger_kind:accepted.trigger_kind,
    generation_stamp:accepted.generation_stamp,executor_token:accepted.executor_token}
  const tool=tools[pinned.prefix+'get_invocation_audio']
  check(typeof tool==='function')
  let phase='new', expiry=start.lease_expires, width, total, lastReport
  const live=()=>phase!=='closed' && current()===true && exact(route,pinned) &&
    exact(scope,chosen) && contains(accepted,start) &&
    Object.keys(original).every(k=>accepted[k]===original[k]) &&
    exact(fence,selectSource(accepted,route,scope)) &&
    expiry*1000>now()+RESERVE && expiry*1000<=now()+MAX_LEASE
  const renewal=bindVoiceRenewal(start,pinned,tools.snapshot,live,tools.renew,now)
  async function guarded(run) {
    try {
      check(live())
      return await run()
    } catch {
      phase='closed'
      throw Error('voice_binding')
    }
  }
  async function invoke(op) {
    const raw=await tool({...fence,...op})
    check(live())
    const result=unpack(raw)
    if(result.state==='failed') phase='closed'
    return result
  }
  const preflight=(...args)=>guarded(async()=>{
    check(!args.length && phase==='new')
    phase='preflight'
    const result=await invoke({progress_action:'preflight'})
    if(result.state==='failed')return result
    check(result.state==='preflight' && typeof result.notice_confirmed==='boolean' &&
      exact(result,{state:'preflight',notice_confirmed:result.notice_confirmed}))
    phase='ready'
    return {...result}
  })
  const renew=(...args)=>guarded(async()=>{
    check(!args.length && phase==='ready' && expiry*1000<=now()+75000)
    phase='renewing'
    let raw
    const extended=await voiceStartLease(start,async()=>{raw=await renewal();return raw},now)
    check(live() && extended>expiry)
    expiry=extended
    phase='ready'
    return raw
  })
  Object.defineProperty(renew,'attempted',{get:()=>renewal.attempted})
  const call=args=>guarded(async()=>{
    check(phase==='ready'||phase==='reading')
    const op=operation(args), action=op.progress_action
    if(phase==='ready')check(action==='read' && op.part===0 && op.byte_offset===0)
    if(action==='read') {
      width??=op.window
      check(width===op.window)
    }
    if(action==='translating') check(lastReport?.completed>0 && lastReport.part===total-1 &&
      op.part===lastReport.part && op.part_sha256===lastReport.part_sha256)
    phase='reading'
    const result=await invoke(op)
    if(result.state==='failed')return result
    if(action==='verify') {
      check(result.state==='authorized' && !('lease_expires' in result))
    } else {
      check(Number.isSafeInteger(result.lease_expires) && result.lease_expires*1000>now()+RESERVE &&
        result.lease_expires*1000<=now()+MAX_LEASE)
      expiry=Math.max(expiry,result.lease_expires)
    }
    if(action==='read') {
      check(result.window===width)
      if('state' in result)check(result.state==='processing' &&
        result.error_code==='TRANSCRIPTION_PREPARING' && !('audio_base64' in result))
      else {
        total??=result.parts
        check(total===result.parts && op.part===result.part && op.byte_offset===result.byte_offset &&
          typeof result.audio_base64==='string')
      }
    } else {
      check(!('audio_base64' in result) && result.part===op.part && result.part_sha256===op.part_sha256)
      if(action!=='verify') {
        const stage=action==='translating'?'translate':action==='stopped'?
          (op.failure_stage?'stop_'+op.failure_stage:'stop'):'recognition'
        check(result.state==='reported' && result.stage===stage)
        if(stage==='recognition') lastReport=result
        else phase='closed'
      }
    }
    return Object.fromEntries(fields.filter(k=>Object.hasOwn(result,k)).map(k=>[k,result[k]]))
  })
  return Object.freeze({preflight,call,renew})
}

// Public fixture carries binary only in structuredContent. Do not extract it
// from an alternative text block or trust a conflicting metadata sibling.
export async function readVoiceFixture(checkAudioPlayback,args) {
  try {
    check(keysForFixture(args))
    return unpack(await checkAudioPlayback({byte_offset:args.byte_offset,byte_limit:PAGE}))
  } catch { throw Error('public_fetch') }
}
function keysForFixture(args) {
  return record(args) && [0,PAGE].includes(args.byte_offset) &&
    exact(args,{byte_offset:args.byte_offset,byte_limit:PAGE})
}
