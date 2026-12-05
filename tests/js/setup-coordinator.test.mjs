import test from 'node:test';
import assert from 'node:assert/strict';
import { createSetupCoordinator } from '../../candidates/setup-admin/coordinator.mjs';
const roles = ['person-a', 'person-b', 'gateway'];
function status() { return { plan_fingerprint: 'a'.repeat(64), approval_id: 'approved_plan', starts: 900, expires: 1500,
  maintenance_enabled: true, consent_active: false, standby_available: false, backup_available: false, components: roles.map(component => ({component, state: 'pending'})),
  installation_observations_complete: false, cloud_acceptance_verified: false }; }
function review() { return {...status(), changes: roles.map(component => ({component, action: 'update', installed_version: '1.0.0', target_version: '1.0.1'})),
  fresh_execution_checks_required: true, whatsapp_scope_changed: false }; }
function client(callWS, extra = {}) { return createSetupCoordinator(callWS, {canRead: () => true, canWrite: () => true, now: () => 1000, ...extra}); }

test('explicit review precedes exact-bound actions; returned objects cannot replace scope', async () => {
  const calls = [];
  const c = client(async p => {calls.push(p); return p.type.endsWith('/review') ? review() : {result: 'consent_recorded', status: status()};});
  assert.equal(calls.length, 0);
  await assert.rejects(c.approve());
  const result = await c.review(); result.plan_fingerprint = 'b'.repeat(64);
  await c.approve();
  assert.deepEqual(calls, [{type:'whatsapp_cloud_setup/review'}, {type:'whatsapp_cloud_setup/approve',plan_fingerprint:'a'.repeat(64),approval_id:'approved_plan'}]);
});
test('owner/connection/window gates prevent calls', async () => {
  let write = true, read = true, clock = 1000;
  const calls = []; const c = client(async p => {calls.push(p); return review();}, {canRead:()=>read,canWrite:()=>write,now:()=>clock});
  await c.review(); write=false; await assert.rejects(c.approve());
  write=true; clock=1500; await assert.rejects(c.advance());
  read=false; await assert.rejects(c.status());
  assert.equal(calls.length,1);
});
test('write error is generic and latches writes off even after status/review', async () => {
  const calls=[]; const c=client(async p=>{calls.push(p); if(p.type.endsWith('/approve'))throw Error('PRIVATE'); return p.type.endsWith('/review')?review():status();});
  await c.review(); await assert.rejects(c.approve(), e=>!e.message.includes('PRIVATE'));
  await c.status(); await c.review(); await assert.rejects(c.advance());
  assert.equal(calls.length,4);
});
test('timed-out write never retries or adopts a late result', async () => {
  let resolve; const calls=[];
  const c=client(async p=>{calls.push(p); if(p.type.endsWith('/review'))return review(); return new Promise(r=>{resolve=r;});},{timeoutMs:15});
  await c.review(); await assert.rejects(c.advance());
  resolve({result:'operation_submitted',status:status()});
  await assert.rejects(c.advance()); assert.equal(calls.length,2);
});
test('changed server plan requires review and unexpected private fields fail closed', async () => {
  let value=review(); const c=client(async()=>value);
  await c.review(); value={...status(),approval_id:'different'}; await c.status(); await assert.rejects(c.approve());
  value={...review(),private_token:'PRIVATE'}; await assert.rejects(c.review(), e=>!e.message.includes('PRIVATE'));
});
test('close suppresses late results and concurrent calls do not duplicate', async () => {
  let resolve; let calls=0; const c=client(()=>{calls++;return new Promise(r=>{resolve=r;});});
  const pending=c.review(); await Promise.resolve(); await assert.rejects(c.review());
  c.close(); resolve(review()); await assert.rejects(pending); await assert.rejects(c.status()); assert.equal(calls,1);
});
function inspection() { return {result:'installation_inspection',plan_fingerprint:'a'.repeat(64),observed_at:1000,
  components:roles.map(component=>({component,installed_version:'1.0.0',store_version:'1.0.1',available:true,auto_update:false,configuration_matches_review:true})),
  execution_authorized:false,cloud_acceptance_verified:false,fresh_execution_checks_required:true}; }

test('inspection is an explicit read bound to a reviewed plan, without write permission', async()=>{
  const calls=[];const source=inspection();
  const c=client(async p=>{calls.push(p);return p.type.endsWith('/review')?review():source;},{canWrite:()=>false});
  await assert.rejects(c.inspect());assert.equal(calls.length,0);
  await c.review();const result=await c.inspect();result.components[0].configuration_matches_review=false;
  assert.equal(source.components[0].configuration_matches_review,true);
  await assert.rejects(c.approve());
  assert.deepEqual(calls,[{type:'whatsapp_cloud_setup/review'},{type:'whatsapp_cloud_setup/inspect'}]);
});
test('inspection rejects stale, foreign, private and authority-promoting results',async()=>{
  for(const mutate of [v=>v.observed_at=969,v=>v.observed_at=1001,v=>v.plan_fingerprint='b'.repeat(64),
    v=>v.execution_authorized=true,v=>v.private='PRIVATE',v=>v.components.reverse(),v=>delete v.components[0].auto_update,v=>v.components[0].auto_update=0]){
    const value=inspection();mutate(value);
    const c=client(async p=>p.type.endsWith('/review')?review():value);
    await c.review();await assert.rejects(c.inspect(),e=>!e.message.includes('PRIVATE'));
    await assert.rejects(c.approve());
  }
});
test('successful inspection does not clear uncertainty from an earlier write',async()=>{
  const calls=[];const c=client(async p=>{calls.push(p.type);
    if(p.type.endsWith('/review'))return review();
    if(p.type.endsWith('/inspect'))return inspection();
    throw Error('lost receipt');});
  await c.review();await assert.rejects(c.advance());await c.review();await c.inspect();
  await assert.rejects(c.advance());assert.equal(calls.filter(v=>v.endsWith('/advance')).length,1);
});
function standbyStatus() { return {result:'standby_status',plan_fingerprint:'a'.repeat(64),
  components:roles.map(account=>({result:'standby_status_recorded',account,phase:'requested',observed_now:true,live_barrier_verified:false,execution_authorized:false})),
  live_barrier_verified:false,execution_authorized:false}; }
