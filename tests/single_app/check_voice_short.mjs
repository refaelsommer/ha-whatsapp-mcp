// Spawn the real one-page caller. Only service frames and scoped replies are
// simulated. No speech engine, private data, connector, or credentials.
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {spawn} from 'node:child_process'
import {once} from 'node:events'
import {createInterface} from 'node:readline'
import {createHash} from 'node:crypto'
import {readFileSync} from 'node:fs'
import {fileURLToPath} from 'node:url'

const entry=fileURLToPath(new URL('../../clients/dot_voice_short.mjs',import.meta.url))
const sample=readFileSync(new URL('../../whatsapp_mcp/audio_check_wide.ogg',import.meta.url))
const short=sample.subarray(0,13978) // Only tests framing and integrity.
const hash=data=>createHash('sha256').update(data).digest('hex')
const manifest='b'.repeat(64)
const encode=data=>JSON.stringify(data).replace(/[^ -~]/g,c=>
  '\\u'+c.charCodeAt(0).toString(16).padStart(4,'0'))+'\n'
const text='בדיקת תמלול'
function page(bytes,byte_offset,end) {
  const chunk=bytes.subarray(byte_offset,byte_offset+196608)
  const next=byte_offset+chunk.length, complete=next===bytes.length
  return {part:0,parts:1,part_bytes:bytes.length,byte_count:chunk.length,byte_offset,
    part_complete:complete,part_sha256:hash(bytes),chunk_sha256:hash(chunk),mime_type:'audio/ogg',
    part_start_ms:0,part_end_ms:end,audio_base64:chunk.toString('base64'),
    ...(!complete?{next_byte_offset:next}:{})}
}

