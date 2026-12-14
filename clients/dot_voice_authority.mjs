// The trusted caller supplies one invocation-bound audio call and live owner
// predicate. No child-supplied argument object ever reaches that capability.
import {voiceFailureDetail} from './dot_voice_host.mjs'

export function voiceAuthority({call, current, width, leaseExpires, signal, now=Date.now}) {
  const page=196608, until=now()+3600000, parts=[], busy=new Set()
  const fields='window lease_expires part parts byte_offset byte_count part_bytes part_start_ms part_end_ms part_sha256 part_complete chunk_sha256 mime_type next_part next_byte_offset audio_base64'.split(' ')
  let lease=0, total, partial, offset=0, head=0, gaps=0, seq=0, closed=false, retryAt=0
  function check(ok,code='integrity',stage) {
    if (!ok) {
      closed=true
      throw Object.assign(Error(code),{code,substage:stage,accepted_parts:head})
    }
  }
  function live() {
    try {
      return !closed && !signal?.aborted && current()===true &&
        Math.min(until,lease,...parts.slice(head).map(p=>p.end))>now()+15000
    } catch { return false }
  }
  function extend(t) {
    const ms=t*1000
    check(Number.isFinite(t) && ms>now()+15000 && ms<=now()+301000,'lease_deadline')
    lease=Math.max(lease,ms)
    return ms
  }
  check(Number.isInteger(width) && width>=2 && width<=8)
  extend(leaseExpires)
  async function send(id,command) {
    check(live(),'authorization')
    check(id===++seq && Array.isArray(command))
    const [op,i,value,stage]=command, p=parts[i], next=op==='next', verify=op==='check'
    check(Number.isInteger(i) && i>=0 && i<(total??20) && !busy.has(i) &&
      command.length===(op==='gap'?4:3))
    let args
    if (next) {
      check(i===parts.length && i-head<width && value===offset && now()>=retryAt)
      args={progress_action:'read',part:i,byte_offset:offset,byte_limit:page,window:width}
    } else {
      check(i>=head && p && value===p.digest,'authorization')
      args={part:i,part_sha256:p.digest}
      if (verify) {
        check(p.checks<5,'authorization')
        args.progress_action='verify'
      } else {
        check(i===head && p.checks>=2 && (op==='result'||op==='gap'),'receipt')
        args.progress_action='recognized'
        if (op==='gap') {
          check(stage==='recognition'||stage==='decode')
          args.progress_action='gap'
          args.failure_stage=stage
        }
      }
    }
    busy.add(i)
    const at=next?'mcp_read':verify?'mcp_verify':'mcp_report'
    let r
    try { r=await call(args,{signal}) } catch { check(false,'transport',at) }
    check(live(),'authorization')
    busy.delete(i)
    // Reject ambiguous envelopes before projection can hide a state or error.
    check(r && typeof r==='object' && !Array.isArray(r),'transport',at)
    const pending=next && r.state==='processing' && r.error_code==='TRANSCRIPTION_PREPARING'
    if (r.error || r.isError || r.state==='failed' || ('error_code' in r && !pending) ||
        (next && 'state' in r && !pending)) {
      const details=voiceFailureDetail(r)
      closed=true
      const code=details.error_code?'denied':'transport'
      throw Object.assign(Error(code),details,{code,substage:at,accepted_parts:head})
    }
    if (next) {
      const end=extend(r.lease_expires)
      check(r.window===width)
      if (pending) {
        const delay=r.retry_after_seconds
        check(Number.isSafeInteger(delay) && delay>0 && !('audio_base64' in r))
        retryAt=now()+1000*delay
        return {window:width,state:'processing',error_code:r.error_code,retry_after_seconds:delay,lease_expires:r.lease_expires}
      }
      check(r.part===i && r.byte_offset===offset &&
        Number.isInteger(r.parts) && r.parts>i && r.parts<=20 && (total??r.parts)===r.parts &&
        typeof r.part_sha256==='string' && /^[a-f0-9]{64}$/.test(r.part_sha256))
      check((partial??r.part_sha256)===r.part_sha256 && Number.isInteger(r.part_start_ms) &&
        Number.isInteger(r.part_end_ms) && r.part_start_ms===(parts.at(-1)?.end_ms??0) &&
        r.part_end_ms>r.part_start_ms && r.part_end_ms<=2700000)
      total=r.parts
      if (r.part_complete===true) {
        parts.push({end,digest:r.part_sha256,start_ms:r.part_start_ms,end_ms:r.part_end_ms,checks:0})
        partial=undefined
        offset=0
      } else {
        check(r.part_complete===false && r.next_byte_offset===offset+page && offset<2*page)
        partial=r.part_sha256
        offset+=page
      }
      return Object.fromEntries(fields.filter(k=>Object.hasOwn(r,k)).map(k=>[k,r[k]]))
    }
    const identity={part:i,part_sha256:p.digest}
    check(r.part===i && r.part_sha256===p.digest,'receipt')
    if (verify) {
      check(r.state==='authorized' && !('lease_expires' in r),'authorization')
      p.checks++
      return {...identity,state:'authorized'}
    }
    extend(r.lease_expires)
    const missed=gaps+Number(op==='gap')
    check(r.state==='reported' && r.stage==='recognition' && r.gaps===missed &&
      r.completed===head+1-missed && r.progress_percent===Math.floor(100*r.completed/total) &&
      r.failure_stage===stage && Object.hasOwn(r,'failure_stage')===(op==='gap'),'receipt')
    p.stage=stage
    gaps=missed
    head++
    return {...identity,state:'reported',stage:'recognition',lease_expires:r.lease_expires,
      completed:r.completed,gaps,progress_percent:r.progress_percent,...(stage?{failure_stage:stage}:{})}
  }
  function request(id,command) {
    const task=send(id,command)
    task.quiet=!parts.length || total===1
    return task
  }
  function checked(o) {
    check(head>0 && o && o.parts===total && o.completed===head-gaps && o.gaps===gaps &&
      o.last_part===head-1 && o.last_part_sha256===parts[head-1].digest &&
      Array.isArray(o.results) && o.results.length===head,'receipt')
    const results=o.results.map((v,i)=>{
      const {start_ms,end_ms,stage}=parts[i]
      check(v && v.part===i && v.start_ms===start_ms && v.end_ms===end_ms &&
        v.failure_stage===stage && (stage?!('text' in v):typeof v.text==='string' && v.text.trim()),'receipt')
      return {part:i,start_ms,end_ms,...(stage?{failure_stage:stage}:{text:v.text})}
    })
    return {parts:total,completed:head-gaps,gaps,last_part:head-1,last_part_sha256:parts[head-1].digest,
      lease_expires:lease/1000,results}
  }
  function finish(m) {
    check(live(),'authorization')
    closed=true
    if (m.op==='failed') {
      const code=['authorization','receipt','lease_deadline','decode','recognition','integrity','cancelled'].includes(m.code)?m.code:'transport'
      const e=Object.assign(Error(code),{code,accepted_parts:head})
      if (code==='recognition'||code==='decode') {
        if (head>gaps && m.partial) e.partial=checked(m.partial)
        const p=parts[head], s=m.stopped
        if (p?.checks && !busy.has(head) && s?.part===head && s.part_sha256===p.digest && s.failure_stage===code)
          e.stopped={progress_action:'stopped',part:head,part_sha256:p.digest,failure_stage:code}
      }
      throw e
    }
    check(m.op==='done' && head===total && !busy.size,'receipt')
    return checked(m.outcome)
  }
  return {live,request,finish}
}
