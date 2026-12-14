// In a retained hosted cell include the reviewed helper declarations inline
// in place of this static import. No runtime code loading or evaluation.
import {voiceFailureDetail} from './dot_voice_host.mjs'
// Hosted side of one invocation. Only the trusted caller knows the account,
// source and lease credentials. The sealed controller has no ambient tools.
export async function runVoiceProxy({call, leaseExpires, width, readLine, writeLine, close, ptyStatus, signal}) {
  const page = 196608, slots = new Map(), busy = new Set(), receipts = [], ranges = []
  const fields = 'state window lease_expires retry_after_seconds error_code part parts part_sha256 part_complete part_start_ms part_end_ms next_part byte_offset next_byte_offset byte_count part_bytes chunk_sha256 mime_type audio_base64 stage completed gaps progress_percent failure_stage'.split(' ')
  // Resume ordinary reads well before the 80 s sealed supervisor idle limit.
  const quietMs = 20000
  const began = Date.now(), cap = began + 3600000
  let timer, resolve, reject, stopped = false, expiry = 0, seq = 0, part = 0, offset = 0, total, gaps = 0
  const done = new Promise((yes,no) => {resolve=yes; reject=no})
  const own = new WeakSet()
  function error(code, substage) {
    const e=Object.assign(new Error(code), {code,substage,accepted_parts:receipts.length})
    const now=Date.now()
    e.elapsed_ms=Math.max(0,now-began)
    if (slots.size) e.oldest_slot_remaining_ms=Math.max(0,
      Math.floor(Math.min(...Array.from(slots.values(),s=>s.until))-now))
    own.add(e)
    return e
  }
  function settlement(e) {
    try {
      const s=ptyStatus?.()
      if (typeof s?.exchange_settled==='boolean') e.exchange_settled=s.exchange_settled
      for (const key of ['last_settled_seq','exchange_elapsed_ms'])
        if (Number.isSafeInteger(s?.[key]) && s[key]>=0) e[key]=s[key]
    } catch { /* Optional diagnostics never change the terminal result. */ }
  }
  function check(ok,code='integrity'){ if (!ok) throw error(code) }
  function fail(e) {
    if (stopped) return
    stopped = true
    reject(e)
  }
  const cancel = () => fail(error('cancelled'))
  function live() {
    check(!stopped && !signal?.aborted,'cancelled')
    if (expiry) check(Math.min(cap,expiry*1000,...Array.from(slots.values(),s=>s.until))>Date.now()+15000,'lease_deadline')
  }
  function validateExpiry(t,now) {
    check(Number.isFinite(t) && t*1000 > now+15000 && t*1000 <= now+301000,'lease_deadline')
  }
  function arm(t) {
    const now = Date.now()
    validateExpiry(t,now)
    expiry = Math.max(expiry,t)
    const wait = Math.min(cap, expiry*1000, ...Array.from(slots.values(),s=>s.until)) - 15000 - now
    check(wait>0,'lease_deadline')
    clearTimeout(timer)
    timer = setTimeout(()=>fail(error('lease_deadline')),wait)
  }
  async function exchange(id,a) {
    const i=a.part, action=a.progress_action, slot=slots.get(i), read=action==='read', verify=action==='verify'
    check(Number.isInteger(i) && i>=0 && i<(total??20) && !busy.has(i))
    const args={part:i,progress_action:action}
    if (read) {
      check(i===part && slots.size<width && a.byte_offset===offset && a.window===width && a.byte_limit===page)
      Object.assign(args,{byte_offset:offset,byte_limit:page,window:width})
    } else {
      check(slot && slot.digest===a.part_sha256 && slot.until>Date.now()+15000,'authorization')
      args.part_sha256=slot.digest
      if (verify) check(slot.checks<5)
      else {
        check(i===receipts.length && slot.checks>=2 && (action==='recognized'||action==='gap'))
        if (action==='gap') {
          check(['decode','recognition'].includes(a.failure_stage))
          args.failure_stage=a.failure_stage
        }
      }
    }
    check(Object.keys(args).length===Object.keys(a).length)
    busy.add(i)
    let r
    const op=read?'mcp_read':verify?'mcp_verify':'mcp_report'
    try { r=await call(args,{signal}) }
    catch { throw error('transport',op) }
    live()
    if (!r || r.isError || r.error || r.state==='failed' ||
        r.error_code && !(read && r.state==='processing' && r.error_code==='TRANSCRIPTION_PREPARING'))
      throw Object.assign(error(r?.error_code?'denied':'transport',op),voiceFailureDetail(r ?? {}))
    if (!verify) validateExpiry(r.lease_expires,Date.now())
    if (read) {
      check(r.window===width)
      if (r.state!=='processing') {
        check(r.part===i && r.byte_offset===offset && Number.isInteger(r.parts) && i<r.parts &&
          r.parts<=20 && (total===undefined || total===r.parts) &&
          typeof r.part_sha256==='string' && /^[a-f0-9]{64}$/.test(r.part_sha256))
        total=r.parts
        if (r.part_complete===true) {
          slots.set(i,{digest:r.part_sha256,until:r.lease_expires*1000,checks:0})
          ranges.push([r.part_start_ms,r.part_end_ms])
          part++
          offset=0
        } else {
          check(r.next_byte_offset===offset+page && offset<2*page)
          offset+=page
        }
      }
    } else {
      check(r.part===i && r.part_sha256===slot.digest,'receipt')
      if (verify) {
        check(r.state==='authorized' && !('lease_expires' in r),'authorization')
        slot.checks++
      } else {
        const nextGaps=gaps+Number(action==='gap')
        check(r.state==='reported' && r.stage==='recognition' && r.gaps===nextGaps &&
          r.completed===i+1-nextGaps && r.progress_percent===Math.floor(100*r.completed/total) &&
          r.failure_stage===args.failure_stage,'receipt')
        gaps=nextGaps
        ranges[i].push(args.failure_stage)
        receipts.push(slot.digest)
        slots.delete(i)
      }
    }
    arm(verify?expiry:r.lease_expires)
    const reply=Object.fromEntries(fields.filter(k=>Object.hasOwn(r,k)).map(k=>[k,r[k]]))
    busy.delete(i)
    await writeLine(JSON.stringify({id,reply})+'\n')
  }
  function checked(o) {
    check(o && o.parts===total && o.gaps===gaps && o.completed===receipts.length-gaps &&
      o.last_part_sha256===receipts.at(-1) && o.last_part===receipts.length-1 &&
      Array.isArray(o.results) && o.results.length===receipts.length && o.results.every((v,i)=>
        v.part===i && v.start_ms===ranges[i][0] && v.end_ms===ranges[i][1] &&
        v.failure_stage===ranges[i][2] && (v.failure_stage ? !('text' in v) : typeof v.text==='string' && v.text.trim())),
      'receipt')
    return o
  }
  async function pump() {
    for (;;) {
      const m=JSON.parse(await readLine())
      live()
      if (m.op==='done') {
        check(!busy.size && !slots.size && total===receipts.length,'receipt')
        resolve(checked(m.outcome))
        return
      }
      if (m.op==='failed') {
        const code=['authorization','receipt','lease_deadline','decode','recognition','integrity','cancelled'].includes(m.code)?m.code:'transport'
        const e=error(code,['bridge_frame','bridge_read','bridge_write','worker_transport'].includes(m.substage)?m.substage:'worker')
        if (code==='decode'||code==='recognition') {
          if (m.partial && receipts.length>gaps) e.partial=checked(m.partial)
          const i=receipts.length, head=slots.get(i)
          if (m.stopped && head?.checks && !busy.has(i) && m.stopped.part===i &&
              m.stopped.part_sha256===head.digest && m.stopped.failure_stage===code)
            e.stopped={progress_action:'stopped',part:i,part_sha256:head.digest,failure_stage:code}
        }
        throw e
      }
      check(!m.op && m.id===++seq && m.args && typeof m.args==='object')
      // Until part zero is released, no other part can need verification.
      // With a confirmed single part the next worker step also depends on
      // this reply. Avoid a competing ping while the MCP call is in flight.
      // For a slow call resume normal reads only, never retry the exchange.
      const serial = part === 0 || total === 1
      const task = exchange(seq,m.args)
      if (serial) {
        let wake
        try {
          await Promise.race([task,done,new Promise(r=>{wake=setTimeout(r,quietMs)})])
        } finally { clearTimeout(wake) }
        if (stopped) return
      }
      task.catch(safeFail)
    }
  }
  function safeFail(e) {
    if (own.has(e)) return fail(e)
    let stage
    try { stage=e?.substage } catch {}
    fail(error('transport',['pty_timeout','pty_provider','pty_digest','pty_frame','pty_closed'].includes(stage)?stage:'bridge'))
  }
  let primary
  try {
    check(Number.isInteger(width)&&width>=2&&width<=8)
    live()
    signal?.addEventListener('abort',cancel,{once:true})
    arm(leaseExpires)
    pump().catch(safeFail)
    return await done
  } catch (e) {
    primary=own.has(e)?e:error('transport','bridge')
    throw primary
  } finally {
    stopped=true
    clearTimeout(timer)
    signal?.removeEventListener('abort',cancel)
    try {
      await close()
      if (primary) {
        primary.cleanup_confirmed=true
        settlement(primary)
      }
    } catch (cause) {
      // Suppress partial text and stop requests on uncertain cleanup. Keep
      // the original failure watermark and timing separate from settlement.
      let stage
      try { stage=cause?.substage } catch {}
      const cleanup=['pty_cleanup_timeout','pty_cleanup_provider'].includes(stage)?stage:'bridge_cleanup'
      const e=error('cleanup',primary?primary.substage:cleanup)
      e.cleanup_substage=cleanup
      e.cleanup_confirmed=false
      if (primary) {
        Object.assign(e,voiceFailureDetail(primary))
        e.primary_code=primary.code
        e.accepted_parts=primary.accepted_parts
        e.elapsed_ms=primary.elapsed_ms
        if (primary.oldest_slot_remaining_ms!==undefined)
          e.oldest_slot_remaining_ms=primary.oldest_slot_remaining_ms
      }
      settlement(e)
      throw e
    }
  }
}
