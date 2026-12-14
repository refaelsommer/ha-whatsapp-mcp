// No live provider, recordings or credentials. Emulate the fixed Node
// protocol independently of the production frame encoder and digest.
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {setTimeout as sleep} from 'node:timers/promises'
import {runVoiceCourier} from '../../clients/dot_voice_courier.mjs'

const hash = bytes => createHash('sha256').update(bytes).digest('hex')
const line = value => JSON.stringify(value).replace(/[^ -~]/g,
  c => '\\u'+c.charCodeAt(0).toString(16).padStart(4,'0'))+'\n'
const packet = (seq,data) => line({seq,data,sha256:hash(data)})
const next = (id, part=0) => line({id,command:['next',part,0]})
const done = line({op:'done',outcome:'ok'})
function deferred() {
  let resolve
  const promise=new Promise(r=>{resolve=r})
  return {promise,resolve}
}

function fixture(options) {
  const stats={active:0,peak:0,stops:0,writes:0,calls:[],finishes:0,events:[]}
  const run=()=>runVoiceCourier({
    hash,live:()=>true,timeoutMs:500,cleanupMs:500,...options,
    async exchange(raw) {
      stats.writes++
      stats.peak=Math.max(stats.peak,++stats.active)
      try { return await options.exchange(raw) }
      finally { stats.active--; stats.events.push('settled') }
    },
    async terminate() {
      stats.stops++
      stats.events.push('stop')
      return options.terminate?.()
    },
    request(id,command) {
      stats.calls.push([id,command])
      return options.request(id,command)
    },
    finish(message) {
      stats.finishes++
      if(options.finish) return options.finish(message)
      assert.equal(message.op,'done')
      return message.outcome
    }
  })
  function check() {
    assert.equal(stats.active,0)
    assert.equal(stats.stops,1)
    assert.ok(stats.peak<=1)
    assert.equal(stats.events.at(-1),'stop')
  }
  return {run,stats,check}
}

test('wide page and escaped output preserve bytes across physical drains and logical fragments',
  {timeout:5000},async()=>{
    let tail='',drains=0,sequence=0,written='',remaining=next(1)
    const text='שלום'.repeat(1500)
    const page={audio_base64:'a'.repeat(262144)}
    const f=fixture({
      request:async()=>page,
      exchange(raw){
        if(tail) {
          assert.equal(raw,'?\n')
          drains++
          const piece=tail
          tail=''
          return piece
        }
        assert.ok(raw.length<=32768 && raw.endsWith('\n'))
        const {seq,data,sha256}=JSON.parse(raw)
        assert.equal(seq,++sequence)
        assert.equal(hash(data),sha256)
        assert.ok(data.length<=32000)
        written+=data
        if(data.endsWith('\n')) remaining=line({op:'done',outcome:text})
        const response=packet(seq,remaining.slice(0,14999))
        remaining=remaining.slice(14999)
        tail=response.slice(13)
        return response.slice(0,13)
      }
    })
    assert.equal(await f.run(),text)
    assert.equal(written,line({id:1,reply:page}))
    assert.equal(drains,sequence)
    assert.ok(sequence>=10)
    assert.equal(remaining,'')
    assert.equal(f.stats.finishes,1)
    assert.deepEqual(f.stats.calls,[[1,['next',0,0]]])
    f.check()
  })

test('a held later page does not block a verification for the earlier part',
  {timeout:3000},async()=>{
    const pending=deferred(),verify=['check',0,'a'.repeat(64)], replies=[]
    const f=fixture({
      request(id) {
        if(id===2) return pending.promise
        return Promise.resolve({state:id===1?'ready':'authorized'})
      },
      exchange(raw) {
        const {seq,data}=JSON.parse(raw)
        if(seq===1) return packet(seq,next(1))
        if(!data) return packet(seq,'')
        const reply=JSON.parse(data)
        replies.push(reply.id)
        if(reply.id===1) return packet(seq,next(2,1)+line({id:3,command:verify}))
        if(reply.id===3) {
          pending.resolve({state:'ready'})
          return packet(seq,'')
        }
        return packet(seq,done)
      }
    })
    assert.equal(await f.run(),'ok')
    assert.deepEqual(replies,[1,3,2])
    assert.deepEqual(f.stats.calls,[[1,['next',0,0]],[2,['next',1,0]],[3,verify]])
    f.check()
  })

