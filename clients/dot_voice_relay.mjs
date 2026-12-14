// One offline peer per invocation. fd3/4 connect only to the fixed-v1
// controller. stdin/stdout are the supervisor's authenticated terminal.
// No credentials, route, tool name or raw MCP argument objects on either wire.
import {read,write,writeSync,closeSync} from 'node:fs'
import {createHash} from 'node:crypto'
import {voiceAuthority} from './dot_voice_authority.mjs'
import {runVoiceCourier} from './dot_voice_courier.mjs'

const FRAME=32768, MAX_IN=32000, MAX_OUT=15000, LINE=524288
const RESERVE=15000, IDLE=80000, RESPONSE_WAIT=800
const [width,leaseExpires,deadline]=process.argv.slice(2).map(Number)
const hash=data=>createHash('sha256').update(data).digest('hex')
const ascii=value=>JSON.stringify(value).replace(/[^ -~]/g,c=>
  '\\u'+c.charCodeAt(0).toString(16).padStart(4,'0'))+'\n'
const check=value=>{if(!value) throw Error('protocol')}
const cancel=new AbortController()
const current=()=>!cancel.signal.aborted && Date.now()+RESERVE<deadline*1000
const queue=[]
let wake,active,terminal,fragment='',sequence=0
function transfer(op,fd,buffer,offset) {
  return new Promise((ok,no)=>op(fd,buffer,offset,buffer.length-offset,null,
    (error,count)=>error||!count ? no(Error('transport')) : ok(count)))
}
async function send(fd,line) {
  check(/^[ -~]+\n$/.test(line) && line.length<=FRAME)
  const buffer=Buffer.from(line,'ascii')
  for(let pos=0;pos<buffer.length;) pos+=await transfer(write,fd,buffer,pos)
}
function reader(fd) {
  const buffer=Buffer.alloc(FRAME)
  let rest=''
  return async()=>{
    while(!rest.includes('\n')) {
      const data=buffer.toString('latin1',0,await transfer(read,fd,buffer,0))
      check(!/[^ -~\n]/.test(data))
      rest+=data
      check(rest.length<=FRAME || rest.indexOf('\n')>=0)
    }
    const end=rest.indexOf('\n')+1
    check(end>1 && end<=FRAME)
    const line=rest.slice(0,end)
    rest=rest.slice(end)
    return line
  }
}

const inner=reader(3),outer=reader(0)
const exchange=async line=>{await send(4,line);return inner()}
const terminate=async()=>{await send(4,'!\n');return true}
function interrupt() {
  cancel.abort()
  for(const task of queue.splice(0)) task.reject(Error('cancelled'))
  active?.reject(Error('cancelled'))
  active=undefined
  fragment=''
  wake?.()
}
function enqueue(id,command) {
  return new Promise((resolve,reject)=>{
    check(current() && queue.length<16)
    queue.push({id,command,resolve,reject})
    wake?.()
  })
}
// voiceAuthority calls this synchronously once after it validates each
// command. Never let either the controller or the terminal choose a route.
let dispatch,refusal
const authority=voiceAuthority({width,leaseExpires,current,signal:cancel.signal,
  call:()=>{const task=dispatch;dispatch=undefined;return enqueue(task.id,task.command)}})
function request(id,command) {
  dispatch={id,command}
  try {
    const task=authority.request(id,command)
    // A rejected command closes authority synchronously. Preserve the
    // original reason if the courier sees the closed gate before rejection.
    task.catch(error=>{refusal??=error})
    return task
  }
  finally { dispatch=undefined }
}
function publish(value) {
  const line=ascii(value)
  terminal=line.length<=LINE ? line : ascii({op:'failed',code:'transport'})
  wake?.()
}
function accept(data) {
  check(active && !terminal && fragment.length+data.length<=LINE)
  fragment+=data
  if (!fragment.includes('\n')) return
  check(fragment.indexOf('\n')===fragment.length-1)
  const response=JSON.parse(fragment)
  check(response && Object.keys(response).length===2 && response.id===active.id &&
    response.reply && typeof response.reply==='object' && !Array.isArray(response.reply))
  fragment=''
  const task=active
  active=undefined
  task.resolve(response.reply)
}
async function next() {
  if(active) return ''
  if(!terminal && !queue.length) await new Promise(resolve=>{
    const timer=setTimeout(()=>wake(),RESPONSE_WAIT)
    wake=()=>{clearTimeout(timer);wake=undefined;resolve()}
  })
  if(terminal) {
    const piece=terminal.slice(0,MAX_OUT)
    terminal=terminal.slice(piece.length)
    return piece
  }
  if(!queue.length) return ''
  check(authority.live())
  active=queue.shift()
  return ascii({id:active.id,command:active.command})
}

async function run() {
  check(Number.isInteger(deadline) && deadline>=leaseExpires && current())
  check(writeSync(5,'A')===1)
  closeSync(5)
  const idle=setTimeout(()=>process.exit(1),IDLE)
  const job=runVoiceCourier({exchange,terminate,hash,request,signal:cancel.signal,
    live:authority.live,finish:authority.finish}).then(
    outcome=>publish({op:'done',outcome}),
    error=>{
      const reason=error.code==='lease_deadline' && refusal ? refusal : error
      publish({op:'failed',code:reason.code||'transport',accepted_parts:reason.accepted_parts??0,
        partial:reason.partial,stopped:reason.stopped,substage:reason.substage})
    })
  try {
    for(;;) {
      const line=await outer()
      if(line==='!\n') break
      if(line==='?\n') continue
      check(current() && terminal!=='')
      const frame=JSON.parse(line)
      check(frame && Object.keys(frame).length===3 && frame.seq===++sequence &&
        typeof frame.data==='string' && frame.data.length<=MAX_IN &&
        !/[^ -~\n]/.test(frame.data) && hash(frame.data)===frame.sha256)
      idle.refresh()
      if(frame.data) accept(frame.data)
      const data=await next()
      check(current())
      await send(1,ascii({seq:sequence,data,sha256:hash(data)}))
    }
  } finally {
    interrupt()
    await job
    clearTimeout(idle)
  }
}
process.on('uncaughtException',()=>process.exit(1))
process.on('unhandledRejection',()=>process.exit(1))
run().then(()=>process.exit(0),()=>process.exit(1))
