/** Fixed HA setup commands. No credentials, actor fields, browser storage or retries. */
const ROLES = ['person-a', 'person-b', 'gateway'];
const READ_ACTIONS = Object.freeze(['review', 'status', 'inspect', 'standby_status', 'backup_status']);
const WRITE_ACTIONS = Object.freeze(['approve', 'advance', 'revoke', 'reconcile', 'standby', 'backup_review']);
export const SETUP_ACTIONS = Object.freeze([...READ_ACTIONS, ...WRITE_ACTIONS]);
export const isSetupWrite = action => WRITE_ACTIONS.includes(action);
const REQUEST_TIMEOUT_MS = 30_000;
const MAX_WINDOW_SECONDS = 60 * 60;
const MAX_INSPECTION_AGE_SECONDS = 30;
const LAST_UTC_SECOND = 253402300799; // 9999-12-31 23:59:59 UTC

const STATES = new Set(['pending', 'claimed', 'waiting', 'verify', 'verified', 'unknown', 'failed']);
const RESULTS = new Set(['consent_recorded', 'consent_revoked', 'maintenance_approval_inactive',
  'maintenance_preconditions_unverified', 'component_verification_unavailable', 'component_verified',
  'installation_observations_complete', 'operation_requires_review', 'operation_status_unavailable',
  'operation_running', 'operation_succeeded', 'operation_failed', 'operation_outcome_unknown',
  'operation_submitted', 'reconciliation_not_applicable', 'reconciliation_evidence_unavailable',
  'target_observation_reconciled', 'standby_requests_recorded', 'standby_requires_review', 'backup_review_in_progress',
  'backup_review_running', 'backup_review_verified_copy', 'backup_review_cancelled', 'backup_review_failed']);
const STATUS = ['plan_fingerprint', 'approval_id', 'starts', 'expires', 'maintenance_enabled', 'consent_active',
  'standby_available', 'backup_available', 'components', 'installation_observations_complete', 'cloud_acceptance_verified'];
const keys = (v, names) => v !== null && typeof v === 'object' && !Array.isArray(v)
  && Object.keys(v).length === names.length && names.every(k => Object.hasOwn(v, k));
const fail = () => new Error('Setup request unavailable; inspect server status before another action');
const identifier = v => typeof v === 'string' && /^[A-Za-z0-9_-]{1,128}$/.test(v);
const version = v => typeof v === 'string' && /^[A-Za-z0-9][A-Za-z0-9_.+-]{0,127}$/.test(v);
function validate(value, review = false) {
  const fields = review ? [...STATUS, 'changes', 'fresh_execution_checks_required', 'whatsapp_scope_changed'] : STATUS;
  if (!keys(value, fields) || typeof value.plan_fingerprint !== 'string' || !/^[a-f0-9]{64}$/.test(value.plan_fingerprint)
      || !identifier(value.approval_id) || !Number.isSafeInteger(value.starts) || !Number.isSafeInteger(value.expires)
      || !(0 <= value.starts && value.starts < value.expires && value.expires <= LAST_UTC_SECOND && value.expires - value.starts <= MAX_WINDOW_SECONDS)
      || typeof value.maintenance_enabled !== 'boolean' || (!value.maintenance_enabled && value.consent_active === true)
      || typeof value.standby_available !== 'boolean' || typeof value.backup_available !== 'boolean' || typeof value.consent_active !== 'boolean' || typeof value.installation_observations_complete !== 'boolean'
      || value.cloud_acceptance_verified !== false || !Array.isArray(value.components) || value.components.length !== ROLES.length) throw fail();
  value.components.forEach((row, i) => {
    if (!keys(row, ['component', 'state']) || row.component !== ROLES[i] || !STATES.has(row.state)) throw fail();
  });
  if (value.installation_observations_complete !== value.components.every(row => row.state === 'verified')) throw fail();
  if (review) {
    if (value.fresh_execution_checks_required !== true || value.whatsapp_scope_changed !== false
        || !Array.isArray(value.changes) || value.changes.length !== ROLES.length) throw fail();
    value.changes.forEach((row, i) => {
      if (!keys(row, ['component', 'action', 'installed_version', 'target_version']) || row.component !== ROLES[i]
          || !['install', 'update', 'verify_existing'].includes(row.action) || !version(row.target_version)
          || !(row.installed_version === null || version(row.installed_version))) throw fail();
      const expected = row.installed_version === null ? 'install' : row.installed_version === row.target_version ? 'verify_existing' : 'update';
      if (row.action !== expected) throw fail();
    });
  }
  return JSON.parse(JSON.stringify(value));
}
function validateInspection(value, reviewed, clock) {
  if (!keys(value, ['result', 'plan_fingerprint', 'observed_at', 'components', 'execution_authorized',
    'cloud_acceptance_verified', 'fresh_execution_checks_required'])
      || value.result !== 'installation_inspection' || value.plan_fingerprint !== reviewed.plan_fingerprint
      || !Number.isSafeInteger(value.observed_at) || value.observed_at < 0 || !Number.isFinite(clock)
      || !(0 <= clock - value.observed_at && clock - value.observed_at <= MAX_INSPECTION_AGE_SECONDS)
      || value.execution_authorized !== false || value.cloud_acceptance_verified !== false
      || value.fresh_execution_checks_required !== true || !Array.isArray(value.components)
      || value.components.length !== ROLES.length) throw fail();
  value.components.forEach((row, i) => {
    if (!keys(row, ['component', 'installed_version', 'store_version', 'available', 'auto_update', 'configuration_matches_review'])
        || row.component !== ROLES[i] || !version(row.installed_version) || !version(row.store_version)
        || typeof row.available !== 'boolean' || typeof row.auto_update !== 'boolean' || typeof row.configuration_matches_review !== 'boolean') throw fail();
  });
  return JSON.parse(JSON.stringify(value));
}
function validateStandby(value, reviewed) {
  if (!keys(value, ['result','plan_fingerprint','components','live_barrier_verified','execution_authorized'])
      || value.result !== 'standby_status' || value.plan_fingerprint !== reviewed.plan_fingerprint
      || value.live_barrier_verified !== false || value.execution_authorized !== false
      || !Array.isArray(value.components) || value.components.length !== ROLES.length) throw fail();
  value.components.forEach((row,i) => {
    if (!keys(row,['result','account','phase','observed_now','live_barrier_verified','execution_authorized'])
        || row.account !== ROLES[i] || !['claimed','unknown','requested','held','failed',null].includes(row.phase)
        || !['standby_intent_missing','standby_status_unavailable','standby_status_recorded'].includes(row.result)
        || row.observed_now !== (row.result === 'standby_status_recorded')
        || (row.result === 'standby_intent_missing') !== (row.phase === null)
        || row.live_barrier_verified !== false || row.execution_authorized !== false) throw fail();
  });
  return JSON.parse(JSON.stringify(value));
}
export const samePlan = (a, b) => ['plan_fingerprint', 'approval_id', 'starts', 'expires', 'maintenance_enabled'].every(k => a[k] === b[k]);
function validateBackup(value, reviewed) {
  if (!keys(value,['state','execution_authorized','recovery_verified','restart_requires_review','plan_fingerprint','approval_id'])
      || !['idle','running','verified_copy','cancelled','failed'].includes(value.state)
      || value.plan_fingerprint !== reviewed.plan_fingerprint || value.approval_id !== reviewed.approval_id
      || value.execution_authorized !== false || value.recovery_verified !== false || value.restart_requires_review !== true) throw fail();
  return {...value};
}

