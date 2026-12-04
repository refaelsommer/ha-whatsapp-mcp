import { createInventoryReader } from './supervisor-read.mjs';
import './maintenance-panel.mjs';

const ROLES = [['person-a', 'Person A'], ['person-b', 'Person B'], ['gateway', 'Cloud gateway']];
const STATES = { started: 'Started', stopped: 'Stopped', error: 'Error', unknown: 'Unknown', not_installed: 'Not installed' };
const TEMPLATE = `
<style>
:host{display:block;color:#18343d;background:#f4f7f8;min-height:100%;font:16px/1.5 system-ui,sans-serif}*{box-sizing:border-box}
main{max-width:1140px;margin:auto;padding:40px 28px}h1{font-size:clamp(28px,5vw,40px);line-height:1.15;margin:0 0 16px}h2{font-size:21px;margin:0 0 16px}p{margin:0 0 14px}.intro{max-width:750px;color:#526c75}
.toolbar{display:flex;align-items:center;gap:16px;flex-wrap:wrap;margin:26px 0}button{border:0;border-radius:9px;padding:12px 20px;font:inherit;font-weight:650;background:#235e72;color:white;cursor:pointer}button:disabled{opacity:.55;cursor:default}button:focus-visible{outline:3px solid #448fbb;outline-offset:4px}
#notice{flex:1;min-width:220px;margin:0;color:#526c75}.grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:18px}.card,.limits{background:white;border:1px solid #d5e1e5;border-radius:14px;padding:24px;min-width:0}.state{font-size:24px;font-weight:650;margin:18px 0}dl{margin:0}dt{font-size:13px;color:#526c75;margin-top:14px}dd{margin:3px 0 0;overflow-wrap:anywhere}.limits{margin-top:22px}.limits p:last-child{margin-bottom:0}footer{margin-top:20px;font-size:13px;color:#526c75}
@media(max-width:760px){main{padding:24px 16px}.grid{grid-template-columns:1fr}.card,.limits{padding:20px}#notice{min-width:0;flex-basis:100%}}
</style>
<main><h1>WhatsApp cloud setup</h1><p class="intro">Review Person A, Person B and the cloud gateway in one place. This page reads Home Assistant app inventory when you choose to refresh.</p>
<div class="toolbar"><button id="refresh" type="button">Refresh inventory</button><p id="notice" role="status" aria-live="polite"></p></div>
<div class="grid" id="cards"></div>
<section class="limits"><h2>What this review establishes</h2><p>App versions, store availability and reported running state.</p><p>WhatsApp connectivity, image integrity, recipient permissions and cloud acceptance need their own verified checks. Installation and upgrades require a separately approved plan.</p></section>
<div id="maintenance"></div>
<footer>Read-only inventory. Private options, credentials and chat identities are not displayed.</footer></main>`;

export class WhatsAppSetupReview extends HTMLElement {
  constructor() {
    super(); this.attachShadow({ mode: 'open' });
    this._generation = 0; this._busy = false; this._report = null; this._notice = '';
  }
  set hass(value) {
    const previous = this._hass;
    const before = this._context(previous);
    this._hass = value;
    if (before !== this._context(value) || previous?.connection !== value?.connection || previous?.callWS !== value?.callWS) this._reset();
    this._render();
  }
  set panel(value) { this._panel = value; this._reset(); this._render(); }
  set narrow(_) { this._render(); }
  connectedCallback() { this._render(); }
  disconnectedCallback() { this._reset(); }
  _context(hass) { return JSON.stringify([hass?.user?.id ?? null, hass?.user?.is_admin === true, hass?.connection?.connected !== false]); }
  _reset() { this.shadowRoot.querySelector('wa-cloud-maintenance-review')?._reset(); this._generation++; this._report = null; this._notice = ''; this._busy = false; }
  _canRead() { return this.isConnected && this._hass?.user?.is_admin === true && this._hass?.connection?.connected !== false && typeof this._hass?.callWS === 'function'; }
  async _refresh() {
    if (!this._canRead() || this._busy) return;
    const generation = this._generation;
    this._busy = true; this._report = null; this._notice = 'Reading the three bound apps…'; this._render();
    try {
      const callWS = this._hass.callWS.bind(this._hass);
      const read = createInventoryReader((packet) => {
        if (generation !== this._generation || !this._canRead()) throw new Error('Review context changed');
        return callWS(packet);
      }, this._panel?.config?.bindings);
      const report = await read();
      if (generation !== this._generation || !this._canRead()) return;
      this._report = report; this._notice = `Inventory read at ${new Date(report.observed_at * 1000).toLocaleTimeString()}. WhatsApp connectivity needs separate verification.`;
    } catch {
      if (generation !== this._generation) return;
      this._notice = 'Review unavailable. Check the account bindings and admin connection.';
    } finally {
      if (generation === this._generation) { this._busy = false; this._render(); }
    }
  }
  _render() {
    if (!this.isConnected) return;
    if (!this.shadowRoot.firstChild) {
      this.shadowRoot.innerHTML = TEMPLATE;
      this.shadowRoot.getElementById('refresh').addEventListener('click', () => this._refresh());
    }
    const button = this.shadowRoot.getElementById('refresh');
    button.disabled = !this._canRead() || this._busy;
    button.textContent = this._busy ? 'Reading…' : 'Refresh inventory';
    const host = this.shadowRoot.getElementById('maintenance');
    if (this._panel?.config?.coordinator_enabled === true) {
      if (!host.firstChild) host.append(document.createElement('wa-cloud-maintenance-review'));
      host.firstChild.hass = this._hass;
    } else host.replaceChildren();
    this.shadowRoot.getElementById('notice').textContent = !this._canRead()
      ? 'An active Home Assistant administrator connection is required.'
      : this._notice || 'Ready for an explicit read-only refresh.';
    const cards = this.shadowRoot.getElementById('cards');
    cards.replaceChildren();
    for (const [role, label] of ROLES) {
      const card = document.createElement('section'); card.className = 'card';
      const title = document.createElement('h2'); title.textContent = label; card.append(title);
      const row = this._report?.components[role];
      const state = document.createElement('p'); state.className = 'state'; state.textContent = row ? STATES[row.state] : 'Not checked'; card.append(state);
      const list = document.createElement('dl');
      for (const [name, value] of [['Installed version', row?.installed_version ?? '—'], ['Store version', row?.store_version ?? '—'], ['Store availability', row ? (row.available ? 'Available' : 'Unavailable') : 'Not checked']]) {
        const term = document.createElement('dt'); term.textContent = name;
        const detail = document.createElement('dd'); detail.textContent = value;
        list.append(term, detail);
      }
      card.append(list); cards.append(card);
    }
  }
}
customElements.define('wa-cloud-setup-review', WhatsAppSetupReview);
