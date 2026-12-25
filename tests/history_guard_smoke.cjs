// Run with: node tests/history_guard_smoke.cjs
const {spawnSync} = require('node:child_process');
const {runInNewContext} = require('node:vm');
const assert = require('node:assert/strict');

const result = spawnSync('uv', ['run', 'python', '-c',
  'from incident_desk.api import DEMO_HTML; print(DEMO_HTML)'], {encoding: 'utf8'});
assert.equal(result.status, 0, result.stderr);
const source = result.stdout;
const start = source.indexOf('function safeQuestion(q)');
const end = source.indexOf('function showRecentQuestions()', start);
assert(start >= 0 && end > start);
const stored = new Map();
const localStorage = {
  getItem: key => stored.get(key) ?? null,
  setItem: (key, value) => stored.set(key, value),
};
const context = {localStorage, HISTORY_KEY: 'incident-desk-demo-questions-v1'};
runInNewContext(source.slice(start, end), context);
const allowed = 'Who owned checkout at 2:14 a.m. UTC on 1 March 2026?';
assert.equal(runInNewContext(`safeQuestion(${JSON.stringify(allowed)})`, context), true);
assert.equal(runInNewContext('safeQuestion("What does the checkout timeout runbook recommend?")', context), true);
for (const unsafe of ['checkout', 'What is your name?',
  'What is the restricted security note for checkout?',
  'Who owned checkout at 2:14 a.m. UTC on 1 March 2026? my secret is 123']) {
  assert.equal(runInNewContext(`safeQuestion(${JSON.stringify(unsafe)})`, context), false, unsafe);
}
stored.set('incident-desk-demo-questions-v1', JSON.stringify([allowed, 'secret note about checkout']));
const history = runInNewContext('readQuestions()', context);
assert.equal(history.length, 1);
assert.equal(history[0], allowed);
assert.equal(JSON.parse(stored.get('incident-desk-demo-questions-v1')).length, 1, 'unsafe old entry removed');
console.log('browser history allowlist and legacy-entry cleanup PASS');
