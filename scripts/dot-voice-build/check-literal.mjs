// Run the pinned declarations as a static program, without dynamic code generation.
import {execFileSync} from 'node:child_process'
import {readFileSync,writeFileSync,mkdtempSync,rmSync} from 'node:fs'
import {join} from 'node:path'
import {tmpdir} from 'node:os'
import {fileURLToPath} from 'node:url'
import assert from 'node:assert/strict'

const dir=fileURLToPath(new URL('.',import.meta.url))
const pins=JSON.parse(readFileSync(join(dir,'literal-pins.json'),'utf8'))
const tmp=mkdtempSync(join(tmpdir(),'voice-literal-'))
try {
  const target=join(tmp,'static.mjs')
  const generated=JSON.parse(execFileSync(process.execPath,['literal.mjs',target],{cwd:dir}))
  assert.deepEqual(generated,pins)
  const source=readFileSync(target,'utf8')
  const checks=`
import {createHash} from 'node:crypto'
const pins=${JSON.stringify(pins)}
const factories={host:reviewed_host,pty:reviewed_pty,start:reviewed_start,ready:reviewed_ready,renew:reviewed_renew}
const mismatches=Object.keys(factories).filter(key=>{
  const code=Function.prototype.toString.call(factories[key])
  return code.length!==pins[key].bytes || createHash('sha256').update(code).digest('hex')!==pins[key].literal
})
if (mismatches.length) console.log(mismatches.join(','))
else {
  for (const factory of Object.values(factories))
    if (!Object.values(factory()).every(f=>typeof f==='function')) throw Error('bad export')
  console.log('ok')
}
`
  function run(code) {
    writeFileSync(target,code+checks)
    return execFileSync(process.execPath,['--disallow-code-generation-from-strings',target],{encoding:'utf8'}).trim()
  }
  assert.equal(run(source),'ok')
  for(const key of Object.keys(pins)){
    const header='function reviewed_'+key+'(){\n'
    assert.equal(run(source.replace(header,header+' ')),key)
  }
  assert.equal(run(source.replace('WINDOW_MAX = 8','WINDOW_MAX = 9')),'host')
  assert.equal(run(source.replace('return {bindVoiceRenewal}','return {}')),'renew')
  console.log('Five static declarations verified. All seven drift cases rejected before factory invocation.')
} finally {rmSync(tmp,{recursive:true,force:true})}
