// Simulate a faulty inner controller while the real peer owns both channels.
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {spawn} from 'node:child_process'
import {createHash} from 'node:crypto'
import {once} from 'node:events'
import {createInterface} from 'node:readline'
import {fileURLToPath} from 'node:url'
const path=fileURLToPath(new URL('../../clients/dot_voice_relay.mjs',import.meta.url))
const digest=data=>createHash('sha256').update(data).digest('hex')
const frame=(seq,data)=>JSON.stringify({seq,data,sha256:digest(data)})+'\n'
const read=stream=>createInterface({input:stream})[Symbol.asyncIterator]()
const next=async reader=>{
  const r=await reader.next()
  assert.equal(r.done,false)
  return r.value
}
async function setup(t) {
  const end=Math.floor(Date.now()/1000)+200
  const proc=spawn(process.execPath,[path,'8',end,end],{stdio:Array(6).fill('pipe'),env:{}})
  t.after(()=>{if(proc.exitCode===null)proc.kill()})
  const exit=once(proc,'exit')
  const inner=read(proc.stdio[4]),outer=read(proc.stdout)
  assert.equal((await once(proc.stdio[5],'data'))[0].toString(),'A')
  let seq=0
  return {end,inner,exit,proc,
    async offer(data) {
      const request=JSON.parse(await next(inner))
      assert.equal(request.sha256,digest(request.data))
      proc.stdio[3].write(frame(request.seq,data))
      return request.data
    },
    async poll(reply) {
      proc.stdin.write(frame(++seq,reply?JSON.stringify(reply)+'\n':''))
      const line=JSON.parse(await next(outer))
      assert.deepEqual(line,{seq,data:line.data,sha256:digest(line.data)})
      return line.data?JSON.parse(line.data):null
    },
    async close() {
      proc.stdin.write('!\n')
      assert.deepEqual(await exit,[0,null])
    }}
}
const id='a'.repeat(64)
const command=(id,command)=>JSON.stringify({id,command})+'\n'
const page=(part,end)=>({part,parts:2,byte_offset:0,window:8,part_start_ms:part*1000,
    part_end_ms:(part+1)*1000,part_complete:true,part_sha256:id,lease_expires:end})
test('reject a premature report before it reaches the hosted terminal',{timeout:8000},async t=>{
  const r=await setup(t)
  await r.offer(command(1,['next',0,0]))
  assert.deepEqual(await r.poll(),{id:1,command:['next',0,0]})
  const answer=r.poll({id:1,reply:page(0,r.end)})
  const body=await r.offer(command(2,['result',0,id]))
  assert.equal(JSON.parse(body).id,1)
  assert.equal(await next(r.inner),'!')
  const failure=await answer||await r.poll()
  assert.equal(failure.op,'failed')
  assert.equal(failure.code,'receipt')
  assert.equal(failure.accepted_parts,0)
  await r.close()
})
test('one outer request at a time, strip unknown fields, cancel while check outstanding',{timeout:8000},async t=>{
  const r=await setup(t)
  await r.offer(command(1,['next',0,0]))
  assert.equal((await r.poll()).id,1)
  const answer=r.poll({id:1,reply:{...page(0,r.end),extra:'ignored'}})
  const body=await r.offer(command(2,['check',0,id])+command(3,['next',1,0]))
  assert.ok(!body.includes('ignored'))
  assert.deepEqual(await answer,{id:2,command:['check',0,id]})
  assert.equal(await r.poll(),null)
  const closing=r.close()
  const ping=JSON.parse(await next(r.inner))
  r.proc.stdio[3].write(frame(ping.seq,''))
  assert.equal(await next(r.inner),'!')
  await closing
})
