// Synthetic provider only. Never execute a command, open a terminal or read media.
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {bindVoiceTerminal} from '../../clients/dot_voice_terminal.mjs'

const host='fixture-cloud'
const bundle='/private/approved/service',python='/private/approved/venv/bin/python'
const manifest='a'.repeat(64),supervisorSha='b'.repeat(64),pythonSha='c'.repeat(64)
const nonces=['1'.repeat(32),'2'.repeat(32)]
const line=o=>JSON.stringify(o)+'\n'
const refused=fn=>assert.rejects(async()=>fn())
const launch=(index,nonce,language=index?'he':'en')=>{
  const now=Math.floor(Date.now()/1000)
  return {op:'launch',mode:index?'relay-v1':'public-v1',nonce,lease_expires:now+240,
    deadline:now+600,width:8,language}
}
const data=(session_id,chars)=>({op:'exchange',session_id,chars})
function trial() {
  const commands=[],writes=[]
  const options={host,python,bundle,manifest,supervisorSha,pythonSha,
    currentHost:()=>mock.host,
    async exec_command(args) {
      commands.push({...args})
      if(commands.length===1) return mock.pins
      const index=commands.length-2
      return {session_id:mock.sessions[index],output:'',...mock.launch}
    },
    async write_stdin(args) {
      writes.push({...args})
      if(mock.pending)await mock.pending
      if(args.chars==='!\n') {
        const index=mock.sessions.indexOf(args.session_id)
        const reply={state:'closed',nonce:nonces[index],node:0,worker:0,...(index?{peer:0}:{}),...mock.status}
        return {exit_code:0,output:line(reply),...mock.exit}
      }
      return {session_id:args.session_id,output:'',...mock.response}
    }}
  const mock={host,options,commands,writes,sessions:[41,42],pins:{exit_code:0,output:nonces.join('\n')+'\n'},
    attest:()=>bindVoiceTerminal(options)()}
  return mock
}
async function opened() {
  const f=trial(),t=await f.attest()
  const initial=launch(0,t.nonce())
  await t.launch(initial)
  return {f,t,initial}
}

test('two distinct sealed sessions use exact pinned binaries and bounded physical writes',async()=>{
  const f=trial(),t=await f.attest()
  assert.equal(t.verified,true)
  assert.equal(t.manifest,manifest)
  assert.equal(f.commands.length,1)
  for(const s of [python,bundle,supervisorSha,pythonSha,manifest,bundle+'/manifest.json'])assert.ok(f.commands[0].cmd.includes(s))
  const check=f.commands[0].cmd.split(' && ')[0]
  assert.ok(check.includes('/usr/bin/sha256sum --check --status -'))
  assert.equal(f.commands[0].login,false)
  for(const i of [0,1]) {
    const nonce=t.nonce()
    assert.equal(nonce,nonces[i])
    const args=launch(i,nonce)
    const first=await t.launch(args)
    assert.equal(first.session_id,f.sessions[i])
    const op=f.commands[i+1]
    assert.equal(op.tty,true)
    assert.equal(op.login,false)
    assert.equal(op.workdir,bundle)
    assert.ok(op.cmd.startsWith(check+' && exec /usr/bin/env -i '))
    assert.equal(op.yield_time_ms,1500)
    for(const s of [python,bundle+'/dot_voice_service.py','-I','-B','env -i','UCX_VFS_ENABLE=n',
      manifest,args.mode,args.language,nonce,String(args.lease_expires),String(args.deadline)])
      assert.ok(op.cmd.includes(s),s)
    assert.doesNotMatch(op.cmd,/executor_token|event_ref|account_ref|message_id|chat_jid/)
    for(const chars of ['','?\n','x'.repeat(32767)+'\n','!\n']){
      const reply=await t.exchange(data(first.session_id,chars))
      const last=f.writes.at(-1)
      assert.equal(last.session_id,first.session_id)
      assert.equal(last.chars,chars)
      if(chars==='!\n')assert.equal(reply.exit_code,0)
      else assert.equal(reply.session_id,first.session_id)
    }
  }
  await refused(()=>t.exchange(data(42,'!\n')))
  await refused(()=>t.nonce())
  assert.equal(f.writes.length,8)
  assert.equal(f.commands.length,3)
})

test('malformed pins, paths or an unverified provider cannot dispatch an executable',async()=>{
  for(const patch of [
    {manifest:manifest.slice(1)},{supervisorSha:supervisorSha.toUpperCase()},{pythonSha:'z'.repeat(64)},
    {currentHost:()=>undefined},{currentHost:async()=>host},{currentHost:()=>host+'-other'},
    ...['','relative','/','/a//b','/a/../b','/a/./b','/a/','/a b','/a;b','/a\nb','/a$HOME','/a*']
      .flatMap(p=>[{bundle:p},{python:p}])
  ]){
    const f=trial()
    Object.assign(f.options,patch)
    await refused(f.attest)
    assert.equal(f.commands.length,0)
  }
})

test('pin-check response needs two clean, distinct nonces and confirmed exit',async()=>{
  for(const patch of [{exit_code:1},{exit_code:undefined},{session_id:4},{truncated:true},{isError:true},
    ...['',nonces[0]+'\n',nonces[0]+'\n'+nonces[0]+'\n',nonces.join('\n'),
      nonces.join('\n')+'\nextra\n','X'.repeat(32)+'\n'+nonces[1]+'\n'].map(output=>({output}))]){
    const f=trial()
    Object.assign(f.pins,patch)
    await refused(f.attest)
    assert.equal(f.commands.length,1)
  }
})

