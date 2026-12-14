// Static caller for one admitted wake. The embedding supplies only scoped
// capabilities. Never send the accepted invocation or a credential to a PTY.
import {voiceAuthority} from './dot_voice_authority.mjs'
import {runVoiceCourier} from './dot_voice_courier.mjs'
import {sha256} from './dot_voice_host.mjs'
import {readVoiceReady} from './dot_voice_ready.mjs'
import {voiceStartLease} from './dot_voice_start.mjs'

const PAGE=196608, FRAME=32000, RESERVE=15000, LIMIT=512000
const SAMPLE='2d6c573f05c293861d0af18856308c7fea3b775bcc79193fb2387128230bd2e5'
const ANCHOR='fe5e6363a56ebef074bdf3c2250f94e3add4c296320b210ea4985c4854461c4f'
function check(ok,code='integrity') { if(!ok) throw Error(code) }
function exact(a,b) {
  return a && Object.keys(a).length===Object.keys(b).length &&
    Object.entries(b).every(([k,v])=>Object.hasOwn(a,k)&&a[k]===v)
}
function parse(line) {
  check(typeof line==='string' && /^[ -~]+\n$/.test(line) && line.length<=32768)
  try { return JSON.parse(line) } catch { throw Error('framing') }
}
function pages(unbase64) {
  let bytes,digest,offset=0,part=0
  return async page=>{
    const end=offset+page.byte_count
    check(page.part===part && page.byte_offset===offset && page.mime_type==='audio/ogg' &&
      Number.isSafeInteger(page.part_bytes) && page.part_bytes>offset && page.part_bytes<=LIMIT &&
      page.byte_count===Math.min(PAGE,page.part_bytes-offset) &&
      page.part_complete===(end===page.part_bytes) &&
      (page.part_complete?!('next_byte_offset' in page):page.next_byte_offset===end) &&
      typeof page.audio_base64==='string' && page.audio_base64.length===4*Math.ceil(page.byte_count/3) &&
      /^[a-zA-Z0-9+/]+={0,2}$/.test(page.audio_base64))
    const chunk=await unbase64(page.audio_base64)
    check(chunk instanceof Uint8Array && chunk.length===page.byte_count && sha256(chunk)===page.chunk_sha256)
    if(offset===0) {bytes=new Uint8Array(page.part_bytes);digest=page.part_sha256}
    check(bytes.length===page.part_bytes && digest===page.part_sha256)
    bytes.set(chunk,offset)
    offset=end
    if(page.part_complete) {
      check(sha256(bytes)===digest)
      bytes.fill(0)
      bytes=undefined
      offset=0
      part++
    }
  }
}

