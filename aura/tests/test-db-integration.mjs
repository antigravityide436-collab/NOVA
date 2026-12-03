// Exercise the real frontend persistence client and SQLite server, using only
// an isolated temporary database and no desktop actions or hardware.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import net from 'node:net';

const temp = await mkdtemp(join(tmpdir(), 'aura-db-integration-'));
const port = await new Promise((resolve, reject) => {
  const s = net.createServer();
  s.on('error', reject);
  s.listen(0, '127.0.0.1', () => { const p = s.address().port; s.close(() => resolve(p)); });
});
const server = spawn('python3', ['-u', '-c',
  `import serve\ns=serve.ThreadedHTTPServer(('127.0.0.1',${port}),serve.Handler)\ns.serve_forever()`],
  { cwd: process.cwd(), env: { ...process.env, AURA_DATA_DIR: temp, AURA_DB_PATH: join(temp, 'test.db') }, stdio: 'ignore' });
const originalFetch = globalThis.fetch;
const base = `http://127.0.0.1:${port}`;
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
try {
  let ready = false;
  for (let i = 0; i < 100 && !ready; i++) {
    if (server.exitCode !== null) throw new Error('server exited during startup');
    try { ready = (await originalFetch(`${base}/api/status`)).ok; } catch { await delay(50); }
  }
  assert(ready, 'isolated server started');
  globalThis.fetch = (url, opts) => originalFetch(new URL(url, base), opts);
  const { ConversationMemory, PreferenceMemory, KnowledgeMemory } = await import('../js/memory/memory-manager.js');
  const first = new ConversationMemory();
  await first.load();
  const user = first.addUser('first message');
  const answer = first.addAssistant('original answer');
  await first.storage._writes;
  assert(await first.edit(ConversationMemory.idOf(user), 'edited first message'));
  assert(await first.pin(ConversationMemory.idOf(user), true));
  assert(await first.remove(ConversationMemory.idOf(answer)));
  const restored = new ConversationMemory();
  assert(await restored.load());
  assert.equal(restored.all().length, 1);
  assert.equal(restored.all()[0].content, 'edited first message');
  assert.equal(restored.all()[0].pinned, true);
  await restored.clear();
  const empty = new ConversationMemory();
  await empty.load();
  assert.equal(empty.all().length, 0);

  const prefs = new PreferenceMemory();
  await prefs.load();
  await prefs.set('example', 'value');
  assert(await prefs.remove('example'));
  const prefsAgain = new PreferenceMemory();
  await prefsAgain.load();
  assert.equal(prefsAgain.has('example'), false);
  await prefsAgain.set('clear-test', 'value');
  await prefsAgain.clear();
  const prefsCleared = new PreferenceMemory();
  await prefsCleared.load();
  assert.equal(prefsCleared.has('clear-test'), false);

  const knowledge = new KnowledgeMemory();
  await knowledge.load();
  await knowledge.learn({ id: 'doc-test', text: 'An isolated test fact' });
  assert(await knowledge.forget('doc-test'));
  const knowledgeAgain = new KnowledgeMemory();
  await knowledgeAgain.load();
  assert.equal((await knowledgeAgain.all()).length, 0);
  await knowledgeAgain.learn({ id: 'doc-clear', text: 'Another isolated test fact' });
  await knowledgeAgain.clear();
  const knowledgeCleared = new KnowledgeMemory();
  await knowledgeCleared.load();
  assert.equal((await knowledgeCleared.all()).length, 0);
  console.log('PASS 15 FAIL 0');
} finally {
  globalThis.fetch = originalFetch;
  server.kill('SIGTERM');
  if (server.exitCode === null) await new Promise(resolve => server.once('exit', resolve));
  await rm(temp, { recursive: true, force: true });
}