test('a changed host or invalid launch arguments cannot select private mode or inject shell input',async()=>{
  for(const patch of [{mode:'relay-v1'},{mode:'public-v1; false'},{language:'he'},
    {nonce:'3'.repeat(32)},{width:9},{width:'8'},{deadline:0},{lease_expires:0},
    {executor_token:'synthetic'},{op:'wrong'}]){
    const f=trial(),t=await f.attest()
    await refused(()=>t.launch({...launch(0,t.nonce()),...patch}))
    assert.equal(f.commands.length,1)
  }
  const f=trial(),t=await f.attest()
  f.host='foreign'
  await refused(()=>t.launch(launch(0,t.nonce())))
  assert.equal(f.commands.length,1)
})

test('sessions must have positive distinct ids',async()=>{
  for(const session_id of [0,-1,null,undefined,'41',3.2]){
    const f=trial(),t=await f.attest()
    f.sessions[0]=session_id
    await refused(()=>t.launch(launch(0,t.nonce())))
    assert.equal(f.writes.length,0)
  }
  const {f,t}=await opened()
  await t.exchange(data(41,'!\n'))
  f.sessions[1]=41
  await refused(()=>t.launch(launch(1,t.nonce())))
  assert.equal(f.writes.length,1)
})

test('reject malformed or foreign terminal writes before calling the provider',async()=>{
  for(const request of [data(42,'P\n'),data(41,'P'),data(41,'P\nP\n'),data(41,'é\n'),
    data(41,'x'.repeat(32768)+'\n'),data(41,'P\r\n'),{...data(41,'P\n'),cmd:'other'}]){
    const {f,t}=await opened()
    await refused(()=>t.exchange(request))
    assert.equal(f.writes.length,0)
  }
  const {f,t}=await opened()
  f.host='foreign'
  await refused(()=>t.exchange(data(41,'P\n')))
  assert.equal(f.writes.length,0)
})

test('the caller cannot relaunch, overlap writes or queue stop behind an unsettled exchange',async()=>{
  const {f,t,initial}=await opened()
  await refused(()=>t.launch(initial))
  assert.equal(f.commands.length,2)
  const second=await opened()
  let settle
  second.f.pending=new Promise(ok=>{settle=ok})
  const pending=second.t.exchange(data(41,'P\n'))
  try {
    await refused(()=>second.t.exchange(data(41,'!\n')))
    assert.equal(second.f.writes.length,1)
  } finally {
    settle()
    await pending
  }
  await second.t.exchange(data(41,'!\n'))
  await refused(()=>second.t.exchange(data(41,'!\n')))
  assert.equal(second.f.writes.length,2)
})

test('bad public closure never authorizes the private session',async()=>{
  for(const patch of [{status:{nonce:nonces[1]}},{status:{node:2}},{status:{worker:2}},
    {exit:{session_id:41}},{exit:{exit_code:1}},{exit:{output:'{}\n'}},{exit:{truncated:true}}]){
    const {f,t}=await opened()
    Object.assign(f,patch)
    try { await t.exchange(data(41,'!\n')) } catch {}
    await refused(()=>t.launch(launch(1,t.nonce())))
    assert.equal(f.commands.length,2)
    assert.equal(f.writes.length,1)
  }
})

test('strict base64 decoder preserves exact bytes and rejects ambiguous encodings',async()=>{
  const t=await trial().attest()
  for(const n of [1,2,3,4,17,196608]){
    const raw=Buffer.alloc(n,251)
    assert.deepEqual(Buffer.from(await t.unbase64(raw.toString('base64'))),raw)
  }
  for(const value of ['','A'.repeat(262148),'!===','AA=A','AA','A===','A A=','AA==\n','AB==','AAF=','-_==',123])
    await refused(()=>t.unbase64(value))
})

test('a failed provider exchange is never resubmitted and permits only the original stop',async()=>{
  for(const response of [{session_id:42},{exit_code:1},{truncated:true},{isError:true},{output:null}]){
    const {f,t}=await opened()
    f.response=response
    await refused(()=>t.exchange(data(41,'P\n')))
    await refused(()=>t.exchange(data(41,'P\n')))
    await t.exchange(data(41,'!\n'))
    assert.deepEqual(f.writes.map(r=>r.chars),['P\n','!\n'])
    await refused(()=>t.launch(launch(1,t.nonce())))
  }
})

test('private closure must attest the separate peer with the private nonce',async()=>{
  for(const status of [{peer:1},{peer:undefined},{nonce:nonces[0]},{extra:true}]){
    const {f,t}=await opened()
    await t.exchange(data(41,'!\n'))
    await t.launch(launch(1,t.nonce(),'auto'))
    f.status=status
    await refused(()=>t.exchange(data(42,'!\n')))
    await refused(()=>t.exchange(data(42,'!\n')))
    assert.equal(f.writes.length,2)
  }
})

test('attestation and each nonce are single use',async()=>{
  const f=trial()
  const attest=bindVoiceTerminal(f.options)
  const t=await attest()
  await refused(attest)
  assert.equal(t.nonce(),nonces[0])
  await refused(()=>t.nonce())
  assert.equal(f.commands.length,1)
})
