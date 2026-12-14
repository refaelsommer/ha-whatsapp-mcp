// Sealed one-page caller. The parent owns both PTYs and authenticates each
// service exit. The hosted responder alone owns the original invocation.
import {randomBytes} from 'node:crypto'
import {createInterface} from 'node:readline'
import {runInstalledVoice,bindVoiceDelivery} from './dot_voice_installed.mjs'

const [manifest,seconds,language]=process.argv.slice(2)
const expiry=Number(seconds), started=Date.now()
const WIDTH=8, PAGE=196608, RESERVE=15000, MAX_OUTPUT=15000
const PAGE_FIELDS=['part','parts','part_start_ms','part_end_ms','mime_type','byte_offset',
  'byte_count','part_bytes','part_complete','part_sha256','chunk_sha256','audio_base64']
const input=createInterface({input:process.stdin})[Symbol.asyncIterator]()
const check=ok=>{if(!ok)throw Error('short_voice')}
const exact=(o,...keys)=>o && typeof o==='object' && !Array.isArray(o) &&
  Object.keys(o).length===keys.length && keys.every(k=>Object.hasOwn(o,k))
const live=()=>Date.now()>=started && Date.now()+RESERVE<expiry*1000
const ascii=obj=>JSON.stringify(obj).replace(/[^ -~]/g,c=>
  '\\u'+c.charCodeAt(0).toString(16).padStart(4,'0'))+'\n'

// A slow verification may outlast the courier's quiet period. Keep each
// request paired with its response, even if a local poll queues behind it.
let pending=Promise.resolve()
function request(message,closing=false) {
  pending=pending.then(async()=>{
    check(closing || live())
    process.stdout.write(ascii(message))
    const line=await input.next()
    check(!line.done && line.value.length<=524288 && /^[ -~]+$/.test(line.value))
    check(closing || live())
    return JSON.parse(line.value)
  })
  return pending
}

let active=0,closed=0,pages=0,checks=0,digest,reported=false
async function io(args) {
  const closing=args.chars==='!\n'
  if(args.op==='launch') {
    check(!active && closed<2 && pages===2 &&
      args.mode===(closed===0?'public-v1':'relay-v1'))
    active=closed+1
  } else check(active && args.op==='exchange' && args.session_id===active)
  const result=await request(args,closing)
  if(closing) {
    active=0
    closed++
  }
  return result
}

async function fixture({byte_offset,byte_limit}) {
  check(!closed && !active && pages<2 && byte_offset===pages*PAGE && byte_limit===PAGE)
  const page=pages++
  const value=await request({op:'fixture',page})
  check(exact(value,...PAGE_FIELDS,...(page===0?['next_byte_offset']:[])))
  return value
}

async function call(args) {
  check(live() && active===2 && closed===1 && args.part===0 && !reported)
  const op=args.progress_action
  if(op==='read') {
    check(!digest && args.byte_offset===0 && args.byte_limit===PAGE && args.window===WIDTH)
    const p=await request({op})
    check(exact(p,...PAGE_FIELDS,'window','lease_expires',...(p?.gaps===0?['gaps']:[])) &&
      p.parts===1 && p.part_complete===true && p.chunk_sha256===p.part_sha256 &&
      Number.isSafeInteger(p.lease_expires))
    digest=p.part_sha256
    return p
  }
  check(digest && args.part_sha256===digest)
  if(op==='verify') {
    check(++checks<=2)
    const receipt=await request({op,part_sha256:digest})
    check(exact(receipt,'state','part','part_sha256'))
    return receipt
  }
  check(op==='recognized' && checks===2)
  const receipt=await request({op,part_sha256:digest})
  check(exact(receipt,'state','stage','part','part_sha256','progress_percent','completed',
    'gaps','lease_expires') && Number.isSafeInteger(receipt.lease_expires))
  reported=true
  return receipt
}

async function run() {
  check(process.argv.length===5 && /^[1-9][0-9]{0,11}$/.test(seconds) && live())
  const result=await runInstalledVoice({
    // Local session ordinal only. This caller never sees a real lease token
    // or epoch, never renews, and cannot extend the supplied hard deadline.
    accepted:{epoch:1,lease_expires:expiry},deadline:expiry,width:WIDTH,language,
    manifest,nonce:()=>randomBytes(16).toString('hex'),current:live,launch:io,exchange:io,
    fixture,call,renew:()=>{throw Error('renew_unavailable')}
  })
  check(closed===2 && !active && reported && result.completed===1 && result.gaps===0 &&
    result.last_part_sha256===digest && result.results.length===1)
  bindVoiceDelivery(result,live,expiry)(out=>{
    const text=out.results[0].text
    check(typeof text==='string' && text.trim() && !/[\x00-\x08\x0b-\x1f\x7f]/.test(text))
    const line=ascii({op:'done',text,part_sha256:digest})
    check(line.length<=MAX_OUTPUT && live())
    process.stdout.write(line)
  })
}
run().then(()=>process.stdin.destroy(),()=>process.exit(1))
