import {execFileSync} from 'node:child_process'
import {mkdtempSync,rmSync,readFileSync,writeFileSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {fileURLToPath} from 'node:url'
import assert from 'node:assert/strict'
import {hash,sources} from './sources.mjs'
import {parityFailures} from './parity.mjs'
const dir=fileURLToPath(new URL('.',import.meta.url))
const pins=JSON.parse(readFileSync(join(dir,'spans.json'),'utf8'))
assert.deepEqual(JSON.parse(execFileSync(process.execPath,['spans.mjs'],{cwd:dir})),pins)
const files={},modules={}
const tmp=mkdtempSync(join(tmpdir(),'voice-review-'))
try {
  for (const [key,{spans}] of Object.entries(pins)) {
    const source=files[key]=sources(key)
    const file=join(tmp,key+'.mjs')
    writeFileSync(file,source+'\nexport default {'+Object.keys(spans).join(',')+'}\n',{mode:0o600})
    modules[key]={...(await import(file)).default}
  }
  assert.deepEqual(parityFailures(modules,files,pins),[])
  let tested=0
  for(const [key,{spans}] of Object.entries(pins)) for(const [name,span] of Object.entries(spans)){
    const original=files[key]
    assert.equal(hash(original.slice(span.start,span.end)),span.sha256)
    for (const change of [' ', '\r\n']) {
      const pos=span.start+1
      const changed={...files,[key]:original.slice(0,pos)+change+original.slice(pos+change.length)}
      assert.deepEqual(parityFailures(modules,changed,pins),[key+'.'+name])
    }
    const altered={...modules,[key]:{...modules[key],[name]:()=>{throw Error('private')}}}
    assert.deepEqual(parityFailures(altered,files,pins),[key+'.'+name])
    tested++
  }
  console.log(tested+' declaration spans verified with three rejection cases each')
} finally {rmSync(tmp,{recursive:true,force:true})}
