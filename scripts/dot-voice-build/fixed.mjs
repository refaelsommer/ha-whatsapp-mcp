// Build offline only. A runtime must bind the exact static declaration before
// use. No loading source supplied by the worker, by a tool or by a message.
import {readFileSync,writeFileSync} from 'node:fs'
import assert from 'node:assert/strict'
import {hash} from './sources.mjs'

function pinned(name,digest) {
  const b=readFileSync(new URL('../../clients/dot_voice_'+name+'.mjs',import.meta.url))
  assert.equal(hash(b),digest,name+' changed')
  return b.toString()
}
const h=pinned('host','c4cdac5521e12e389d110f72d664ff0bbbcc1d36de15db9da6b0bcb38efb47e2')
const authority=pinned('authority','266557c3f28f9fe1a3913c1822cda2cd6afc35d30b327545871e7be0ee11ce81')
const courier=pinned('courier','42dc718163d41b9a44b78f2e008f8e4a1f5627aafb4f869ea5808037a7311375')
function span(from,to) {
  const i=h.indexOf(from),j=h.indexOf(to)
  assert.ok(i>=0 && j>i)
  return h.slice(i,j)
}
const source=['function fixedPeer(){',span('const WINDOW_MAX','const MAX_LINE'),
  span('const SERVER_STAGES','const clock'),span('class VoiceError','const PTY_STAGES'),
  span('function check(','const alphabet'),authority.slice(authority.indexOf('export function')),
  courier,'return {sha256,voiceAuthority,runVoiceCourier}','}'].join('\n').replace(/^export /gm,'')
assert.doesNotMatch(source,/\b(?:import|require|eval|Function|fetch|process|Buffer|XMLHttpRequest|crypto)\b/)
const pin={bytes:Buffer.byteLength(source),sha256:hash(source)}
assert.deepEqual(pin,{bytes:17050,sha256:"afc3d695e49d6761a9410e7f3a1273697fd02b7c025aaf9fb5a923d9adec514e"})
console.log(JSON.stringify(pin))
if(process.argv[2]) writeFileSync(process.argv[2],source,{flag:'wx',mode:0o600})
