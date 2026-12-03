import assert from 'node:assert/strict';
import { PersistenceClient } from '../js/core/persistence-client.js';
let active = 'first', tokenRequests = 0;
const fakeFetch = async (url, opts = {}) => {
  if (url.endsWith('/api/db/token')) {
    tokenRequests++;
    return { ok: true, status: 200, json: async () => ({ token: active }) };
  }
  if (opts.headers?.['X-AURA-Data-Token'] !== active) return { ok: false, status: 401 };
  if (url.endsWith('/api/db/status')) return { ok: true, status: 200, json: async () => ({ ok: true }) };
  if (url.endsWith('/api/db/config')) return { ok: true, status: 200, json: async () => ({ config: { theme: 'gold' } }) };
  throw new Error(`unexpected ${url}`);
};
const client = new PersistenceClient({ fetchImpl: fakeFetch });
assert.equal(await client.isAvailable(), true);
assert.deepEqual(await client.loadConfig(), { theme: 'gold' });
assert.equal(tokenRequests, 1);
active = 'second';
const [a, b] = await Promise.all([client.loadConfig(), client.loadConfig()]);
assert.deepEqual(a, { theme: 'gold' });
assert.deepEqual(b, { theme: 'gold' });
assert.equal(tokenRequests, 2, 'concurrent requests share token refresh after restart');
console.log('PASS 6 FAIL 0');
