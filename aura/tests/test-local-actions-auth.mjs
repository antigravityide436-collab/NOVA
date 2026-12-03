// Regression: host token denial must not look like disabled actions or leave a stale token.
import assert from 'node:assert/strict';
import { LocalActions } from '../js/actions/local-actions.js';

const originalFetch = globalThis.fetch;
let mode = 'denied';
globalThis.fetch = async (url) => {
  if (url === '/api/status') return { ok: true, json: async () => ({ actionsEnabled: true, os: 'Windows' }) };
  if (url === '/api/token') return { ok: mode === 'ok', json: async () => mode === 'ok'
    ? { ok: true, token: 'host-token' }
    : { ok: false, message: 'Host actions require localhost.' } };
  if (url === '/api/apps') return { ok: true, json: async () => ({ apps: [] }) };
  throw new Error(`Unexpected request: ${url}`);
};
try {
  const actions = new LocalActions();
  assert.equal(await actions.init(), false);
  assert.match(actions.disabledReason, /localhost/);
  assert.equal(actions.available, false);
  mode = 'ok';
  assert.equal(await actions.init(), true);
  assert.equal(actions.token, 'host-token');
  mode = 'denied';
  assert.equal(await actions.init(), false);
  assert.equal(actions.token, null);
  assert.equal(actions.available, false);
  console.log('PASS 8  FAIL 0');
} finally {
  globalThis.fetch = originalFetch;
}
