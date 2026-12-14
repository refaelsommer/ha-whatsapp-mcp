// Trusted hosted entry point, created once for one genuine accepted start.
// Only the host can supply attest(), the original MCP tools and same-lane
// renderer/finish. This module must never run inside the sealed worker.
import {bindInvocationAudio} from './dot_voice_binding.mjs'
import {runInstalledVoice,bindVoiceDelivery} from './dot_voice_installed.mjs'

const RESERVE=15000
function requireWake(ok,code) { if(!ok) throw Error(code) }

export function bindVoiceWake({accepted,route,scope,tools,current,attest,fixture,
  manifest,deadline,width=8,language,signal,now=Date.now,translate=false,render,finish}) {
  const started=now()
  const live=()=>!signal?.aborted && current()===true && now()>=started && now()+RESERVE<deadline*1000
  const original=Object.freeze({epoch:accepted.epoch,lease_expires:accepted.lease_expires})
  const guard=expiry=>requireWake(live() && now()+RESERVE<expiry*1000,'authorization')
  requireWake([current,attest,fixture,render,finish].every(f=>typeof f==='function') &&
    typeof manifest==='string' && /^[a-f0-9]{64}$/.test(manifest) &&
    Number.isSafeInteger(deadline) && deadline*1000<=started+3600000 &&
    original.lease_expires<=deadline && Number.isInteger(width) && width>=2 && width<=8 &&
    ['en','he','auto'].includes(language) && typeof translate==='boolean','voice_binding')
  const binding=bindInvocationAudio({accepted,route,scope,tools,current:live,now})
  let used=false
  return async function run() {
    requireWake(!used,'already_consumed')
    used=true
    guard(original.lease_expires)
    const preflight=await binding.preflight()
    guard(original.lease_expires)
    if(preflight?.state==='failed')
      throw Object.assign(Error('preflight_denied'),preflight)
    requireWake(preflight?.state==='preflight' && typeof preflight.notice_confirmed==='boolean','preflight')
    const preflightEnd=now()
    // Only the independent public operation and host attestation overlap.
    // Start both in the same turn. Neither branch can launch a child.
    let host
    const ready=Promise.resolve().then(async()=>{
      guard(original.lease_expires)
      const value=await attest()
      requireWake(value && value.manifest===manifest && value.verified===true &&
        ['nonce','launch','exchange','unbase64'].every(k=>typeof value[k]==='function'),'host_attestation')
      guard(original.lease_expires)
      host=value
      return now()
    })
    // Always join the public fetch on failure, including a late attestation.
    const first=Promise.resolve().then(()=>{
      guard(original.lease_expires)
      return fixture({byte_offset:0,byte_limit:196608})
    })
    const [verified,initial]=await Promise.allSettled([ready,first])
    guard(original.lease_expires)
    requireWake(verified.status==='fulfilled','host_attestation')
    requireWake(initial.status==='fulfilled','public_fetch')
    let firstPage=true
    const joined=now()
    let firstRead, firstReport
    const outcome=await runInstalledVoice({accepted:original,deadline,width,manifest,language,
      signal,now,current:live,renew:binding.renew,nonce:host.nonce,launch:host.launch,
      exchange:host.exchange,unbase64:host.unbase64,
      fixture:args=>{
        if (!firstPage) return fixture(args)
        firstPage=false
        requireWake(args.byte_offset===0 && args.byte_limit===196608,'public_fetch')
        return initial.value
      },
      call:async args=>{
        if(args.progress_action==='read') firstRead??=now()
        const r=await binding.call(args)
        if(r?.state==='reported') firstReport??=now()
        return r
      }})
    const closed=now()
    guard(outcome.lease_expires)
    let expiry=outcome.lease_expires
    if(translate && outcome.completed) {
      const part=outcome.last_part,part_sha256=outcome.last_part_sha256
      const ack=await binding.call({progress_action:'translating',part,part_sha256})
      guard(expiry)
      if(ack?.state==='failed')throw Object.assign(Error('translation_denied'),ack)
      requireWake(ack?.state==='reported' && ack.stage==='translate' && ack.part===part &&
        ack.part_sha256===part_sha256 && ack.completed===outcome.completed && ack.gaps===outcome.gaps &&
        ack.progress_percent===null && Number.isSafeInteger(ack.lease_expires) &&
        ack.lease_expires>=expiry && ack.lease_expires*1000<=now()+301000 &&
        ack.lease_expires<=deadline,'translation_receipt')
      expiry=ack.lease_expires
    }
    guard(expiry)
    const deliver=bindVoiceDelivery({lease_expires:expiry},live,deadline,now)
    const text=await render(outcome,{translate:translate && outcome.completed>0})
    requireWake(typeof text==='string' && /^🤖 (?!🤖)\S/u.test(text),'reply_prefix')
    // No retry of an uncertain finish. On successful release current() can
    // already be false, so check the actual returned receipt at this point.
    const reply=await deliver(()=>finish(text))
    requireWake(typeof reply?.receipt==='string' && reply.receipt.trim() &&
      reply.action_state==='complete' && reply.reactions?.['✅']==='accepted' &&
      reply.lease_released===true,'finish_unconfirmed')
    return {notice_confirmed:preflight.notice_confirmed,completed:outcome.completed,gaps:outcome.gaps,
      delivered:true,timing:{preflight_ms:preflightEnd-started,attestation_ms:verified.value-preflightEnd,
        joined_ms:joined-preflightEnd,first_read_ms:firstRead-started,first_report_ms:firstReport-started,
        closed_ms:closed-started,total_ms:now()-started}}
  }
}
