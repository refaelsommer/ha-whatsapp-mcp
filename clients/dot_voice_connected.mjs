// Trusted host integration. Bind the narrow connector operations once, never
// pass its tool catalog or the original accepted event to the private runtime.
import {bindVoiceTerminal} from './dot_voice_terminal.mjs'
import {bindVoiceWake} from './dot_voice_wake.mjs'
import {voiceFailureDetail} from './dot_voice_host.mjs'
import {readVoiceFixture} from './dot_voice_binding.mjs'

function check(ok) { if(!ok) throw Error('host_binding') }
function result(raw) {
  check(raw && !raw.isError && !raw.error && !raw.truncated)
  const data=raw.structuredContent
  check(data && !data.error && !data.error_code && !data.isError && !data.truncated)
  const value=data.structuredContent??data
  check(value && typeof value==='object' && !Array.isArray(value) &&
    !value.isError && !value.error && !value.error_code)
  return value
}

export function bindConnectedVoice({accepted,route,scope,installation,terminal,connector,
  current,render,checkpoint,deadline,language,width,translate,signal,now}) {
  const prefix=route.prefix
  check(['person_a__','person_b__','paired_phone__'].includes(prefix))
  const audio=prefix+'get_invocation_audio'
  const selected=connector[audio],submit=connector[prefix+'invocation_finish']
  const {check_audio_playback:sample,automation_assignments:assign,automation_lease:renew}=connector
  check([selected,submit,sample,assign,renew,current,checkpoint,render].every(f=>typeof f==='function'))
  const {chat_jid,message_id,event_ref,epoch,action,owner_reply_scope,trigger_kind}=accepted
  const {audio_id}=scope
  check(typeof action==='string' && action.length>0 && typeof audio_id==='string' && audio_id.length>0)
  const direct=accepted.target_message?.media_type==='audio'
  const sourceCurrent=()=>accepted.action===action && accepted.trigger_kind===trigger_kind &&
    accepted.owner_reply_scope===owner_reply_scope && scope.audio_id===audio_id &&
    (accepted.target_message?.media_type==='audio')===direct &&
    (direct ? accepted.target_message.id===audio_id :
      accepted.reply_to?.message_id===audio_id && accepted.reply_to.status==='available' &&
      accepted.reply_to.media_type==='audio')
  const {account_ref,generation_stamp,executor_token,revision}=route
  const {host,manifest,python,bundle,pythonSha,supervisorSha}=installation
  const {currentHost,exec_command,write_stdin}=terminal
  const verifyHost=bindVoiceTerminal({host,manifest,python,bundle,pythonSha,supervisorSha,
    currentHost,exec_command,write_stdin})
  let verified=false,submitted=false
  const valid=()=>current()===true && sourceCurrent() && (!verified || currentHost()===host) && accepted.chat_jid===chat_jid &&
    accepted.chat_id===chat_jid && accepted.event_ref===event_ref &&
    accepted.message_id===message_id && accepted.epoch===epoch &&
    accepted.account_ref===account_ref && accepted.caller_kind==='owner' &&
    accepted.state==='preparing' && route.revision===revision && route.prefix===prefix &&
    route.executor_token===executor_token && route.generation_stamp===generation_stamp &&
    route.account_ref===account_ref && scope.intent===true && scope.account_ref===account_ref &&
    scope.generation_stamp===generation_stamp && scope.chat_jid===chat_jid &&
    scope.message_id===message_id && scope.event_ref===event_ref
  const attest=async()=>{
    if(currentHost()!==host) {
      check(typeof terminal.attach==='function' && valid())
      await terminal.attach(host)
    }
    check(valid() && currentHost()===host)
    const instance=await verifyHost()
    verified=true
    check(valid())
    return instance
  }
  const tools={[audio]:selected,renew,snapshot:async()=>result(await assign({}))}
  // The trusted responder supplies its original lane checkpoint. Never use
  // a sibling or shared revision in place of one returned on admission.
  const lane=accepted.checkpoint_revision
  const finish=async text=>{
    const saved=checkpoint()
    check(saved && Number.isSafeInteger(saved.checkpoint_revision) && saved.checkpoint_revision>=0 &&
      (lane===undefined || lane===saved.checkpoint_revision) &&
      saved.checkpoint && typeof saved.checkpoint==='object' && !Array.isArray(saved.checkpoint) &&
      valid() && !signal?.aborted && currentHost()===host)
    let raw
    try {
      submitted=true
      raw=await submit({chat_jid,message_id,executor_token,epoch,text,release_lease:true,
        checkpoint:saved.checkpoint,checkpoint_revision:saved.checkpoint_revision,
        ...(prefix==='paired_phone__'?{account_ref,generation_stamp}:{})})
    } catch { throw Error('finish_unconfirmed') }
    try { return result(raw) } catch { throw Error('finish_unconfirmed') }
  }
  const run=bindVoiceWake({accepted,route,scope,tools,current:valid,attest,
    fixture:args=>readVoiceFixture(sample,args),manifest,deadline,width,language,
    signal,now,translate,render,finish})
  let used=false
  return async()=>{
    check(!used)
    used=true
    try { return await run() }
    catch(error) {
      // Never retry a submitted finish. The original responder owns status
      // reconciliation or a fresh authorization check for a limitation reply.
      let disposition='stop'
      if(submitted) disposition='reconcile_finish'
      else if(!signal?.aborted && error?.cleanup_confirmed!==false &&
        !['cleanup','voice_launch','voice_exchange','startup_unconfirmed'].includes(error?.message)) {
        try { if(valid()) disposition='check_original_before_failure_reply' } catch {}
      }
      const detail=voiceFailureDetail(error||{})
      throw Object.assign(Error('voice_incomplete'),{disposition,...detail})
    }
  }
}
