// Only these reviewed source files can enter an offline build.
import {createHash} from 'node:crypto'
import {readFileSync} from 'node:fs'
import {execFileSync} from 'node:child_process'
import {fileURLToPath} from 'node:url'
import {resolve} from 'node:path'
import assert from 'node:assert/strict'

const root = fileURLToPath(new URL('../../',import.meta.url))
const installed = '3378d65897a4376c03cecb37dc35317bc83479ea'
export const hash = bytes => createHash('sha256').update(bytes).digest('hex')
const digests = {
  host:'03a6d2a6c278fa266ee0bb1afafa248b4c892b641b65b8674a1be1813d7b811e',
  pty:'cfcb73c8ba44802b6e546cc3b605c7583b50c483afbb1902ba16fbcf1cc3570c',
  start:'1e889261ed2673de98a30c797ea8c6b58e1ae724ad8a11fb2da91266c4d12923',
  renew:'508bae19495f700756288c3a483b92c73ee62948a0ad79df19521ce2cb831981',
  ready:'c3a1f0b3c54e602b47a260c084cef9671a412e6e0b7ec620bcd4770e56f254cb',
}
export function sources(key) {
  const path = 'clients/dot_voice_'+key+'.mjs'
  const bytes = ['host','pty'].includes(key) ?
    execFileSync('git',['show',installed+':'+path],{cwd:root}) : readFileSync(resolve(root,path))
  assert.equal(hash(bytes), digests[key], key+' source changed')
  return bytes.toString('utf8')
}
