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
const authority=pinned('authority','8824e00fb86a7a5caa8ad8a8d862fbd5c6a2bb5e1f98ded293dfa168fe34f015')
const courier=pinned('courier','3c70a45cb282d6dcc0f6dc606d698a131ef525bf326fc339fc21b951f61dae55')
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
assert.deepEqual(pin,{bytes:16482,sha256:"37958513f604f1f4733da8ef27534a67467d28f8959636423b1f0f96e5b5066a"})
console.log(JSON.stringify(pin))
if(process.argv[2]) writeFileSync(process.argv[2],source,{flag:'wx',mode:0o600})
