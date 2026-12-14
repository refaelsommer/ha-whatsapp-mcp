// One retained cell, one attested raw terminal. Trusted request/finish own
// authorization and sanitized errors. Only the pump can touch the terminal.
export async function runVoiceCourier({exchange,terminate,hash,request,finish,live,signal,
  timeoutMs=25000,cleanupMs=30000}) {
  const wire=32768, small=15000, large=32000, limit=524288, capacity=16
  const ascii=s=>typeof s==='string' && !/[^ -~\n]/.test(s)
  const fault=(substage='pty_frame',code='transport')=>Object.assign(Error(code),{code,substage})
  const check=ok=>{if (!ok) throw fault()}
  let seq=0,id=0,tail='',out='',pending=0,quiet=0,stopped=false
  let reject,wake,watch,timer,physical,primary,terminal,last=0
  const end=Date.now()+3600000
  const stop=new Promise((_,fail)=>{reject=fail})
  function fail(error) {
    if (!stopped) { stopped=true; reject(error); wake?.() }
  }
  const abort=()=>fail(fault('cancelled','cancelled'))
  function guard(afterExit=false) {
    if ((!afterExit && stopped) || signal?.aborted) throw fault('cancelled','cancelled')
    try { if (Date.now()<end && live()===true) return } catch {}
    throw fault('lease_deadline','lease_deadline')
  }
  function monitor() {
    try { guard(); watch=setTimeout(monitor,100) } catch (e) { fail(e) }
  }
  async function digest(data) {
    try {
      const hex=await hash(Uint8Array.from(data,c=>c.charCodeAt(0)))
      if (typeof hex==='string' && /^[a-f0-9]{64}$/.test(hex)) return hex
    } catch {}
    throw fault('pty_digest')
  }
  function parse(line) {
    try { return JSON.parse(line) } catch { throw fault() }
  }
  async function frame(data) {
    timer=setTimeout(()=>fail(fault('pty_timeout')),timeoutMs)
    let line=JSON.stringify({seq:++seq,data,sha256:await digest(data)})+'\n', raw=''
    check(line.length<=wire)
    do {
      guard()
      let piece
      physical=Promise.resolve().then(()=>{guard();return exchange(line)})
      try { piece=await physical } catch { throw fault('pty_provider') }
      finally { last=seq; physical=undefined }
      guard()
      check(ascii(piece) && raw.length+piece.length<=wire)
      raw+=piece
      line='?\n'
      if (!piece) await sleep(40)
    } while (!raw.includes('\n'))
    check(raw.indexOf('\n')===raw.length-1)
    const r=parse(raw)
    check(r && Object.keys(r).length===3 && r.seq===seq && ascii(r.data) && r.data.length<=small)
    if (r.sha256!==await digest(r.data)) throw fault('pty_digest')
    clearTimeout(timer)
    return r.data
  }
  function sleep(ms) {
    return new Promise(resolve=>{
      const t=setTimeout(()=>wake(),ms)
      wake=()=>{clearTimeout(t);wake=undefined;resolve()}
    })
  }
  async function respond(m,task) {
    if (task?.quiet===true) quiet=Date.now()+20000
    const reply=await task
    guard()
    let line
    try { line=JSON.stringify({id:m.id,reply})+'\n' } catch { throw fault() }
    check(reply && typeof reply==='object' && !Array.isArray(reply) &&
      ascii(line) && out.length+line.length<=limit)
    out+=line
    quiet=0
    wake?.()
  }
  async function pump() {
    for (;;) {
      guard()
      let data=out.slice(0,Math.min(large,out.indexOf('\n')+1))
      if (data.length>small && JSON.stringify(data).length>=32500) data=data.slice(0,small)
      const piece=await frame(data)
      guard()
      out=out.slice(data.length)
      if (data.endsWith('\n')) pending--
      tail+=piece
      check(tail.length<=limit)
      for (let i;(i=tail.indexOf('\n'))>=0;) {
        const m=parse(tail.slice(0,i))
        tail=tail.slice(i+1)
        guard()
        check(m && typeof m==='object')
        if (m.op==='done' || m.op==='failed') {
          const keys=Object.keys(m)
          check(!pending && !out && !tail && (m.op==='done'
            ? keys.length===2 && 'outcome' in m
            : typeof m.code==='string' && keys.every(k=>
              ['op','code','substage','accepted_parts','partial','stopped'].includes(k))))
          return m
        }
        check(Object.keys(m).length===2 && Array.isArray(m.command) && m.id===++id && ++pending<=capacity)
        respond(m,request(m.id,m.command)).catch(fail)
      }
      if (!out && !tail && quiet>Date.now()) await sleep(quiet-Date.now())
      else if (!out && !piece) await sleep(40)
    }
  }
  try {
    check([timeoutMs,cleanupMs].every(n=>Number.isSafeInteger(n)&&n>0&&n<=60000))
    guard()
    signal?.addEventListener('abort',abort,{once:true})
    monitor()
    terminal=await Promise.race([pump(),stop])
  } catch (e) {
    primary=e
    throw e
  } finally {
    stopped=true
    signal?.removeEventListener('abort',abort)
    clearTimeout(watch)
    clearTimeout(timer)
    wake?.()
    out=tail=''
    // Logical timeout never frees the single writer. Even after a cleanup
    // timeout the sole stop remains chained to actual exchange settlement.
    const timeout=Symbol()
    let cleanup
    try {
      const exit=await Promise.race([
        Promise.resolve(physical).catch(()=>{}).then(()=>terminate()),
        new Promise((_,no)=>{cleanup=setTimeout(()=>no(timeout),cleanupMs)})
      ])
      if (exit===false) throw fault('pty_cleanup_provider')
    } catch (cause) {
      const stage=cause===timeout?'pty_cleanup_timeout':'pty_cleanup_provider'
      throw Object.assign(fault(primary?.substage||stage,'cleanup'),{cleanup_substage:stage,
        primary_code:primary?.code,cleanup_confirmed:false,exchange_settled:!physical,last_settled_seq:last})
    } finally { clearTimeout(cleanup) }
    if (primary) Object.assign(primary,{cleanup_confirmed:true,exchange_settled:true,last_settled_seq:last})
  }
  // Cleanup may outlast consent or the lease. Consume authority and expose
  // success or verified partial text only after exit and a final live check.
  try {
    guard(true)
    return await finish(terminal)
  } catch (e) {
    throw Object.assign(e,{cleanup_confirmed:true,exchange_settled:true,last_settled_seq:last})
  }
}
