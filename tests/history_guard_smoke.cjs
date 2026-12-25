const {spawnSync} = require('node:child_process');
const {runInNewContext} = require('node:vm');
const assert = require('node:assert/strict');

const result = spawnSync('uv', ['run', 'python', '-c',
  'from incident_desk.api import DEMO_HTML; print(DEMO_HTML)'], {encoding: 'utf8'});
assert.equal(result.status, 0, result.stderr);
const source = result.stdout;
const start = source.indexOf('function sessionToken()');
const end = source.indexOf('function currentPersona()', start);
assert(start >= 0 && end > start);
const stored = new Map([['incident-desk-demo-questions-v1', '["legacy"]']]);
const localStorage = {
  getItem: key => stored.get(key) ?? null,
  setItem: (key, value) => stored.set(key, value),
  removeItem: key => stored.delete(key),
};
let counter = 0;
const crypto = {
  getRandomValues: bytes => {
    counter += 1;
    for (let i = 0; i < bytes.length; i += 1) bytes[i] = counter;
    return bytes;
  },
};
const context = {
  localStorage, crypto,
  SESSION_KEY: 'incident-desk-demo-session-v1',
  LEGACY_HISTORY_KEY: 'incident-desk-demo-questions-v1',
};
runInNewContext(source.slice(start, end), context);
const first = runInNewContext('sessionToken()', context);
assert.match(first, /^[A-Za-z0-9_-]{24,128}$/);
assert.equal(stored.has('incident-desk-demo-questions-v1'), false, 'legacy question history removed');
assert.equal(runInNewContext('sessionHeaders()["X-Demo-Session"]', context), first);
assert.equal(runInNewContext('sessionToken()', context), first);
stored.set('incident-desk-demo-session-v1', 'too-short');
const second = runInNewContext('sessionToken()', context);
assert.notEqual(second, 'too-short');
assert.match(second, /^[A-Za-z0-9_-]{24,128}$/);
console.log('browser session token and legacy-history cleanup PASS');
