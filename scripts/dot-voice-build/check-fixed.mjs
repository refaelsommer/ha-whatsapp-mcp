import {execFileSync} from 'node:child_process'
import {mkdtempSync,rmSync,appendFileSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {fileURLToPath} from 'node:url'
const dir=mkdtempSync(join(tmpdir(),'fixed-voice-'))
try {
  const file=join(dir,'peer.mjs')
  const pin=JSON.parse(execFileSync(process.execPath,[fileURLToPath(new URL('fixed.mjs',import.meta.url)),file]))
  appendFileSync(file,`
import {createHash} from 'node:crypto'
import assert from 'node:assert/strict'
const hash=data=>createHash('sha256').update(data).digest('hex')
assert.equal(hash(Function.prototype.toString.call(fixedPeer)), '${pin.sha256}')
const {sha256,voiceAuthority,runVoiceCourier}=fixedPeer()
for(const n of [0,64,32768,196608]) {
  const data=Uint8Array.from({length:n},(_,i)=>i%251)
  assert.equal(sha256(data),hash(data))
}
const a=voiceAuthority({call:async()=>({error_code:'AUDIO_TOO_LARGE',limit_bytes:64000}),
  current:()=>true,width:8,leaseExpires:Date.now()/1000+222})
let closed=0
await assert.rejects(runVoiceCourier({...a,hash:sha256,terminate:()=>{closed++},
  exchange:async line=>{
    const {seq}=JSON.parse(line)
    const data=JSON.stringify({id:1,command:['next',0,0]})+'\\n'
    return JSON.stringify({seq,data,sha256:hash(data)})+'\\n'
  }}),{code:'denied',limit_bytes:64000,substage:'mcp_read'})
assert.equal(closed,1)
`)
  execFileSync(process.execPath,['--disallow-code-generation-from-strings',file],{stdio:'inherit'})
  console.log(pin)
} finally {rmSync(dir,{recursive:true,force:true})}