export async function runInstalledVoice({launch,exchange,fixture,call,current,now=Date.now,nonce,
  manifest,accepted,deadline,width,language,renew,signal,
  unbase64=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0))}) {
  const start=now(), used=new Set(),sessions=new Set()
  check(Number.isSafeInteger(deadline)&&deadline*1000<=start+3600000 &&
    Number.isInteger(width)&&width>=2&&width<=8 && ['en','he','auto'].includes(language) &&
    typeof manifest==='string'&&/^[0-9a-f]{64}$/.test(manifest) &&
    Number.isSafeInteger(accepted.lease_expires)&&accepted.lease_expires<=deadline &&
    accepted.lease_expires*1000<=start+301000 && Number.isSafeInteger(accepted.epoch)&&accepted.epoch>0)
  const live=()=>!signal?.aborted && now()>=start && now()+RESERVE<deadline*1000 && current()===true
  const guard=expiry=>check(live() && now()+RESERVE<expiry*1000,'authorization')
  const valid=r=>r && !r.isError && !r.error && !r.truncated && typeof r.output==='string'
  async function open(mode,lease_expires) {
    guard(lease_expires)
    const id=nonce()
    check(typeof id==='string'&&/^[a-f0-9]{32}$/.test(id)&&!used.has(id))
    used.add(id)
    const ready={mode,nonce:id,lease_expires,deadline,width,language:mode==='public-v1'?'en':language}
    const first=await launch({op:'launch',...ready})
    const session_id=first?.session_id
    check(Number.isSafeInteger(session_id)&&session_id>0&&!sessions.has(session_id),'session')
    sessions.add(session_id)
    let stopped=false
    const send=chars=>exchange({op:'exchange',session_id,chars})
    async function close() {
      check(!stopped,'duplicate_stop')
      stopped=true
      const r=await send('!\n')
      check(valid(r)&&r.exit_code===0&&r.session_id==null,'cleanup')
      const status=parse(r.output)
      check([0,2].includes(status.worker)&&exact(status,{state:'closed',nonce:id,node:0,
        worker:status.worker,...(mode==='relay-v1'?{peer:0}:{})}),'cleanup')
      return status.worker===0
    }
    try {
      await readVoiceReady(first,{now,live,deadlineMs:lease_expires*1000-RESERVE,
        drain:()=>send(''),attest:s=>exact(parse(s),{state:'ready',manifest,...ready})})
    } catch(error) { await close(); throw error }
    return {close,async frame(chars) {
      check(!stopped && live() && chars.length<=32768,'authorization')
      const r=await send(chars)
      check(valid(r)&&r.session_id===session_id&&r.exit_code==null&&live(),'session')
      return r.output
    }}
  }
  const original=accepted.lease_expires, sample=[], validate=pages(unbase64)
  for(const byte_offset of [0,PAGE]) {
    guard(original)
    const p=await fixture({byte_offset,byte_limit:PAGE})
    guard(original)
    check(p && !p.error && !p.isError && !('error_code' in p) && !('state' in p) &&
      p.part_sha256===SAMPLE && p.part_bytes===213220 && p.parts===1 && p.byte_offset===byte_offset)
    await validate(p)
    sample.push(p.audio_base64)
  }
  const proof=await open('public-v1',original)
  let proved=false
  try {
    async function ask(line) {
      guard(original)
      let raw=await proof.frame(line)
      for(let n=0;n<2&&!raw.includes('\n');n++) {
        guard(original)
        raw+=await proof.frame('?\n')
      }
      guard(original)
      return parse(raw)
    }
    for(const [page,s] of sample.entries()) {
      for(let offset=0;offset<s.length;offset+=FRAME) {
        const body=s.slice(offset,offset+FRAME),received=offset+body.length
        check(exact(await ask(page+':'+offset+':'+body+'\n'),
          {page,received,complete:page===1&&received===s.length}))
      }
    }
    let r
    do { r=await ask('P\n') } while(exact(r,{state:'pending'}))
    check(exact(r,{state:'public_result',phrase_sha256:ANCHOR,reads:2,checks:2,reports:1}),'public_proof')
    proved=true
  } finally {
    sample.length=0
    const clean=await proof.close()
    check(!proved||clean,'cleanup')
  }
  guard(original)
  const leaseExpires=await voiceStartLease(accepted,renew,now)
  check(leaseExpires<=deadline)
  const verify=pages(unbase64)
  const authority=voiceAuthority({width,leaseExpires,signal,now,current:live,
    call:async args=>{
      check(authority.live(),'authorization')
      const r=await call(args)
      check(authority.live(),'authorization')
      if(args.progress_action==='read' && r && !r.state && !r.error && !r.isError && !('error_code' in r)) {
        await verify(r)
        check(authority.live(),'authorization')
      }
      return r
    }})
  const worker=await open('relay-v1',leaseExpires)
  let complete=false
  const value=await runVoiceCourier({...authority,hash:sha256,signal,exchange:worker.frame,
    terminate:async()=>{complete=await worker.close();return true}})
  check(complete&&live(),'cleanup')
  return value
}

// Guard the final handoff again if the caller yielded after recognition.
// A missing or uncertain consumer receipt never permits re-dispatch.
export function bindVoiceDelivery(outcome,current,deadline,now=Date.now) {
  let used=false
  return consume=>{
    check(!used,'already_consumed')
    used=true
    check(current()===true &&
      now()+RESERVE<Math.min(outcome.lease_expires,deadline)*1000,'authorization')
    return consume(outcome)
  }
}