test('corrupt, oversized or malformed packets never dispatch or finish',async()=>{
  for(const bad of [packet(2,next(1)),packet(1,next(1)).replace('next','edit'),
    packet(1,'X'.repeat(15001)),packet(1,'no-json\n'),
    packet(1,line({id:1,command:'next'})),packet(1,line({op:'done',outcome:{},extra:true})),
    packet(1,'x')+packet(2,'x'),
    'x'.repeat(32769),'non-ascii א\n','private-payload\n',packet(1,next(2))]){
    const f=fixture({exchange:()=>bad})
    await assert.rejects(f.run(),e=>e.code==='transport' && !String(e).includes('private-payload'))
    assert.deepEqual([f.stats.writes,f.stats.calls.length,f.stats.finishes],[1,0,0])
    f.check()
  }
})

test('an already issued command id cannot invoke twice',async()=>{
  const f=fixture({exchange:raw=>packet(JSON.parse(raw).seq,next(1)),request:async()=>({})})
  await assert.rejects(f.run())
  assert.equal(f.stats.calls.length,1)
  assert.equal(f.stats.finishes,0)
  f.check()
})

for(const mode of ['timeout','cancel','expire']){
  test(mode+' during an active exchange waits for settlement and discards late bytes',async()=>{
    const controller=new AbortController()
    let valid=true
    const f=fixture({
      timeoutMs:mode==='timeout'?20:500,signal:controller.signal,live:()=>valid,
      async exchange(){
        if(mode==='cancel') controller.abort()
        if(mode==='expire') valid=false
        await sleep(60)
        return packet(1,next(1))
      }
    })
    await assert.rejects(f.run(),mode==='timeout'?{code:'transport',substage:'pty_timeout'}:
      {code:mode==='cancel'?'cancelled':'lease_deadline'})
    assert.deepEqual(f.stats.events,['settled','stop'])
    assert.deepEqual(f.stats.calls,[])
    f.check()
  })
}

test('a stuck exchange cannot overlap a stop even after the cleanup deadline', {timeout:2000},async()=>{
  const held=deferred(),reaped=deferred()
  const f=fixture({timeoutMs:20,cleanupMs:30,exchange:()=>held.promise,terminate:()=>reaped.resolve()})
  await assert.rejects(f.run(),{code:'cleanup',cleanup_substage:'pty_cleanup_timeout',
    cleanup_confirmed:false,exchange_settled:false})
  assert.equal(f.stats.stops,0)
  held.resolve(packet(1,done))
  await reaped.promise
  await sleep(0)
  assert.deepEqual(f.stats.events,['settled','stop'])
  assert.equal(f.stats.finishes,0)
  f.check()
})

test('abort with pending RPC reaps the child once and discards late reply', {timeout:2000},async()=>{
  const held=deferred(),controller=new AbortController(),sent=[]
  const f=fixture({
    signal:controller.signal,
    exchange(raw){
      const {seq,data}=JSON.parse(raw)
      if(data) sent.push(data)
      return packet(seq,seq===1?next(1):'')
    },
    request(){
      setTimeout(()=>controller.abort(),10)
      held.promise.quiet=true
      return held.promise
    }
  })
  await assert.rejects(f.run(),{code:'cancelled'})
  held.resolve({state:'private-late-result'})
  await sleep(30)
  assert.equal(f.stats.calls.length,1)
  assert.equal(f.stats.writes,1)
  assert.equal(f.stats.finishes,0)
  assert.deepEqual(sent,[])
  f.check()
})

