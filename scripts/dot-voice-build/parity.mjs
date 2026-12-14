// Advisory diagnostics only. Call with authenticated, hash-checked file
// contents and the independently pinned span table. Never emit either.
export function parityFailures(modules, files, table) {
  const failed = []
  const names = {
    host:['size','check','sha256','decode','acceptPage','runVoiceHost'],
    pty:['failure','requireFrame','createVoicePTY'],
    ready:['readVoiceReady'], start:['voiceStartLease'], renew:['bindVoiceRenewal']
  }
  for (const [key,list] of Object.entries(names)) for (const name of list) {
    try {
      const {start,end}=table[key].spans[name]
      const file=files[key]
      if (typeof file==='string' && Number.isSafeInteger(start) && Number.isSafeInteger(end) &&
          start>=0 && start<end && end<=file.length &&
          Function.prototype.toString.call(modules[key][name])===file.slice(start,end)) continue
    } catch { /* A missing or malformed declaration fails without disclosing it. */ }
    failed.push(key+'.'+name)
  }
  return failed
}
