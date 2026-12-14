// Build-time reflection of static functions from exact reviewed source only.
// Never read a deployment directory, runtime payload or user-provided JS.
import {sources,hash} from './sources.mjs'
import {execFileSync} from 'node:child_process'
import {mkdtempSync,rmSync,writeFileSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import assert from 'node:assert/strict'

const tmp=mkdtempSync(join(tmpdir(),'voice-spans-'))
const output={}
try {
  for (const key of ['host','pty','start','renew','ready']) {
    const source=sources(key)
    const names=Array.from(source.matchAll(/^(?:export )?(?:async )?function (\w+)\(/gm),m=>m[1])
    assert.ok(names.length)
    const path=join(tmp,key+'.mjs')
    writeFileSync(path,source+'\nconsole.log(JSON.stringify(['+names.join(',')+
      '].map(fn=>Function.prototype.toString.call(fn))))\n',{flag:'wx',mode:0o600})
    const reflected=JSON.parse(execFileSync(process.execPath,['--disallow-code-generation-from-strings',path]))
    output[key]={file:hash(source),spans:{}}
    for (const [i,name] of names.entries()) {
      const body=reflected[i],start=source.indexOf(body)
      assert.ok(start>=0 && start===source.lastIndexOf(body) && /^[\x20-\x7e\n]+$/.test(source))
      output[key].spans[name]={start,end:start+body.length,sha256:hash(body)}
    }
  }
  console.log(JSON.stringify(output,null,2))
} finally {rmSync(tmp,{recursive:true,force:true})}
