/** Bound, read-only HA frontend inventory. No tokens, discovery or mutation API.
 * The caller supplies its authenticated hass.callWS binding. Server-side HA
 * admin checks remain authoritative; this module does not establish authority.
 */
const ROLES = Object.freeze(['person-a', 'person-b', 'gateway']);
const ID = /^[A-Za-z0-9_-]{1,128}$/;
const VERSION = /^[A-Za-z0-9][A-Za-z0-9_.+-]{0,127}$/;
const STATES = new Set(['started', 'stopped', 'error', 'unknown']);
const error = () => new Error('Bound setup inventory unavailable; review the connection and bindings');
const object = (value) => value !== null && typeof value === 'object' && !Array.isArray(value);
const keys = (value, expected) => object(value) && Object.keys(value).length === expected.length && expected.every((key) => Object.hasOwn(value, key));
const version = (value) => { if (typeof value !== 'string' || !VERSION.test(value)) throw error(); return value; };

export function createInventoryReader(callWS, bindings, { budgetMs = 30000 } = {}) {
  if (typeof callWS !== 'function' || !keys(bindings, ROLES) || !Number.isFinite(budgetMs) || budgetMs <= 0 || budgetMs > 30000) throw error();
  const bound = new Map();
  for (const role of ROLES) {
    const item = bindings[role];
    if (!keys(item, ['slug', 'repository']) || !['slug', 'repository'].every((key) => typeof item[key] === 'string' && ID.test(item[key]))) throw error();
    bound.set(role, Object.freeze({ slug: item.slug, repository: item.repository }));
  }
  if (new Set([...bound.values()].map((item) => item.slug)).size !== 3) throw error();
  let busy = false;
  let failed = false;
  return async function readInventory() {
    if (busy || failed) throw error();
    busy = true;
    const started = performance.now();
    const remaining = () => {
      const elapsed = performance.now() - started;
      if (!(elapsed >= 0 && elapsed < budgetMs)) throw error();
      return budgetMs - elapsed;
    };
    const fetch = async (binding, endpoint) => {
      const timeout = Math.min(10000, remaining());
      let timer;
      try {
        // Core's supervisor/api returns data directly, not a REST result wrapper.
        const value = await Promise.race([
          Promise.resolve().then(() => callWS({ type: 'supervisor/api', endpoint, method: 'get', timeout: timeout / 1000 })),
          new Promise((_, reject) => { timer = setTimeout(() => reject(error()), timeout); }),
        ]);
        remaining();
        if (!object(value) || value.slug !== binding.slug || value.repository !== binding.repository) throw error();
        return value;
      } finally { clearTimeout(timer); }
    };
    try {
      const components = {};
      for (const role of ROLES) {
        const binding = bound.get(role);
        const store = await fetch(binding, `/store/addons/${binding.slug}`);
        const isInstalled = store.installed;
        const available = store.available;
        if (typeof isInstalled !== 'boolean' || typeof available !== 'boolean') throw error();
        const offered = version(store.version_latest);
        let installed = null;
        let state = 'not_installed';
        if (isInstalled) {
          installed = version(store.version);
          const info = await fetch(binding, `/addons/${binding.slug}/info`);
          if (info.version !== installed || info.version_latest !== offered || !STATES.has(info.state)) throw error();
          state = info.state;
        }
        components[role] = { installed: isInstalled, installed_version: installed, store_version: offered, available, state };
      }
      remaining();
      return { observed_at: Math.floor(Date.now() / 1000), components, source_authenticated: false,
        immutable_images_verified: false, configuration_preservation_verified: false,
        runtime_health_verified: false, execution_authorized: false };
    } catch {
      // A timed-out read may still be pending in HA. No automatic retries or
      // further calls through this reader; an explicit new review is required.
      failed = true;
      throw error();
    } finally { busy = false; }
  };
}
