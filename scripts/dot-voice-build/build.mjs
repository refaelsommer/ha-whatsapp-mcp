// Offline build step. Never run a compiler or load JavaScript on an owner wake.
import {transform} from 'esbuild-wasm'
import {writeFileSync} from 'node:fs'
import {runInNewContext} from 'node:vm'
import assert from 'node:assert/strict'
import {hash,sources} from './sources.mjs'

const names = ['runVoiceHost','sha256','createVoicePTY','voiceStartLease','readVoiceReady']
const source = ['host','pty','start','ready'].map(sources).join('\n')
const program = 'const {'+names+'}=(()=>{\n'+source.replace(/^export /gm,'')+
  '\nreturn {'+names+'}})();'
const {code,warnings} = await transform(program,{target:'es2022',minify:true,
  charset:'ascii',legalComments:'none',treeShaking:false})
assert.deepEqual(warnings,[])
assert.equal(hash(code),'72fff220b9832fd911c49032709eb79ae2c25b31d9ebc41a49a63796f5c8e30f',
  'Review the output before updating the pinned digest')
assert.doesNotMatch(code,/\b(?:import|require|eval|Function|fetch|process|Buffer|XMLHttpRequest)\b/)
assert.ok(code.length < source.length * 0.7)
const check = runInNewContext(code+'\n;({'+names+'})', {setTimeout,clearTimeout},
  {contextCodeGeneration:{strings:false,wasm:false},timeout:1000})
for (const key of names) assert.equal(typeof check[key],'function')
for(const n of [0,63,64,196608]) {
  const page=Uint8Array.from({length:n},(_,i)=>i%251)
  assert.equal(check.sha256(page),hash(page))
}
const now=1800000000
assert.equal(await check.voiceStartLease({epoch:1,lease_expires:now+222},
  ()=>assert.fail('unneeded renewal'),()=>now*1000),now+222)
assert.equal(await check.readVoiceReady({session_id:2,output:'START'},
  {attest:line=>line==='STARTED\n',drain:async()=>({session_id:2,output:'ED\n'}),
    now:()=>now*1000,deadlineMs:now*1000+15000,live:()=>true}),2)
let closed=0
await assert.rejects(check.runVoiceHost({leaseExpires:0,readLine:assert.fail,
  writeLine:assert.fail,call:assert.fail,close:()=>{closed++}}),{code:'lease_deadline'})
assert.equal(closed,1)
console.log(JSON.stringify({original:Buffer.byteLength(source),compiled:code.length,sha256:hash(code)}))
if (process.argv[2]) writeFileSync(process.argv[2],code,{flag:'wx',mode:0o600})
