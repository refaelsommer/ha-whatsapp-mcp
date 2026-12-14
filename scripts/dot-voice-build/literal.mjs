// Offline build. No user inputs, activation, runtime evaluation or module loader.
import {hash,sources} from './sources.mjs'
import assert from 'node:assert/strict'
import {writeFileSync} from 'node:fs'

const exportsByFile = {
  host:['sha256','runVoiceHost'], pty:['createVoicePTY'],
  start:['voiceStartLease'], ready:['readVoiceReady'], renew:['bindVoiceRenewal']
}
const declarations=[], manifest={}
for (const [key,names] of Object.entries(exportsByFile)) {
  const file = sources(key)
  assert.match(file,/^[\x20-\x7e\n]+$/)
  assert.ok(file.endsWith('\n'))
  assert.deepEqual([...file.matchAll(/^export (?:async )?function (\w+)/gm)].map(x=>x[1]),names)
  // Include the complete reviewed body and all its private constants in
  // the digest. Strip only export keywords, which are illegal inside a factory.
  const body=file.replace(/^export /gm,'')
  const literal='function reviewed_'+key+'(){\n'+body+'return {'+names.join(',')+'}\n}'
  manifest[key]={file:hash(file),literal:hash(literal),bytes:literal.length}
  declarations.push(literal)
}
console.log(JSON.stringify(manifest))
if (process.argv[2]) writeFileSync(process.argv[2],declarations.join('\n')+'\n',{flag:'wx',mode:0o600})