async function trial(fault='',bytes=short) {
  const digest=hash(bytes),identity={part:0,part_sha256:digest}
  let fragments=''
  const expiry=Math.floor(Date.now()/1000)+({expired:-1,reserve:65}[fault]??240)
  const child=spawn(process.execPath,['--disallow-code-generation-from-strings',entry,
    manifest,String(expiry),'he'],{env:{LANG:'C.UTF-8'},timeout:6000})
  const closed=once(child,'close'), events=[], launched=[], stopped=[]
  let active,seq=0,id=0,result,stderr='',frames=0
  child.stderr.on('data',chunk=>{stderr+=chunk})
  const receipt={...identity,state:'reported',stage:'recognition',completed:1,gaps:0,
    progress_percent:100,lease_expires:expiry}
  const replies=[{...page(bytes,0,11000),window:8,lease_expires:expiry},
    {...identity,state:'authorized'},{...identity,state:'authorized'},receipt]
  const commands=[['next',0,0],['check',0,digest],['check',0,digest],['result',0,digest]]
  const outcome={parts:1,completed:1,gaps:0,last_part:0,last_part_sha256:digest,
    lease_expires:expiry,results:[{part:0,start_ms:0,end_ms:11000,text}]}
  if(fault==='oversized')outcome.results[0].text='x'.repeat(14950)
  const respond=obj=>child.stdin.write(encode(obj))
  try {
    for await (const raw of createInterface({input:child.stdout})) {
      const msg=JSON.parse(raw)
      assert.equal(result,undefined)
      if(msg.op==='fixture') {
        assert.deepEqual(msg,{op:'fixture',page:events.length})
        events.push('fixture')
        const p=page(sample,msg.page*196608,35048)
        if(fault==='fixture')p.chunk_sha256=manifest
        respond(p)
      } else if(msg.op==='launch') {
        const first=launched.length===0
        assert.equal(active,undefined)
        assert.match(msg.nonce,/^[a-f0-9]{32}$/)
        assert.deepEqual(msg,{op:'launch',mode:first?'public-v1':'relay-v1',nonce:msg.nonce,
          width:8,language:first?'en':'he',lease_expires:expiry,deadline:expiry})
        assert.ok(!launched.includes(msg.nonce))
        launched.push(msg.nonce)
        const {op,...ready}=msg
        active={session_id:launched.length,nonce:msg.nonce,first}
        respond({session_id:active.session_id,output:encode({...ready,manifest,state:'ready'})})
      } else if(msg.op==='exchange') {
        const {nonce,session_id,first}=active
        assert.equal(msg.session_id,session_id)
        const reply=obj=>respond({session_id,output:encode(obj)})
        if(msg.chars==='!\n') {
          stopped.push(nonce)
          active=undefined
          respond({exit_code:0,output:encode({state:'closed',nonce,node:0,worker:0,
            ...(first?{}:{peer:fault==='unconfirmed'?1:0})})})
        } else if(first && msg.chars==='P\n') {
          assert.equal(frames,10)
          reply({state:'public_result',reads:2,checks:2,reports:1,
            phrase_sha256:hash('the green bus arrived at seven oclock')})
        } else if(first) {
          const [,index,offset,body]=/^([01]):(\d+):([a-zA-Z0-9+/=]+)\n$/.exec(msg.chars)
          assert.equal(hash(body),hash(page(sample,Number(index)*196608,35048)
            .audio_base64.slice(+offset,+offset+32000)))
          reply({page:+index,received:+offset+body.length,complete:++frames===10})
        } else {
          const frame=JSON.parse(msg.chars)
          assert.equal(frame.seq,++seq)
          assert.equal(frame.sha256,hash(frame.data))
          if(frame.data) {
            fragments+=frame.data
            if (!fragments.endsWith('\n')) {
              reply({data:'',seq,sha256:hash('')})
              continue
            }
            const sent=JSON.parse(fragments)
            fragments=''
            assert.equal(sent.id,++id)
            assert.deepEqual(sent.reply,replies[id-1])
          }
          const data=seq>1&&!frame.data?'':encode(id===4?{op:'done',outcome}:
            {id:id+1,command:commands[id]})
          reply({data,seq,sha256:hash(data)})
        }
      } else if(msg.op==='done') {
        assert.equal(active,undefined)
        assert.equal(stopped.length,2)
        result=msg
      } else {
        assert.equal(active?.first,false)
        assert.equal(stopped.length,1)
        const op=['read','verify','verify','recognized'][id]
        assert.deepEqual(msg,op==='read'?{op}:{op,part_sha256:digest})
        events.push(op)
        const r={...replies[id]}
        if(id===0 && fault==='multipart')Object.assign(r,{parts:2,next_part:1})
        if(id===0 && fault==='damaged')r.audio_base64='A'+r.audio_base64.slice(1)
        if(id===0 && fault==='stale')r.lease_expires=expiry-240
        if(id===1 && fault==='extra')r.unknown_field=true
        if(id===2 && fault==='revoked')r.state='denied'
        if(id===3 && fault==='receipt')r.part_sha256=manifest
        respond(r)
      }
    }
    const [code,signal]=await closed
    assert.equal(signal,null)
    assert.equal(stderr.includes(text),false)
    assert.deepEqual(stopped,launched)
    if(!fault) {
      assert.equal(code,0)
      assert.deepEqual(result,{op:'done',text,part_sha256:digest})
    } else {
      assert.notEqual(code,0)
      assert.equal(result,undefined)
    }
    return events
  } finally {
    if(child.exitCode===null) child.kill()
    await closed
  }
}

const steps=['fixture','fixture','read','verify','verify','recognized']
test('one short note releases Hebrew text only after two clean exits',async()=>{
  assert.deepEqual(await trial(),steps)
})
for(const [fault,max] of Object.entries({expired:0,fixture:1,multipart:3,damaged:3,
  reserve:2,stale:3,extra:4,revoked:5,receipt:6,unconfirmed:6,oversized:6})){
  test('short caller stops on '+fault+' without replay or text',async()=>{
    assert.deepEqual(await trial(fault),steps.slice(0,max))
  })
}

for (const count of [38000,196608]) {
  test('one complete page across multiple terminal frames at '+count+' bytes',async()=>{
    assert.deepEqual(await trial('',sample.subarray(0,count)),steps)
  })
}