test('failure to prove child exit suppresses an otherwise successful result',async()=>{
  const f=fixture({exchange:()=>packet(1,done),terminate(){throw Error('private-child')}})
  await assert.rejects(f.run(),e=>e.code==='cleanup' &&
    e.cleanup_confirmed===false && e.cleanup_substage==='pty_cleanup_provider' &&
    !String(e).includes('private-child'))
  f.check()
})

test('an early terminal cannot overtake a pending service reply', {timeout:2000},async()=>{
  const f=fixture({
    exchange:raw=>packet(JSON.parse(raw).seq, next(1)+done),
    request:()=>new Promise(()=>{})
  })
  await assert.rejects(f.run())
  assert.equal(f.stats.finishes,0)
  assert.equal(f.stats.writes,1)
  f.check()
})

test('an in-flight digest cannot dispatch a command after revocation',async()=>{
  let valid=true
  const f=fixture({
    live:()=>valid,
    exchange:()=>packet(1,next(1)),
    hash:async bytes=>{
      if(bytes.length>0) valid=false
      return hash(bytes)
    }
  })
  await assert.rejects(f.run(),{code:'lease_deadline'})
  assert.deepEqual(f.stats.calls,[])
  f.check()
})

test('a failed terminal is validated once and never returned as successful',async()=>{
  const sentinel=Object.assign(new Error('failure'),{code:'recognition'})
  const f=fixture({
    exchange:()=>packet(1,line({op:'failed',code:'recognition'})),
    finish(message){assert.equal(message.op,'failed');throw sentinel}
  })
  await assert.rejects(f.run(),{code:'recognition'})
  assert.equal(f.stats.finishes,1)
  f.check()
})

test('simultaneous replies stay separate on the single-line Node receiver', async()=>{
  const received=[]
  const f=fixture({
    request:async id=>({state:'ok',snapshot:id===2?'x'.repeat(48000):'yes'}),
    exchange(raw){
      const {seq,data}=JSON.parse(raw)
      if(seq===1) return packet(seq,next(1)+next(2,1)+next(3,2))
      if(seq>12) throw Error('missing reply')
      if(data){
        // dot_voice_node.accept requires any newline to be the last character.
        assert.ok(!data.includes('\n') || data.indexOf('\n')===data.length-1)
        received.push(data)
      }
      const completed=received.filter(piece=>piece.endsWith('\n')).length
      return packet(seq,completed===3?done:'')
    }
  })
  assert.equal(await f.run(),'ok')
  assert.deepEqual(received.join('').trim().split('\n').map(row=>JSON.parse(row).id),[1,2,3])
  assert.equal(f.stats.finishes,1)
  f.check()
})

test('a trusted finish consumes the live authority exactly once',async()=>{
  let valid=true
  const f=fixture({
    live:()=>valid,
    exchange:()=>packet(1,done),
    finish(message){valid=false; return message.outcome}
  })
  assert.equal(await f.run(),'ok')
  assert.equal(valid,false)
  assert.equal(f.stats.finishes,1)
  f.check()
})

for(const mode of ['cancel','revoke','false-exit']){
  test(mode+' while stopping with a terminal suppresses success and partial text', {timeout:2000}, async()=>{
    for (const terminal of [done,line({op:'failed',code:'recognition',partial:{}})]) {
      const controller=new AbortController(),stopping=deferred(),exit=deferred()
      let valid=true
      const f=fixture({
        signal:controller.signal,
        live:()=>valid,
        exchange:()=>packet(1,terminal),
        terminate(){stopping.resolve();return exit.promise}
      })
      const job=f.run()
      await stopping.promise
      assert.equal(f.stats.finishes,0)
      if(mode==='cancel') controller.abort()
      if(mode==='revoke') valid=false
      exit.resolve(mode!=='false-exit')
      await assert.rejects(job,e=>e.code===({cancel:'cancelled',revoke:'lease_deadline','false-exit':'cleanup'})[mode] &&
        e.cleanup_confirmed===(mode!=='false-exit') && e.partial===undefined)
      assert.equal(f.stats.finishes,0)
      f.check()
    }
  })
}