export function createSetupCoordinator(callWS, { canRead, canWrite, now = () => Date.now() / 1000, timeoutMs = REQUEST_TIMEOUT_MS } = {}) {
  if (typeof callWS !== 'function' || typeof canRead !== 'function' || typeof canWrite !== 'function'
      || typeof now !== 'function' || !Number.isFinite(timeoutMs) || timeoutMs <= 0 || timeoutMs > REQUEST_TIMEOUT_MS) throw fail();
  let reviewed = null, busy = false, uncertain = false, closed = false;
  async function call(action) {
    const write = isSetupWrite(action);
    if (action === 'inspect' && !reviewed) throw fail();
    if (['standby','standby_status'].includes(action) && reviewed?.standby_available !== true) throw fail();
    if (['backup_review','backup_status'].includes(action) && reviewed?.backup_available !== true) throw fail();
    if (action === 'backup_review' && (reviewed?.consent_active !== true
        || reviewed.components.some(row => row.state !== 'pending'))) throw fail();
    if (action === 'standby' && (reviewed?.consent_active !== true
        || reviewed.components.some(row => ['claimed','waiting','unknown','failed'].includes(row.state)))) throw fail();
    if (closed || busy || canRead() !== true || (write && (uncertain || canWrite() !== true || reviewed?.maintenance_enabled !== true))) throw fail();
    const bound = reviewed && { ...reviewed };
    if (write && action !== 'revoke') {
      const clock = now();
      if (!Number.isFinite(clock) || !(bound.starts <= clock && clock < bound.expires)) throw fail();
    }
    busy = true;
    let timer, sent = false;
    try {
      const packet = { type: `whatsapp_cloud_setup/${action}` };
      if (write) Object.assign(packet, { plan_fingerprint: bound.plan_fingerprint, approval_id: bound.approval_id });
      const response = await Promise.race([
        Promise.resolve().then(() => {
          if (closed || canRead() !== true || (write && canWrite() !== true)) throw fail();
          sent = true; return callWS(packet);
        }),
        new Promise((_, reject) => { timer = setTimeout(() => reject(fail()), timeoutMs); }),
      ]);
      if (closed || canRead() !== true || (write && canWrite() !== true)) throw fail();
      if (action === 'inspect') return validateInspection(response, bound, now());
      if (action === 'standby_status') return validateStandby(response, bound);
      if (action === 'backup_status') return validateBackup(response, bound);
      if (write) {
        if (!keys(response, ['result', 'status']) || !RESULTS.has(response.result)) throw fail();
        const status = validate(response.status);
        if (!samePlan(bound, status)) throw fail();
        reviewed = JSON.parse(JSON.stringify({ ...reviewed, ...status }));
        return { result: response.result, status };
      }
      const status = validate(response, action === 'review');
      if (action === 'review') reviewed = JSON.parse(JSON.stringify(status));
      else if (reviewed && !samePlan(reviewed, status)) reviewed = null;
      else if (reviewed) reviewed = JSON.parse(JSON.stringify({ ...reviewed, ...status }));
      return status;
    } catch {
      reviewed = null;
      // A timed-out/error write may still be running server-side. Read calls
      // remain possible, but this client cannot issue another write afterward.
      if (write && sent) uncertain = true;
      throw fail();
    } finally { clearTimeout(timer); busy = false; }
  }
  const commands = Object.fromEntries(SETUP_ACTIONS.map(action => [action, () => call(action)]));
  return Object.freeze({
    ...commands,
    close() {
      closed = true;
      reviewed = null;
    },
  });
}
