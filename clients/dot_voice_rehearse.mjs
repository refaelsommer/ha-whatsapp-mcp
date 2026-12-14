// Static synthetic-only binding. No account selector, credential or network.
import {createHash,randomBytes} from 'node:crypto'
import {readFileSync} from 'node:fs'
import {createInterface} from 'node:readline'
import {bindVoiceDelivery,runInstalledVoice} from './dot_voice_installed.mjs'

const [wide,short,manifest]=process.argv.slice(2)
const input=createInterface({input:process.stdin})[Symbol.asyncIterator]()
const hash=b=>createHash('sha256').update(b).digest('hex')
const started=Date.now(),expiry=Math.floor(started/1000)+300
const stats={public_frames:0,short_frames:0,reads:0,checks:0,reports:0}
const frames=['','public_frames','short_frames']
const check=ok=>{if(!ok) throw Error('trial')}
const send=obj=>process.stdout.write(JSON.stringify(obj)+'\n')
let current=true,active=0,transition,closed=0
const live=()=>current && Date.now()+15000<expiry*1000
async function io(args) {
  check(live())
  if(args.op==='launch') {
    check(!active && closed<2)
    active=closed+1
  } else {
    check(active && args.session_id===active)
    if(args.chars!=='!\n')stats[frames[active]]++
  }
  send(args)
  const reply=await input.next()
  check(!reply.done)
  const response=JSON.parse(reply.value)
  if(args.chars==='!\n') {
    if(active===1)transition=Date.now()
    active=0
    closed++
  }
  return response
}
function page(raw,offset,end) {
  const chunk=raw.subarray(offset,offset+196608)
  const next=offset+chunk.length
  return {part:0,parts:1,mime_type:'audio/ogg',byte_offset:offset,byte_count:chunk.length,
    part_sha256:hash(raw),chunk_sha256:hash(chunk),part_bytes:raw.length,
    part_start_ms:0,part_end_ms:end,part_complete:next===raw.length,
    ...(next===raw.length?{}:{next_byte_offset:next}),audio_base64:chunk.toString('base64')}
}
async function run() {
  const fixture=readFileSync(wide)
  check(hash(fixture)==='2d6c573f05c293861d0af18856308c7fea3b775bcc79193fb2387128230bd2e5')
  let identity
  const out=await runInstalledVoice({
    accepted:{epoch:1,lease_expires:expiry},deadline:expiry,width:8,language:'en',
    manifest,nonce:()=>randomBytes(16).toString('hex'),current:live,launch:io,exchange:io,
    fixture:({byte_offset})=>page(fixture,byte_offset,35048),
    renew:()=>{throw Error('unexpected_renew')},
    call:async a=>{
      check(live()&&active===2&&closed===1&&a.part===0)
      const action=a.progress_action
      await new Promise(r=>setTimeout(r,{read:1900,verify:2000,recognized:2100}[action]))
      check(live())
      if(action==='read') {
        check(++stats.reads===1 && a.window===8 && a.byte_offset===0 && a.byte_limit===196608)
        const raw=readFileSync(short)
        check(hash(raw)==='fe57e0769e23973da131180fdd4d633168d187eb80b441d96d701af4d479f987')
        identity={part:0,part_sha256:hash(raw)}
        return {...page(raw,0,11000),window:8,lease_expires:expiry}
      }
      check(identity && a.part_sha256===identity.part_sha256)
      if(action==='verify') {
        check(++stats.checks<=2)
        return {...identity,state:'authorized'}
      }
      check(action==='recognized' && stats.checks===2 && ++stats.reports===1)
      return {...identity,state:'reported',stage:'recognition',completed:1,gaps:0,
        progress_percent:100,lease_expires:expiry}
    }})
  check(live()&&closed===2&&out.completed===1&&out.gaps===0&&stats.reports===1)
  const phrase=out.results[0].text.toLowerCase().replace(/[’']/g,'')
    .replace(/[^a-z0-9]+/g,' ').trim().replace(/\b7\b/g,'seven')
  check(hash(phrase)==='fe5e6363a56ebef074bdf3c2250f94e3add4c296320b210ea4985c4854461c4f')
  // Withdraw the simulated grant between checking the anchor and delivery.
  const deliver=bindVoiceDelivery(out,live,expiry)
  current=false
  let consumed=false,denied=false
  try { deliver(()=>{consumed=true}) } catch(e) {denied=e.message==='authorization'}
  check(denied && !consumed)
  const end=Date.now()
  send({op:'metrics',...stats,public_ms:transition-started,short_ms:end-transition,total_ms:end-started,
    public_ok:true,short_ok:true,closed:true,revoked_ok:true})
}
run().then(()=>process.stdin.destroy(),()=>process.exit(1))
