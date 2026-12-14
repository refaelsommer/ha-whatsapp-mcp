// Bind in the trusted owner controller before public setup. Never serialize
// this closure or pass the assignment, source or token to the private worker.
// snapshot() supplies a freshly authenticated, unwrapped assignment_snapshot.
// current() checks the accepted source, destination, route and active deadlines.
export function bindVoiceRenewal(accepted, route, snapshot, current, renew, now=Date.now) {
  const {epoch,lease_expires,state}=accepted
  const {prefix,account_ref,generation_stamp,revision,executor_token}=route
  function requireBinding(ok) { if (!ok) throw Error('renew_binding') }
  requireBinding(state==='preparing' && Number.isSafeInteger(epoch) && epoch>0 &&
    Number.isSafeInteger(lease_expires) && typeof executor_token==='string' && executor_token.length>=32 &&
    typeof account_ref==='string' && account_ref.length>0 && typeof generation_stamp==='string' &&
    /^[a-f0-9]{64}$/.test(generation_stamp) && Number.isSafeInteger(revision) && revision>=0 &&
    ['person_a__','person_b__','paired_phone__'].includes(prefix) &&
    [snapshot,current,renew,now].every(f=>typeof f==='function'))
  let used=false, submitted=false
  async function renewOriginal() {
    requireBinding(!used)
    used=true
    const active=async()=>{
      const left=lease_expires*1000-now()
      requireBinding(left>15000 && left<=75000 && await current()===true)
    }
    await active()
    const a=await snapshot()
    requireBinding(a && !a.isError && !a.error && a.revision===revision &&
      !a.pending_context_activation && a.direct_responder==='dot' && Array.isArray(a.accounts))
    const paired=prefix==='paired_phone__'
    const matches=a.accounts.filter(x=>x.account_ref===account_ref || (!paired && x.tool_prefix===prefix))
    const x=matches[0]
    requireBinding(matches.length===1 && x.account_ref===account_ref && x.generation_stamp===generation_stamp &&
      x.invocation_configured===true && Array.isArray(x.responder_keys) && x.responder_keys.length===1 &&
      (paired ? x.scope==='self_only' && x.stable_tool_prefix===prefix :
        x.scope==='approved_routes' && !x.stable_tool_prefix && x.tool_prefix===prefix))
    const key=x.responder_keys[0]
    requireBinding(typeof key==='string' && /^[a-z0-9][a-z0-9._-]{0,79}$/.test(key))
    await active()
    requireBinding(now()<lease_expires*1000-15000)
    submitted=true
    return renew({operation:'renew',key,executor_token,epoch})
  }
  // Distinguish a local binding refusal from an attempted, uncertain RPC.
  // Neither status grants a retry or establishes provider acceptance.
  return Object.defineProperty(renewOriginal,'attempted',{get:()=>submitted})
}
