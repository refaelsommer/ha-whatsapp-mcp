import assert from 'node:assert/strict';
import test from 'node:test';
import { createInventoryReader } from '../../candidates/setup-admin/supervisor-read.mjs';

const roles = ['person-a', 'person-b', 'gateway'];
const bindings = () => Object.fromEntries(roles.map((role) => [role, { slug: `fixture_${role.replaceAll('-', '_')}`, repository: 'fixture_repo' }]));
function reply(packet) {
  const role = roles.find((name) => packet.endpoint.includes(bindings()[name].slug));
  return { ...bindings()[role], installed: true, available: true, version: '0.1.30', version_latest: '0.1.33', state: 'started', options: { token: 'PRIVATE_TOKEN' }, private: 'PRIVATE_DETAIL' };
}

test('only exact bound GETs and disclosure-limited result', async () => {
  const calls = [];
  const read = createInventoryReader(async (packet) => { calls.push(packet); return reply(packet); }, bindings());
  const result = await read();
  assert.deepEqual(calls.map((p) => p.endpoint), roles.flatMap((r) => [`/store/addons/${bindings()[r].slug}`, `/addons/${bindings()[r].slug}/info`]));
  for (const call of calls) {
    assert.deepEqual(Object.keys(call).sort(), ['endpoint', 'method', 'timeout', 'type']);
    assert.equal(call.method, 'get'); assert.equal(call.type, 'supervisor/api'); assert.ok(call.timeout > 0 && call.timeout <= 10);
  }
  assert.equal(JSON.stringify(result).includes('PRIVATE'), false);
  assert.equal(result.runtime_health_verified, false); assert.equal(result.execution_authorized, false);
});

test('copies bindings before any asynchronous work and handles uninstalled apps', async () => {
  const input = bindings(); const calls = [];
  const read = createInventoryReader(async (packet) => { calls.push(packet); return { ...reply(packet), installed: false }; }, input);
  input['person-a'].slug = 'unbound';
  const result = await read();
  assert.equal(calls.length, 3); assert.ok(calls.every((p) => !p.endpoint.includes('unbound')));
  assert.equal(result.components['person-a'].state, 'not_installed');
  assert.equal(result.components['person-a'].installed_version, null);
});

test('rejects invalid binding scope before I/O', () => {
  let calls = 0;
  for (const input of [{}, { ...bindings(), extra: {} }, { ...bindings(), 'person-b': bindings()['person-a'] }]) {
    assert.throws(() => createInventoryReader(() => { calls++; }, input));
  }
  assert.equal(calls, 0);
});

test('identity mismatch and backend errors are generic and cannot trigger retries', async () => {
  for (const response of [() => ({ ...reply({ endpoint: '/store/addons/fixture_person_a' }), repository: 'wrong' }), () => { throw new Error('PRIVATE_TOKEN'); }]) {
    let calls = 0;
    const read = createInventoryReader(async () => { calls++; return response(); }, bindings());
    await assert.rejects(read(), (e) => !e.message.includes('PRIVATE'));
    await assert.rejects(read()); assert.equal(calls, 1);
  }
});

test('no partial inventory after later app mismatch', async () => {
  let calls = 0;
  const read = createInventoryReader(async (packet) => { calls++; return { ...reply(packet), ...(calls === 4 ? { version: 'changed' } : {}) }; }, bindings());
  await assert.rejects(read()); assert.equal(calls, 4);
});

test('hung read expires without retry or further requests', async () => {
  let calls = 0;
  const read = createInventoryReader(() => { calls++; return new Promise(() => {}); }, bindings(), { budgetMs: 20 });
  await assert.rejects(read()); await assert.rejects(read()); assert.equal(calls, 1);
});

test('concurrent refresh is rejected while the original review can finish', async () => {
  let release;
  let calls = 0;
  const read = createInventoryReader(async (packet) => {
    calls++;
    if (calls === 1) await new Promise((resolve) => { release = resolve; });
    return reply(packet);
  }, bindings());
  const first = read(); await Promise.resolve();
  await assert.rejects(read()); release();
  assert.equal((await first).components.gateway.state, 'started'); assert.equal(calls, 6);
});

test('snapshots validated public scalars before awaiting another response', async () => {
  let previous;
  const read = createInventoryReader(async (packet) => {
    if (previous) { previous.installed = 'PRIVATE'; previous.available = 'PRIVATE'; }
    previous = reply(packet);
    return previous;
  }, bindings());
  const report = await read();
  assert.equal(JSON.stringify(report).includes('PRIVATE'), false);
  for (const row of Object.values(report.components)) { assert.equal(row.installed, true); assert.equal(row.available, true); }
});