const standbyReview=()=>({...review(),standby_available:true,backup_available:true,consent_active:true});

const backupStatus=()=>({state:'verified_copy',execution_authorized:false,recovery_verified:false,
  restart_requires_review:true,plan_fingerprint:'a'.repeat(64),approval_id:'approved_plan'});
test('backup review is owner consent bound; status sends no credentials and does not authorize rollout',async()=>{
  const calls=[];const reviewed={...review(),backup_available:true,consent_active:true};
  const c=client(async packet=>{calls.push(packet);
    if(packet.type.endsWith('/review'))return reviewed;
    if(packet.type.endsWith('/backup_status'))return backupStatus();
    return {result:'backup_review_running',status:{...status(),backup_available:true,consent_active:true}};});
  await assert.rejects(c.backup_review());await assert.rejects(c.backup_status());
  await c.review();await c.backup_review();const result=await c.backup_status();
  assert.equal(result.recovery_verified,false);
  assert.deepEqual(calls.slice(1),[
    {type:'whatsapp_cloud_setup/backup_review',plan_fingerprint:'a'.repeat(64),approval_id:'approved_plan'},
    {type:'whatsapp_cloud_setup/backup_status'}]);
});
test('backup scope rejects missing provider, consent, replaced installation and non-owner writes',async()=>{
  for(const mutate of [v=>v.backup_available=false,v=>v.consent_active=false,v=>v.components[0].state='waiting']){
    const value={...review(),backup_available:true,consent_active:true};mutate(value);
    const calls=[];const c=client(async p=>{calls.push(p);return value;});await c.review();
    await assert.rejects(c.backup_review());assert.equal(calls.length,1);
  }
  const c=client(async p=>p.type.endsWith('/review')?{...review(),backup_available:true}:backupStatus(),{canWrite:()=>false});
  await c.review();await c.backup_status();await assert.rejects(c.backup_review());
});
test('backup status rejects foreign approvals, authority claims and leaked private fields',async()=>{
  for(const mutate of [v=>v.approval_id='other',v=>v.plan_fingerprint='b'.repeat(64),
      v=>v.execution_authorized=true,v=>v.recovery_verified=true,v=>v.state='done',v=>v.token='PRIVATE']){
    const value=backupStatus();mutate(value);
    const c=client(async p=>p.type.endsWith('/review')?{...review(),backup_available:true}:value);
    await c.review();await assert.rejects(c.backup_status(),e=>!e.message.includes('PRIVATE'));
  }
});
test('standby requires configured providers and consent; status is a bound administrator read',async()=>{
  const calls=[];let value=review();let owner=false;
  const c=client(async p=>{calls.push(p);return p.type.endsWith('/review')?value:standbyStatus();},{canWrite:()=>owner});
  await assert.rejects(c.standby_status());await c.review();await assert.rejects(c.standby_status());
  value=standbyReview();await c.review();await c.standby_status();await assert.rejects(c.standby());
  assert.equal(calls.length,3);assert.deepEqual(calls[2],{type:'whatsapp_cloud_setup/standby_status'});
  owner=true;value={...standbyReview(),consent_active:false};await c.review();await assert.rejects(c.standby());
  value={...standbyReview(),components:roles.map(component=>({component,state:'unknown'}))};await c.review();await assert.rejects(c.standby());
});
test('standby sends only the bound plan and never retries an uncertain write',async()=>{
  const calls=[];const c=client(async p=>{calls.push(p);if(p.type.endsWith('/review'))return standbyReview();
    if(p.type.endsWith('/standby_status'))return standbyStatus();throw Error('lost reply');});
  await c.review();await assert.rejects(c.standby());await c.review();await c.standby_status();await assert.rejects(c.standby());
  assert.deepEqual(calls[1],{type:'whatsapp_cloud_setup/standby',plan_fingerprint:'a'.repeat(64),approval_id:'approved_plan'});
  assert.equal(calls.filter(p=>p.type.endsWith('/standby')).length,1);
});
test('standby status rejects changed bindings, authority and false freshness',async()=>{
  for(const mutate of [v=>v.plan_fingerprint='b'.repeat(64),v=>v.execution_authorized=true,v=>v.components.reverse(),
    v=>v.components[0].observed_now=false,v=>v.components[0].phase=null,v=>v.components[0].private='PRIVATE']){
    const value=standbyStatus();mutate(value);const c=client(async p=>p.type.endsWith('/review')?standbyReview():value);
    await c.review();await assert.rejects(c.standby_status());
  }
});

test('disabled review permits reads but blocks every write before dispatch', async () => {
  const calls=[];const disabled={...review(),maintenance_enabled:false};
  const c=client(async p=>{calls.push(p);return p.type.endsWith('/review')?disabled:inspection();});
  await c.review();await c.inspect();
  for(const action of ['approve','advance','revoke','reconcile','standby'])await assert.rejects(c[action]());
  assert.equal(calls.length,2);
});
test('missing or contradictory enabled metadata is rejected', async () => {
  for(const change of [{maintenance_enabled:undefined},{maintenance_enabled:false,consent_active:true}]){
    const c=client(async()=>({...review(),...change}));await assert.rejects(c.review());
  }
});
