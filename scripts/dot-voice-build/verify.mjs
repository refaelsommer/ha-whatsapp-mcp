// Compare the pinned source suite to the exact compact declarations, offline.
import {execFileSync} from 'node:child_process'
import {mkdtempSync, readFileSync, writeFileSync, rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {fileURLToPath} from 'node:url'
import assert from 'node:assert/strict'
const dir = fileURLToPath(new URL('.',import.meta.url))
const tmp=mkdtempSync(join(tmpdir(),'voice-check-'))
const rev='3378d65897a4376c03cecb37dc35317bc83479ea'
function source(path) {
  return execFileSync('git',['show',rev+':'+path],{cwd:dir,encoding:'utf8'})
}
try {
  const compact=join(tmp,'compact.mjs')
  const result=JSON.parse(execFileSync(process.execPath,['build.mjs',compact],{cwd:dir}))
  assert.equal(result.sha256,'72fff220b9832fd911c49032709eb79ae2c25b31d9ebc41a49a63796f5c8e30f')
  const code=readFileSync(compact,'utf8')
  writeFileSync(compact,code+'\nexport {runVoiceHost,sha256,createVoicePTY,voiceStartLease,readVoiceReady}\n')
  const tests=[]
  for (const mod of ['host','pty']) {
    const name='dot_voice_'+mod+'.mjs'
    // Source-only helper tests also inspect non-exported names. Supply the
    // pinned original for those checks, never the current branch's module.
    writeFileSync(join(tmp,name),source('clients/'+name))
    const path='check_'+(mod==='host'?'dot_voice_host':'voice_pty')+'.mjs'
    const test=source('tests/single_app/'+path)
      .replaceAll(/from '\.\.\/\.\.\/clients\/dot_voice_(?:host|pty)\.mjs'/g,"from './compact.mjs'")
      .replaceAll('../../clients/','./')
    tests.push(join(tmp,path))
    writeFileSync(tests.at(-1),test)
  }
  const start=readFileSync(join(dir,'../../tests/single_app/check_voice_start.mjs'),'utf8')
    .replaceAll(/\.\.\/\.\.\/clients\/dot_voice_(?:start|ready)\.mjs/g,'./compact.mjs')
  writeFileSync(join(tmp,'start.mjs'),start.replace('../../clients/dot_voice_renew.mjs',new URL('../../clients/dot_voice_renew.mjs',import.meta.url).href))
  execFileSync(process.execPath,['--test',...tests,join(tmp,'start.mjs')],{stdio:'inherit',cwd:tmp})
} finally { rmSync(tmp,{recursive:true,force:true}) }
