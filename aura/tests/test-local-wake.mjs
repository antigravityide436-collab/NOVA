// Regression tests for the local Python wake-service event contract.
import assert from 'node:assert/strict';
import { bus, EV } from '../js/core/bus.js';
import { config } from '../js/core/config.js';
import { WakeWordEngine } from '../js/voice/wake-word-engine.js';

const originalFetch = globalThis.fetch;
const originalSetTimeout = globalThis.setTimeout;
const originalClearTimeout = globalThis.clearTimeout;
const savedWake = config.get('wakeWordEnabled');
const calls = [];
const timers = [];
const events = [];
let pollCount = 0;
const off = bus.on(EV.WAKE_WORD, event => events.push(event));

globalThis.setTimeout = fn => { timers.push(fn); return timers.length; };
globalThis.clearTimeout = () => {};
globalThis.fetch = async (url, opts) => {
  calls.push({ url, opts });
  if (url === '/api/voice/token') return { ok: true, json: async () => ({ token: 'voice-token' }) };
  assert.equal(opts.headers['X-AURA-Voice-Token'], 'voice-token');
  pollCount++;
  if (pollCount === 3) return { ok: false, status: 401 };
  return { ok: true, status: 200, json: async () => ({ ok: true, event: {
    type: 'wake_detected', phrase: 'Hey Nova', command: 'status', score: 0.9,
  } }) };
};
const flush = () => new Promise(resolve => setImmediate(resolve));

try {
  config.set('wakeWordEnabled', false);
  const engine = new WakeWordEngine();
  await flush();
  assert.equal(events.length, 0, 'disabled wake must not emit a command');
  assert.equal(pollCount, 1);

  config.set('wakeWordEnabled', true);
  timers.shift()();
  await flush();
  assert.equal(events.length, 1, 'enabled wake emits one event');
  assert.equal(events[0].matched, 'Hey Nova');
  assert.equal(events[0].command, 'status');

  timers.shift()(); // server restart rejects old token
  await flush();
  timers.shift()(); // fetch a fresh token and resume
  await flush();
  assert.equal(calls.filter(c => c.url === '/api/voice/token').length, 2);
  assert.equal(events.length, 2);

  const count = calls.length;
  await engine.destroy();
  timers.shift()?.();
  await flush();
  assert.equal(calls.length, count, 'destroy stops polling');
  assert.equal(engine._localPollAbort.signal.aborted, true);
  console.log('PASS 9  FAIL 0');
} finally {
  off();
  config.set('wakeWordEnabled', savedWake);
  globalThis.fetch = originalFetch;
  globalThis.setTimeout = originalSetTimeout;
  globalThis.clearTimeout = originalClearTimeout;
}
