// Synthetic-only intake for the sealed service. No account or remote callable.
// The caller must acquire two fresh check_audio_playback pages on each wake.
import {createHash} from 'node:crypto'
import {runVoiceHost} from './dot_voice_host.mjs'

const FULL='2d6c573f05c293861d0af18856308c7fea3b775bcc79193fb2387128230bd2e5'
const HASH=['0ffa7588007f0332a907d78621c1cbacc79d045368abf660323177432415d9a3',
            'e892020106020d4c23d5572b84e95f681a165d22842e043e05e6031b0dc7db3e']
const LENGTH=[196608,16612], BLOCK=32000
const digest=data=>createHash('sha256').update(data).digest('hex')
function check(ok) { if (!ok) throw Error('public_proof') }

export function publicIntake() {
  let index=0, encoded='', sealed=false
  const pages=[]
  return {
    push(line) {
      check(!sealed && index<2 && typeof line==='string')
      const [page,offset,body,...extra]=line.split(':')
      const size=4*Math.ceil(LENGTH[index]/3)
      check(!extra.length && page===String(index) && offset===String(encoded.length) &&
        body?.length===Math.min(BLOCK,size-encoded.length) && /^[A-Za-z0-9+/]+={0,2}$/.test(body))
      encoded+=body
      const count=encoded.length
      if (count===size) {
        const raw=Buffer.from(encoded,'base64')
        check(raw.length===LENGTH[index] && digest(raw)===HASH[index] && raw.toString('base64')===encoded)
        pages.push(raw)
        index++
        encoded=''
      }
      return {page:Number(page),received:count,complete:index===2}
    },
    async prove({width,leaseExpires,signal,readLine,writeLine,close}) {
      check(!sealed && index===2 && digest(Buffer.concat(pages))===FULL)
      sealed=true
      let reads=0,checks=0,reports=0
      const identity={part:0,part_sha256:FULL}
      const outcome=await runVoiceHost({width,leaseExpires,signal,readLine,writeLine,close,hash:digest,
        call:async a=>{
          check(a.part===0 && !reports)
          if (a.progress_action==='read') {
            const i=reads++
            check(i<2 && a.byte_offset===i*LENGTH[0] && a.byte_limit===LENGTH[0] && a.window===width)
            return {...identity,window:width,lease_expires:leaseExpires,mime_type:'audio/ogg',
              part_start_ms:0,part_end_ms:35048,parts:1,part_bytes:213220,byte_offset:a.byte_offset,
              byte_count:LENGTH[i],chunk_sha256:HASH[i],audio_base64:pages[i].toString('base64'),
              part_complete:i===1,...(i===0?{next_byte_offset:LENGTH[0]}:{})}
          }
          check(reads===2 && a.part_sha256===FULL)
          if (a.progress_action==='verify') {
            check(++checks<=2)
            return {...identity,state:'authorized'}
          }
          check(a.progress_action==='recognized' && checks===2)
          reports++
          return {...identity,state:'reported',stage:'recognition',gaps:0,completed:1,
            progress_percent:100,lease_expires:leaseExpires}
        }})
      check(reports===1 && outcome.completed===1 && outcome.gaps===0 && !signal.aborted)
      const phrase=outcome.results[0].text.toLowerCase().replace(/[’']/g,'')
        .replace(/[^a-z0-9]+/g,' ').trim().replace(/\b7\b/g,'seven')
      // Return a hash only. The authorized caller independently compares its
      // own pinned expected phrase digest before any private child is launched.
      return {state:'public_result',phrase_sha256:digest(phrase),reads,checks,reports}
    }
  }
}
