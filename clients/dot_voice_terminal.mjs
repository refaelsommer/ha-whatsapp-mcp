// Production-shaped provider bindings. Only trusted installation metadata may
// enter this constructor. No tool names, accounts or credentials enter the shell.
const requireHost=ok=>{if(!ok)throw Error('voice_terminal')}
const safePath=s=>typeof s==='string' && /^\/[A-Za-z0-9._/-]+$/.test(s) &&
  s.split('/').slice(1).every(part=>part && part!=='.' && part!=='..')
const pin=s=>typeof s==='string' && /^[a-f0-9]{64}$/.test(s)
const valid=r=>r && !r.error && !r.isError && !r.truncated && typeof r.output==='string'
const keys=(o,names)=>Object.keys(o).length===names.length && names.every(k=>Object.hasOwn(o,k))

// The hosted runtime offers typed arrays but may not expose atob or Buffer.
function unbase64(s) {
  requireHost(typeof s==='string' && s.length>0 && s.length<=262144 && s.length%4===0 &&
    /^[a-zA-Z0-9+/]+={0,2}$/.test(s))
  const alphabet='ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/'
  const pad=s.endsWith('==')?2:s.endsWith('=')?1:0
  const bytes=new Uint8Array(s.length*3/4-pad)
  let n=0,bits=0,left=0
  for(let i=0;i<s.length-pad;i++){
    bits=bits<<6|alphabet.indexOf(s[i])
    left+=6
    if(left>=8) {
      left-=8
      bytes[n++]=bits>>>left
    }
  }
  requireHost(n===bytes.length && (bits&((1<<left)-1))===0)
  return bytes
}

export function bindVoiceTerminal({exec_command,write_stdin,currentHost,host,python,bundle,
  manifest,supervisorSha,pythonSha}) {
  requireHost([exec_command,write_stdin,currentHost].every(f=>typeof f==='function') &&
    typeof host==='string' && host.length>0 && safePath(python) && safePath(bundle) &&
    [manifest,supervisorSha,pythonSha].every(pin))
  const script=bundle+'/dot_voice_service.py'
  const verify=`printf '%s  %s\\n' ${pythonSha} ${python} ${supervisorSha} ${script} ${manifest} ${bundle}/manifest.json | /usr/bin/sha256sum --check --status -`
  const random='/usr/bin/od -An -N16 -tx1 /dev/urandom | /usr/bin/tr -d " "'
  const local=()=>requireHost(currentHost()===host)
  let attested=false
  return async function attest(){
    local()
    requireHost(!attested)
    attested=true
    const result=await exec_command({cmd:verify+' && { '+random+'; '+random+'; }',
      workdir:bundle,login:false,tty:false,yield_time_ms:1500,max_output_tokens:256})
    local()
    requireHost(valid(result) && result.exit_code===0 && result.session_id==null &&
      /^[a-f0-9]{32}\n[a-f0-9]{32}\n$/.test(result.output))
    const tokens=result.output.split('\n')
    requireHost(tokens[0]!==tokens[1])
    let stage=0,session,prior,issued=false,busy=false,stopped=false,failed=false
    function nonce() {
      local()
      requireHost(stage<2 && !session && !issued && !busy && !failed)
      issued=true
      return tokens[stage]
    }
    async function launch(a) {
      local()
      requireHost(!busy && !failed && issued && !session && stage<2 &&
        keys(a,['op','mode','nonce','lease_expires','deadline','width','language']) &&
        a.op==='launch' && a.nonce===tokens[stage] &&
        a.mode===(stage===0?'public-v1':'relay-v1') &&
        (stage===0?a.language==='en':['en','he','auto'].includes(a.language)) &&
        Number.isInteger(a.width) && a.width>=2 && a.width<=8 &&
        Number.isSafeInteger(a.lease_expires) && a.lease_expires>0 &&
        Number.isSafeInteger(a.deadline) && a.deadline>=a.lease_expires)
      issued=false
      stopped=false
      busy=true
      try {
        // Recheck both executable pins at use, even after a clean public run.
        const cmd=verify+' && exec /usr/bin/env -i LANG=C.UTF-8 UCX_VFS_ENABLE=n '+
          [python,'-I','-B',script,manifest,a.language,a.width,a.lease_expires,a.deadline,a.nonce,a.mode].join(' ')
        const r=await exec_command({cmd,workdir:bundle,login:false,tty:true,yield_time_ms:1500,max_output_tokens:16384})
        local()
        requireHost(Number.isSafeInteger(r?.session_id) && r.session_id>0 && r.session_id!==prior && r.exit_code==null)
        session=r.session_id
        return r
      } catch { failed=true; throw Error('voice_launch') }
      finally { busy=false }
    }
    async function exchange(a) {
      local()
      const stop=a.chars==='!\n'
      requireHost(!busy && !stopped && (!failed||stop) && session && a.session_id===session &&
        keys(a,['op','session_id','chars']) && a.op==='exchange' &&
        typeof a.chars==='string' && a.chars.length<=32768 &&
        (a.chars==='' || /^[ -~]+\n$/.test(a.chars)))
      busy=true
      if(stop)stopped=true
      try {
        const r=await write_stdin({session_id:session,chars:a.chars,yield_time_ms:stop?1500:250,max_output_tokens:16384})
        local()
        requireHost(valid(r))
        if(stop) {
          requireHost(r.session_id==null && r.exit_code===0 && /^[ -~]+\n$/.test(r.output))
          const closed=JSON.parse(r.output)
          requireHost(closed.state==='closed' && closed.nonce===tokens[stage] && closed.node===0 &&
            (stage===0?keys(closed,['state','nonce','worker','node']):
              closed.peer===0 && keys(closed,['state','nonce','worker','node','peer'])) &&
            [0,2].includes(closed.worker))
          if(closed.worker!==0)failed=true
          prior=session
          session=undefined
          stage++
        } else requireHost(r.session_id===session && r.exit_code==null)
        return r
      } catch { failed=true; throw Error('voice_exchange') }
      finally { busy=false }
    }
    return Object.freeze({verified:true,manifest,nonce,unbase64,launch,exchange})
  }
}
