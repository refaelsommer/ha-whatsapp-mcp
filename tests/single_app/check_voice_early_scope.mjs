// Cross-language protocol check. The Python test exclusively owns all mock tools.
// No hosted worker or actual recognition here.
import {createInterface} from 'node:readline'
import {createVoiceDispatch,createStockNoteDispatch,stockClockBounds} from '../../clients/dot_voice_dispatch.mjs'
import assert from 'node:assert/strict'

const lines=createInterface({input:process.stdin})[Symbol.asyncIterator]()
const receive=async()=>JSON.parse((await lines.next()).value)
const {event_ref,generation,chat,stock}=await receive()
const rpc=async(tool,args)=>{
  console.log(JSON.stringify({tool,args}))
  return receive()
}
let start,finish
const now=Date.now()
const bounds=stock?stockClockBounds(new Date(now-60000).toISOString(),
  Math.floor(now/1000)+'.'+String(now%1000).padStart(3,'0')+'000'):{}
const bind=stock?createStockNoteDispatch:createVoiceDispatch
const dispatch=bind({
  route:{prefix:'person_a__',account_ref:'person-a',self_jid:chat,account_label:'PERSONAL_A',
    generation_stamp:generation,language:'en',revision:1,activated_ms:bounds.activated_ms},
  tools:{person_a__message_context:args=>rpc('message_context',args),
    checkpoint_get:args=>rpc('checkpoint_get',args), automation_action:args=>rpc('automation_action',args),
    person_a__invocation_start:async args=>{
    const result=await rpc('invocation_start',args)
    start=result.structuredContent.timings
    return result
  },person_a__get_invocation_audio:args=>rpc('get_invocation_audio',args),
    person_a__invocation_finish:async args=>{
      const reply=await rpc('invocation_finish',args)
      finish=reply.structuredContent.timings
      return reply
    }},
  trust:()=>true,current:()=>true,listen:s=>s==='Example, transcribe this voice note'+(stock?' NOTE2':''),
  ordinary:()=>{throw Error('unexpected')},reconcile:()=>{},
  host:async()=>({verified:true,public_closed:true,close:async()=>{},
    public_sha256:'2d6c573f05c293861d0af18856308c7fea3b775bcc79193fb2387128230bd2e5',
    phrase_sha256:'fe5e6363a56ebef074bdf3c2250f94e3add4c296320b210ea4985c4854461c4f'}),
  run:async({call,current})=>{
    const page=await call({progress_action:'read',part:0,byte_offset:0,byte_limit:196608})
    assert.ok(page.part_complete&&page.part_end_ms===11000)
    for(const progress_action of ['verify','verify','recognized']){
      await call({progress_action,part:0,part_sha256:page.part_sha256})
    }
    assert.ok(current())
    return {closed:true,exit_code:0,part_sha256:page.part_sha256,text:'Synthetic transcript'}
  }
})
const event={received_ms:bounds.received_ms??Date.now(),text:'DOT-WA-INVOKE PERSONAL_A SELF\nevent_ref='+event_ref}
const result=await dispatch(event)
assert.equal((await dispatch(event)).state,'duplicate')
console.log(JSON.stringify({completed:result.state==='delivered',stage:result.stage,
  ...result.timing,handler_ms:start?.typing_accepted_utc_ms-start?.handler_entered_utc_ms,
  delivery_ms:finish?.final_accepted_utc_ms-finish?.finish_received_utc_ms}))
