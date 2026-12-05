import { createSetupCoordinator } from './coordinator.mjs';
const LABELS = {'person-a':'Person A','person-b':'Person B',gateway:'Cloud gateway'};
const TEMPLATE = `<style>
:host{display:block;margin-top:22px;color:#18343d;font:16px/1.5 system-ui,sans-serif}*{box-sizing:border-box}
section{background:white;border:1px solid #d5e1e5;border-radius:14px;padding:24px}h2{font-size:21px;margin:0 0 12px}h3{font-size:18px;margin:0 0 10px}.inspection{margin:20px 0;padding:18px;border:1px solid #d5e1e5;border-radius:10px;background:#f5f9fa}p{margin:0 0 14px}.muted{color:#526c75}
.actions{display:flex;flex-wrap:wrap;gap:12px;margin:18px 0}button{border:0;border-radius:9px;padding:12px 18px;font:inherit;font-weight:650;background:#235e72;color:white;cursor:pointer}.secondary{background:#e7eff2;color:#18343d}button:disabled{opacity:.5;cursor:default}button:focus-visible,input:focus-visible{outline:3px solid #448fbb;outline-offset:3px}
ul{padding:0;list-style:none}li{display:flex;justify-content:space-between;gap:16px;padding:12px 0;border-bottom:1px solid #e1e8eb}li span{overflow-wrap:anywhere}.state{color:#526c75;text-align:end}label{display:flex;gap:12px;align-items:start;cursor:pointer}input{width:20px;height:20px;flex:0 0 20px;margin-top:3px}#window{overflow-wrap:anywhere}#notice{margin-bottom:0} [hidden]{display:none!important}
@media(max-width:760px){section{padding:20px}li{flex-direction:column;gap:4px}.state{text-align:start}.actions button{flex:1 1 160px}}
</style><section><h2>Maintenance plan</h2><p class="muted">Review the server’s plan before approving app changes. WhatsApp recipient and source permissions stay separate.</p>
<div class="actions"><button id="review">Review plan</button><button id="status" class="secondary">Refresh status</button><button id="inspect" class="secondary">Inspect installation</button></div>
<div id="details" hidden><p id="window"></p><ul id="changes"></ul><div id="inspection" class="inspection" hidden><h3>Installation snapshot</h3><p id="inspection-time" class="muted"></p><ul id="inspection-rows"></ul><p class="muted">This snapshot compares app versions and configuration with the reviewed plan. Approval and WhatsApp cloud acceptance remain separate checks.</p></div><p id="consent"></p>
<label><input id="confirm" type="checkbox"><span>I approve these app changes during the displayed maintenance window.</span></label>
<div class="actions"><button id="approve">Approve plan</button><button id="advance">Run next step</button><button id="revoke" class="secondary">Revoke consent</button><button id="reconcile" class="secondary">Recheck uncertain outcome</button></div>
<div class="inspection"><h3>Worker maintenance</h3><p class="muted">Preparing maintenance stops account and gateway workers. Resuming them requires a separate approved step.</p><p id="standby-availability" class="muted"></p><div class="actions"><button id="standby">Prepare maintenance</button><button id="standby_status" class="secondary">Check worker status</button></div><ul id="standby-rows"></ul><p class="muted">Status checks do not restart workers. App updates still require server checks.</p></div>
<div class="inspection"><h3>Backup verification</h3><p class="muted">Check the protected backup selected for this maintenance plan before updating apps.</p><p id="backup-state" role="status"></p><div class="actions"><button id="backup_review">Verify selected backup</button><button id="backup_status" class="secondary">Check backup status</button></div><p class="muted">Verification runs in the background. Revoking consent stops it. A verified copy still requires fresh server checks before an update.</p></div>
<p class="muted">Each step checks recovery and current state on the server. Rechecking an uncertain outcome does not resend the operation.</p></div>
<p id="notice" role="status" aria-live="polite"></p></section>`;
export class MaintenanceReview extends HTMLElement {
  constructor() {
    super(); this.attachShadow({mode:'open'}); this._generation=0; this._busy=false;
    this._uncertain=false; this._inspection=null; this._standby=null;this._backup=null; this._plan=null; this._status=null; this._confirmed=false; this._notice='';
  }
  set hass(value) {
    const old=this._hass; this._hass=value;
    const key=h=>JSON.stringify([h?.user?.id,h?.user?.is_admin,h?.user?.is_owner,h?.connection?.connected]);
    if(key(old)!==key(value)||old?.connection!==value?.connection||old?.callWS!==value?.callWS)this._reset();
    this._render();
  }
  connectedCallback(){this._render();}
  disconnectedCallback(){this._reset();}
  _reset(){
    if(this._pendingWrite)this._uncertain=true;
    this._client?.close();this._client=null;this._generation++;this._busy=false;this._pendingWrite=false;
    this._inspection=null;this._standby=null;this._backup=null;this._plan=null;this._status=null;this._confirmed=false;this._notice='';clearTimeout(this._timer);
  }
  _canRead(){return this.isConnected&&this._hass?.user?.is_admin===true&&this._hass?.connection?.connected!==false&&typeof this._hass?.callWS==='function';}
  _owner(){return this._canRead()&&this._hass?.user?.is_owner===true;}
  _activeWindow(){const n=Date.now()/1000;return this._plan?.maintenance_enabled===true&&this._plan.starts<=n&&n<this._plan.expires;}
  _allowed(action){
    if(!this._canRead()||this._busy)return false;
    if(['review','status'].includes(action))return true;
    if(action==='inspect')return !!this._plan;
    if(action==='backup_status')return !!this._plan&&this._status?.backup_available===true;
    if(action==='standby_status')return !!this._plan&&this._status?.standby_available===true;
    if(!this._owner()||this._uncertain||this._plan?.maintenance_enabled!==true)return false;
    if(action==='revoke')return this._status?.consent_active===true;
    if(!this._activeWindow())return false;
    if(action==='approve')return this._confirmed&&!this._status?.consent_active;
    if(!this._status?.consent_active)return false;
    if(action==='backup_review')return this._status?.backup_available===true&&(!this._backup||this._backup.state==='idle')&&this._status.components.every(row=>row.state==='pending');
    if(this._backup?.state==='running')return false;
    if(action==='standby')return this._status?.standby_available===true&&!this._status.components.some(row=>['claimed','waiting','unknown','failed'].includes(row.state));
    const current=this._status.components.find(row=>row.state!=='verified');
    return action==='reconcile'?current?.state==='unknown':!['unknown','failed','claimed'].includes(current?.state);
  }
  async _act(action){
    if(!this._allowed(action))return;
    if(!this._client){const generation=this._generation;const callWS=this._hass.callWS.bind(this._hass);
      this._client=createSetupCoordinator(callWS,{canRead:()=>generation===this._generation&&this._canRead(),canWrite:()=>generation===this._generation&&this._owner()&&!this._uncertain});}
    const generation=this._generation,write=!['review','status','inspect','standby_status','backup_status'].includes(action);
    if(action!=='status'&&action!=='standby_status'&&action!=='backup_status')this._inspection=null;
    if(!['status','inspect','standby_status','backup_status'].includes(action))this._standby=null;
    this._busy=true;this._pendingWrite=write;this._notice='Waiting for the server…';this._render();
    try{
      const response=await this._client[action]();
      if(generation!==this._generation)return;
      if(action==='backup_status'){this._backup=response;this._notice='Backup status refreshed.';return;}
      if(action==='standby_status'){this._standby=response;this._notice='Worker status checked. No request was sent.';return;}
      if(action==='inspect'){this._inspection=response;this._notice='Inspection snapshot refreshed.';return;}
      const status=write?response.status:response;
      if(action==='review'){if(this._backup&&(this._backup.plan_fingerprint!==response.plan_fingerprint||this._backup.approval_id!==response.approval_id))this._backup=null;this._plan=response;this._confirmed=false;}
      else if(this._plan&&['plan_fingerprint','approval_id','starts','expires','maintenance_enabled'].some(k=>this._plan[k]!==status[k])){this._plan=null;this._inspection=null;this._standby=null;this._backup=null;this._confirmed=false;}
      this._status=status;
      if(action==='backup_review')this._backup={state:response.result.slice('backup_review_'.length),plan_fingerprint:status.plan_fingerprint,approval_id:status.approval_id};
      this._notice=write?response.result.replaceAll('_',' '):'Server state refreshed. No operation was started by this read.';
      if(action==='approve'||action==='revoke')this._confirmed=false;
    }catch{
      if(generation!==this._generation)return;
      if(write)this._uncertain=true;
      this._plan=null;this._inspection=null;this._standby=null;this._backup=null;this._confirmed=false;
      this._notice='Request unavailable. Inspect server status before another action.';
    }finally{if(generation===this._generation){this._busy=false;this._pendingWrite=false;this._render();}}
  }
  _render(){
    if(!this.isConnected)return;
    if(!this.shadowRoot.firstChild){this.shadowRoot.innerHTML=TEMPLATE;
      for(const action of ['review','status','inspect','approve','advance','revoke','reconcile','standby','standby_status','backup_review','backup_status'])this.shadowRoot.getElementById(action).addEventListener('click',()=>this._act(action));
      this.shadowRoot.getElementById('confirm').addEventListener('change',e=>{this._confirmed=e.target.checked;this._render();});}
    for(const action of ['review','status','inspect','approve','advance','revoke','reconcile','standby','standby_status','backup_review','backup_status'])this.shadowRoot.getElementById(action).disabled=!this._allowed(action);
    const current=this._status?.components.find(row=>row.state!=='verified');
    this.shadowRoot.getElementById('advance').textContent=current?.state==='waiting'?'Check operation':current?.state==='verify'?'Verify app':this._status?.installation_observations_complete?'Verify installation':'Run next step';
    const plan=this._plan;this.shadowRoot.getElementById('details').hidden=!plan;
    const checkbox=this.shadowRoot.getElementById('confirm');checkbox.checked=this._confirmed;
    checkbox.disabled=!plan||!this._owner()||this._busy||this._uncertain||!this._activeWindow()||this._status?.consent_active===true;
    if(plan){
      this.shadowRoot.getElementById('window').textContent=!plan.maintenance_enabled?'Review only. No maintenance window is enabled.':`Window (UTC): ${new Date(plan.starts*1000).toISOString().replace('T',' ').replace('.000Z','')} — ${new Date(plan.expires*1000).toISOString().replace('T',' ').replace('.000Z','')}`;
      const list=this.shadowRoot.getElementById('changes');list.replaceChildren();
      for(const change of plan.changes){const li=document.createElement('li'),text=document.createElement('span'),state=document.createElement('span');
        text.textContent=`${LABELS[change.component]}: ${change.action.replaceAll('_',' ')} ${change.installed_version??'not installed'} → ${change.target_version}`;
        state.className='state';state.textContent=this._status?.components.find(r=>r.component===change.component)?.state??'unknown';li.append(text,state);list.append(li);}
      this.shadowRoot.getElementById('consent').textContent=!plan.maintenance_enabled?'App changes are disabled. A separately approved maintenance proposal is required.':this._status?.consent_active?'Consent is active. Each operation still requires server checks.':'No active consent for this plan.';
    }
    const inspection=this._inspection;
    const showInspection=!!plan&&inspection?.plan_fingerprint===plan.plan_fingerprint;
    this.shadowRoot.getElementById('inspection').hidden=!showInspection;
    if(showInspection){
      this.shadowRoot.getElementById('inspection-time').textContent=`Checked (UTC): ${new Date(inspection.observed_at*1000).toISOString().replace('T',' ').replace('.000Z','')}. Inspect again for a fresh snapshot.`;
      const rows=this.shadowRoot.getElementById('inspection-rows');rows.replaceChildren();
      for(const row of inspection.components){const li=document.createElement('li'),text=document.createElement('span'),state=document.createElement('span');
        text.textContent=`${LABELS[row.component]}: installed ${row.installed_version}; store ${row.store_version}${row.available?'':' (unavailable)'}`;
        state.className='state';state.textContent=row.configuration_matches_review?'Configuration matches review':'Configuration differs from review';
        const updates=document.createElement('span');updates.style.display='block';
        updates.textContent=row.auto_update?'Automatic updates on — blocks rollout':'Automatic updates off';
        state.append(updates);li.append(text,state);rows.append(li);}
    }
    this.shadowRoot.getElementById('standby-availability').textContent=this._status?.standby_available
      ? 'Maintenance requests require active owner consent.' : 'Worker maintenance controls are not configured.';
    const standbyRows=this.shadowRoot.getElementById('standby-rows');standbyRows.replaceChildren();
    if(plan&&this._standby?.plan_fingerprint===plan.plan_fingerprint){
      const phases={claimed:'Outcome unconfirmed',unknown:'Needs review',requested:'Request pending',held:'Workers reported stopped',failed:'Needs review'};
      for(const row of this._standby.components){const li=document.createElement('li'),name=document.createElement('span'),state=document.createElement('span');
        name.textContent=LABELS[row.account];state.className='state';
        const label=row.phase===null?'No request recorded':phases[row.phase];
        state.textContent=row.observed_now?label:row.phase===null?label:`Saved result: ${label}. Current status unavailable.`;
        li.append(name,state);standbyRows.append(li);}
    }
    const backupLabels={idle:'Ready to verify',running:'Verification is running. Check status for the result.',verified_copy:'Backup copy verified. Fresh update checks are still required.',cancelled:'Verification cancelled. Operator review is required before another attempt.',failed:'Verification failed. Operator review is required before another attempt.'};
    this.shadowRoot.getElementById('backup-state').textContent=!this._status?.backup_available?'Backup verification has not been configured.':this._backup?backupLabels[this._backup.state]:'Check status or start verification after approving the plan.';
    this.shadowRoot.getElementById('notice').textContent=this._uncertain?'A write outcome is uncertain. This view allows reads only; an operator must inspect the persisted outcome.':!this._canRead()?'An active administrator connection is required.':this._notice||'No plan loaded. Review is read-only; only the HA owner can approve maintenance.';
    clearTimeout(this._timer);
    if(plan?.maintenance_enabled){const boundary=Date.now()<plan.starts*1000?plan.starts*1000:plan.expires*1000;
      if(boundary>Date.now())this._timer=setTimeout(()=>this._render(),Math.min(boundary-Date.now()+20,2147483647));}
  }
}
customElements.define('wa-cloud-maintenance-review',MaintenanceReview);
