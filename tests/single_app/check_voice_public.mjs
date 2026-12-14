import assert from 'node:assert/strict'
import {test} from 'node:test'
import {readFileSync} from 'node:fs'
import {createHash} from 'node:crypto'
import {spawn} from 'node:child_process'
import {once} from 'node:events'
import {fileURLToPath} from 'node:url'
import {createInterface} from 'node:readline'
import {publicIntake} from '../../clients/dot_voice_public.mjs'
const sample=readFileSync(new URL('../../whatsapp_mcp/audio_check_wide.ogg',import.meta.url))
const hash=b=>createHash('sha256').update(b).digest('hex')
const lines=[]
for(const [i,b] of [sample.subarray(0,196608),sample.subarray(196608)].entries()) {
  const s=b.toString('base64')
  for(let n=0;n<s.length;n+=32000) lines.push(i+':'+n+':'+s.slice(n,n+32000))
}
test('reject malformed, unpinned, repeated and reordered public frames before proof',async()=>{
  const p=publicIntake()
  assert.throws(()=>p.push('0:0:'))
  assert.throws(()=>p.push(lines[1]))
  p.push(lines[0])
  assert.throws(()=>p.push(lines[0]))
  await assert.rejects(p.prove({}))
  for(const i of [0,9]) {
    const q=publicIntake()
    assert.throws(()=>lines.forEach((line,n)=>q.push(n===i?line.replace(/:0:./,':0:Z'):line)))
  }
})
test('real public process receives both pages once, returns only the normalized hash and closes',
 {timeout:15000},async t=>{
  const path=fileURLToPath(new URL('../../clients/dot_voice_node.mjs',import.meta.url))
  const child=spawn(process.execPath,[path,'8',String(Math.floor(Date.now()/1000)+240),'public-v1'],
    {stdio:Array(6).fill('pipe'),env:{DOT_VOICE_READY:'1'}})
  const exit=once(child,'exit')
  t.after(()=>{if(child.exitCode===null)child.kill()})
  const reader=stream=>createInterface({input:stream})[Symbol.asyncIterator]()
  const terminal=reader(child.stdout),worker=reader(child.stdio[4])
  child.stdio[4].on('end',()=>child.stdio[3].end())
  const next=async it=>{const v=await it.next();assert.equal(v.done,false);return JSON.parse(v.value)}
  assert.equal((await once(child.stdio[5],'data'))[0].toString(),'R')
  for (const [i,line] of lines.entries()) {
    child.stdin.write(line+'\n')
    const [page,offset,data]=line.split(':')
    assert.deepEqual(await next(terminal),{page:+page,received:+offset+data.length,complete:i===9})
  }
  let id=0
  async function rpc(op,extra) {
    child.stdio[3].write(JSON.stringify({op,id:++id,...extra})+'\n')
    const value=await next(worker)
    assert.equal(value.id,id)
    return value.reply
  }
  const identity={part:0,part_sha256:hash(sample)}
  for(const byte_offset of [0,196608]) {
    const r=await rpc('read',{part:0,byte_offset})
    assert.equal(r.part_sha256,identity.part_sha256)
    assert.ok(sample.subarray(byte_offset,byte_offset+196608).equals(Buffer.from(r.audio_base64,'base64')))
  }
  for(let i=0;i<2;i++)assert.equal((await rpc('verify',identity)).state,'authorized')
  assert.equal((await rpc('result',{...identity,text:'Test 7.'})).completed,1)
  child.stdio[3].write('{"op":"done","completed":1,"gaps":0}\n')
  child.stdin.write('P\n')
  assert.deepEqual(await next(terminal),{state:'public_result',phrase_sha256:hash('test seven'),reads:2,checks:2,reports:1})
  child.stdin.end('!\n')
  assert.deepEqual(await exit,[0,null])
})
