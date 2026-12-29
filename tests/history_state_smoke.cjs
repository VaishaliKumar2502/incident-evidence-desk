const {spawnSync} = require('node:child_process');
const {runInNewContext} = require('node:vm');
const assert = require('node:assert/strict');

const result = spawnSync('uv', ['run', 'python', '-c',
  'from incident_desk.api import DEMO_HTML; print(DEMO_HTML)'], {encoding: 'utf8'});
assert.equal(result.status, 0, result.stderr);
const html = result.stdout;
const scriptStart = html.indexOf('<script>') + '<script>'.length;
const scriptEnd = html.lastIndexOf('</script>');
assert(scriptStart > 0 && scriptEnd > scriptStart);
const scriptSource = html.slice(scriptStart, scriptEnd);

const SESSION_KEY = 'incident-desk-demo-session-v1';
const ACTIVE_KEY = 'incident-desk-demo-active-v1';
const FIXED_TOKEN = 's'.repeat(32);

function makeElement(tag = 'div', id = null) {
  const listeners = {};
  return {
    tagName: String(tag).toUpperCase(),
    id,
    children: [],
    style: {},
    className: '',
    textContent: '',
    value: '',
    type: '',
    disabled: false,
    open: false,
    scrollTop: 0,
    scrollHeight: 0,
    attributes: {},
    _listeners: listeners,
    setAttribute(k, v) { this.attributes[k] = String(v); },
    getAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attributes, k) ? this.attributes[k] : null; },
    removeAttribute(k) { delete this.attributes[k]; },
    appendChild(child) { this.children.push(child); child.parentNode = this; return child; },
    replaceChildren(...nodes) { this.children = []; for (const n of nodes) this.appendChild(n); },
    addEventListener(ev, fn) { (listeners[ev] || (listeners[ev] = [])).push(fn); },
    fireSync(ev, extra = {}) {
      for (const fn of (listeners[ev] || []).slice()) {
        fn({target: this, preventDefault() {}, ...extra});
      }
    },
    focus() {},
    showModal() { this.open = true; },
    close() { this.open = false; },
  };
}

function walk(node, visit) {
  visit(node);
  for (const child of node.children || []) walk(child, visit);
}

function deepText(node) {
  let text = node.textContent || '';
  for (const child of node.children || []) text += ' ' + deepText(child);
  return text;
}

function findAll(node, predicate) {
  const out = [];
  walk(node, n => { if (predicate(n)) out.push(n); });
  return out;
}

function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((res, rej) => { resolve = res; reject = rej; });
  return {promise, resolve, reject};
}

function jsonResponse(body, status = 200) {
  return {ok: status >= 200 && status < 300, status, async json() { return body; }};
}

async function flush(rounds = 6) {
  for (let i = 0; i < rounds; i += 1) await new Promise(r => setTimeout(r, 0));
}

function makeHarness({localStorageMap, initialPersona = 'on_call_engineer', routeFetch}) {
  const stored = localStorageMap || new Map();
  const elements = new Map();
  const ids = new Set([...scriptSource.matchAll(/\$\('([^']+)'\)/g)].map(m => m[1]));
  for (const id of ids) elements.set(id, makeElement('div', id));
  elements.get('demo_persona').value = initialPersona;
  elements.get('question').value = '';
  elements.get('askBtn').textContent = 'Send';

  const fetchCalls = [];
  const document = {
    createElement: tag => makeElement(tag),
    createTextNode: text => ({tagName: '#text', nodeType: 3, textContent: String(text), children: []}),
    getElementById: id => {
      if (!elements.has(id)) elements.set(id, makeElement('div', id));
      return elements.get(id);
    },
  };
  const localStorage = {
    getItem: k => (stored.has(k) ? stored.get(k) : null),
    setItem: (k, v) => { stored.set(k, String(v)); },
    removeItem: k => { stored.delete(k); },
  };
  let counter = 0;
  const crypto = {
    getRandomValues: bytes => {
      counter += 7;
      for (let i = 0; i < bytes.length; i += 1) bytes[i] = (counter + i) % 256;
      return bytes;
    },
  };
  const sandbox = {
    document,
    localStorage,
    crypto,
    AbortController,
    fetch: (url, opts = {}) => {
      const call = {url: String(url), opts: {...opts}, index: fetchCalls.length};
      fetchCalls.push(call);
      return Promise.resolve(routeFetch(call.url, call.opts, call));
    },
    console,
  };
  runInNewContext(scriptSource, sandbox);
  const h = {
    sandbox,
    elements,
    fetchCalls,
    stored,
    $: id => elements.get(id),
    eval: expr => runInNewContext(expr, sandbox),
    callsMatching: (pred) => fetchCalls.filter(c => pred(c.url, c.opts)),
    getPath: (convId, persona) => `/conversations/${convId}?persona=${persona}`,
  };
  return h;
}

function makeItem(id, overrides = {}) {
  return {
    conversation_id: id,
    persona: 'on_call_engineer',
    first_question: 'Who owned checkout?',
    message_count: 2,
    preview: 'Team Blue owned checkout.',
    pending_missing: null,
    created_at: '2026-03-01T02:14:03+00:00',
    updated_at: '2026-03-01T02:14:09+00:00',
    ...overrides,
  };
}

function makeConversation(id, persona, messages, extra = {}) {
  return {conversation_id: id, persona, messages, context: {}, pending_question: null, pending_missing: null, ...extra};
}

function makeMsg(seq, role, content, extra = {}) {
  return {seq, message_id: seq, role, content, citations: [], claims: [], outcome: role === 'assistant' ? 'ANSWERED' : null,
    complete: true, basis: role === 'assistant' ? {revision_id: 1} : {}, diagnostics: {}, ...extra};
}

function listRequests(h) {
  return h.callsMatching(url => url.startsWith('/conversations?'));
}

async function testLoadRestoresOnlyRememberedAccessible() {
  const activeKey = JSON.stringify({token: FIXED_TOKEN, conversation_id: 'conv-b', persona: 'on_call_engineer'});
  const localStorageMap = new Map([[SESSION_KEY, FIXED_TOKEN], [ACTIVE_KEY, activeKey]]);
  const h = makeHarness({
    localStorageMap,
    routeFetch: (url) => {
      if (url.includes('/metrics')) return jsonResponse({requests_total: 0, recent_events: []});
      if (url.startsWith('/conversations?')) {
        return jsonResponse({conversations: [
          makeItem('conv-a', {message_count: 4, first_question: 'Same question', preview: 'A latest'}),
          makeItem('conv-b', {message_count: 6, first_question: 'Same question', preview: 'B latest'}),
          makeItem('conv-empty', {message_count: 0, first_question: 'Empty screen'}),
        ]});
      }
      if (url.startsWith('/conversations/conv-b?')) {
        return jsonResponse(makeConversation('conv-b', 'on_call_engineer', [
          makeMsg(1, 'user', 'Same question'),
          makeMsg(2, 'assistant', 'Answer from B only', {diagnostics: {request_id: 'req-b', duration_ms: 5}}),
        ]));
      }
      throw new Error('Unexpected fetch ' + url);
    },
  });

  assert.notEqual(h.$('restoringStatus').textContent, '', 'restoring indicator visible before fetch resolves');
  assert.equal(h.$('askBtn').disabled, true, 'ask disabled while restoring on load');
  assert.equal(h.callsMatching(url => url.includes('POST')).length, 0, 'load never POSTs to create an empty conversation');
  await flush();

  assert.equal(h.eval('activeConversationId'), 'conv-b');
  assert.equal(h.$('restoringStatus').textContent, '');
  assert.equal(h.$('askBtn').disabled, false);
  assert(deepText(h.$('claims')).includes('Answer from B only'));
  assert(!deepText(h.$('claims')).includes('Answer from A'));
  const buttons = h.$('conversationList').children.filter(el => el.tagName === 'BUTTON');
  assert.deepEqual(buttons.map(b => b.getAttribute('data-conversation-id')), ['conv-a', 'conv-b']);
  assert.equal(buttons[0].children[0].textContent, buttons[1].children[0].textContent, 'same starting title is not deduped');
  assert(deepText(buttons[0]).includes('A latest') && deepText(buttons[0]).includes('4 messages'));
  assert(deepText(buttons[1]).includes('B latest') && deepText(buttons[1]).includes('6 messages'));
  assert(deepText(buttons[0]).includes('2:14:03 a.m. UTC on 1 March 2026'), deepText(buttons[0]));
  assert(h.$('historyScopeNote').textContent.includes('On-call engineer'));
  assert(h.callsMatching((url, opts) => url === '/conversations' && opts.method === 'POST').length === 0);
  console.log('PASS load: restoring indicator, restores only remembered active ID, own row metadata/IDs');
}

async function testLoadNeverFallsBackToFirstItem() {
  const localStorageMap = new Map([
    [SESSION_KEY, FIXED_TOKEN],
    [ACTIVE_KEY, JSON.stringify({token: FIXED_TOKEN, conversation_id: 'conv-secret', persona: 'security_reviewer'})],
  ]);
  const h = makeHarness({
    localStorageMap,
    routeFetch: (url) => {
      if (url.includes('/metrics')) return jsonResponse({requests_total: 0, recent_events: []});
      if (url.startsWith('/conversations?')) return jsonResponse({conversations: [makeItem('conv-a')]});
      throw new Error('Unexpected fetch ' + url);
    },
  });
  await flush();
  assert.equal(h.eval('activeConversationId'), null);
  assert.equal(h.$('claims').children.length, 0);
  assert.equal(h.stored.has(ACTIVE_KEY), false);
  assert.equal(h.callsMatching(url => url.startsWith('/conversations/')).length, 0, 'never fetches items[0] as fallback');
  assert.equal(h.callsMatching((url, opts) => url === '/conversations' && opts.method === 'POST').length, 0);

  const emptySaved = new Map([[SESSION_KEY, FIXED_TOKEN]]);
  const h2 = makeHarness({
    localStorageMap: emptySaved,
    routeFetch: (url) => {
      if (url.includes('/metrics')) return jsonResponse({requests_total: 0, recent_events: []});
      if (url.startsWith('/conversations?')) return jsonResponse({conversations: [makeItem('conv-a')]});
      throw new Error('Unexpected fetch ' + url);
    },
  });
  await flush();
  assert.equal(h2.eval('activeConversationId'), null);
  assert.equal(h2.$('claims').children.length, 0, 'refresh with no remembered active stays a clean new screen, not items[0]');
  assert.equal(h2.callsMatching(url => url.startsWith('/conversations/')).length, 0);
  console.log('PASS load: never falls back to items[0]; refresh without remembered active stays new');
}

async function testNewQuestionAndRefreshWithoutSending() {
  const localStorageMap = new Map();
  const h = makeHarness({
    localStorageMap,
    routeFetch: (url) => {
      if (url.includes('/metrics')) return jsonResponse({requests_total: 0, recent_events: []});
      if (url.startsWith('/conversations?')) return jsonResponse({conversations: [makeItem('conv-existing')]});
      throw new Error('Unexpected fetch ' + url);
    },
  });
  await flush();
  h.eval('activeConversationId = "conv-existing"');
  h.eval('rememberActiveConversation("conv-existing", currentPersona())');
  assert(localStorageMap.has(ACTIVE_KEY));
  h.fireNew = () => h.$('newBtn').fireSync('click');
  h.fireNew();
  assert.equal(h.eval('activeConversationId'), null);
  assert.equal(h.$('claims').children.length, 0);
  assert.equal(localStorageMap.has(ACTIVE_KEY), false, 'New question clears remembered active immediately');
  await flush();
  assert.equal(h.callsMatching((url, opts) => url === '/conversations' && opts.method === 'POST').length, 0);
  assert.equal(h.$('conversationList').children.filter(e => e.tagName === 'BUTTON').length, 1, 'existing saved history still listed');

  const afterRefresh = makeHarness({
    localStorageMap,
    routeFetch: (url) => {
      if (url.includes('/metrics')) return jsonResponse({requests_total: 0, recent_events: []});
      if (url.startsWith('/conversations?')) return jsonResponse({conversations: [makeItem('conv-existing')]});
      throw new Error('Unexpected fetch ' + url);
    },
  });
  await flush();
  assert.equal(afterRefresh.eval('activeConversationId'), null, 'refresh after unsent New question restores clean new screen');
  assert.equal(afterRefresh.$('claims').children.length, 0);
  assert.equal(afterRefresh.callsMatching(url => url.startsWith('/conversations/')).length, 0);
  console.log('PASS new-question & refresh: no empty POST, no accidental items[0] restore, history preserved');
}

async function testPersonaSwitchClearsRestrictedDOMAndIgnoresStaleResponses() {
  const staleList = deferred();
  const staleReopen = deferred();
  let listCallCount = 0;
  const localStorageMap = new Map([
    [SESSION_KEY, FIXED_TOKEN],
    [ACTIVE_KEY, JSON.stringify({token: FIXED_TOKEN, conversation_id: 'rev-conv', persona: 'security_reviewer'})],
  ]);
  const h = makeHarness({
    localStorageMap,
    initialPersona: 'security_reviewer',
    routeFetch: (url, opts) => {
      if (url.includes('/metrics')) return jsonResponse({requests_total: 0, recent_events: []});
      if (url.startsWith('/conversations?persona=security_reviewer')) {
        listCallCount += 1;
        if (listCallCount === 1) return staleList.promise;
        return jsonResponse({conversations: [makeItem('rev-conv', {persona: 'security_reviewer', first_question: 'Restricted note?'})]});
      }
      if (url.startsWith('/conversations?persona=public')) {
        return jsonResponse({conversations: [makeItem('pub-conv', {persona: 'public', first_question: 'Public owner?'})]});
      }
      if (url === h.getPath('rev-conv', 'security_reviewer')) return staleReopen.promise;
      if (url.startsWith('/conversations/')) return Promise.resolve(jsonResponse({error: 'conversation_not_found'}, 404));
      throw new Error('Unexpected fetch ' + url + ' ' + JSON.stringify(opts));
    },
  });

  assert.equal(listCallCount, 1);
  await h.eval('renderStoredMessages');
  h.sandbox.testConv = makeConversation('rev-conv', 'security_reviewer', [
    makeMsg(1, 'user', 'Restricted note?'),
    makeMsg(2, 'assistant', 'Restricted detail: suspected credential misuse', {
      claims: [{claim_type: 'restricted_note_summary', status: 'ANSWERED', display_text: 'Restricted detail: suspected credential misuse', citations: []}],
      diagnostics: {request_id: 'req-rev', stages: [{stage: 'authority_time', status: 'ok', detail: {note: 'NOTE-INC104'}}]},
    }),
  ]);
  h.eval('renderStoredMessages(testConv)');
  h.$('evidenceDialog').open = true;
  assert(deepText(h.$('claims')).includes('suspected credential misuse'));
  assert.equal(h.$('evidenceDialog').open, true);

  h.$('demo_persona').value = 'public';
  h.$('demo_persona').fireSync('change');

  assert(!deepText(h.$('claims')).includes('suspected credential misuse'), 'restricted DOM cleared synchronously');
  assert.equal(h.$('claims').children.length, 0);
  assert.equal(h.$('diagnostics').textContent, 'No diagnostics yet.');
  assert.equal(h.$('evidenceDialog').open, false, 'open citation dialog closed on persona switch');
  assert.equal(h.eval('activeConversationId'), null);
  assert.equal(h.stored.has(ACTIVE_KEY), false);
  assert(!deepText(h.$('conversationList')).includes('rev-conv'), 'prior persona history rows removed synchronously');

  staleList.resolve(jsonResponse({conversations: [makeItem('rev-conv', {persona: 'security_reviewer', first_question: 'STALE REVIEWER TITLE'})]}));
  staleReopen.resolve(jsonResponse(makeConversation('rev-conv', 'security_reviewer', [
    makeMsg(1, 'user', 'STALE'), makeMsg(2, 'assistant', 'STALE CREDENTIAL MISUSE s suspected'),
  ])));
  await flush(10);

  assert.equal(h.eval('activeConversationId'), null);
  assert(!deepText(h.$('claims')).includes('STALE'), 'stale reopen response ignored after persona switch');
  assert(!deepText(h.$('conversationList')).includes('STALE REVIEWER TITLE'), 'stale list response ignored after persona switch');
  assert(deepText(h.$('conversationList')).includes('pub-conv') || deepText(h.$('conversationList')).includes('Public owner?'));
  await h.sandbox.reopenConversation('rev-conv');
  assert.equal(h.eval('activeConversationId'), null, 'cross-persona reopen (404) never activates conversation');
  assert(!deepText(h.$('claims')).includes('suspected'));
  assert.equal(h.$('restoringStatus').textContent, '');
  console.log('PASS persona switch: synchronous restricted cleanup, stale list/reopen ignored, 404 reopen safe');
}

async function testReopenRaceAndCrossPersonaMismatch() {
  const dA = deferred();
  const dB = deferred();
  let signalA = null;
  const h = makeHarness({
    routeFetch: (url) => {
      if (url.includes('/metrics')) return jsonResponse({requests_total: 0, recent_events: []});
      if (url.startsWith('/conversations?')) return jsonResponse({conversations: [makeItem('A'), makeItem('B')]});
      if (url === h.getPath('A', 'on_call_engineer')) return dA.promise;
      if (url === h.getPath('B', 'on_call_engineer')) return dB.promise;
      throw new Error('Unexpected fetch ' + url);
    },
  });
  await flush();

  const pA = h.sandbox.reopenConversation('A');
  signalA = h.callsMatching(url => url === h.getPath('A', 'on_call_engineer'))[0].opts.signal;
  const pB = h.sandbox.reopenConversation('B');
  assert(signalA && signalA.aborted === true, 'second reopen aborts first reopen signal');

  dB.resolve(jsonResponse(makeConversation('B', 'on_call_engineer', [
    makeMsg(1, 'user', 'B question'), makeMsg(2, 'assistant', 'Answer B only', {diagnostics: {request_id: 'req-b'}}),
  ])));
  await pB;
  assert.equal(h.eval('activeConversationId'), 'B');
  assert(deepText(h.$('claims')).includes('Answer B only'));
  assert.equal(h.$('askBtn').disabled, false, 'restoring state cleared after latest reopen finishes');

  dA.resolve(jsonResponse(makeConversation('A', 'on_call_engineer', [
    makeMsg(1, 'user', 'A question'), makeMsg(2, 'assistant', 'Answer A stale'),
  ])));
  await pA;
  assert.equal(h.eval('activeConversationId'), 'B', 'late A cannot overwrite B');
  assert(!deepText(h.$('claims')).includes('Answer A stale'));
  assert(deepText(h.$('claims')).includes('Answer B only'));

  const mismatch = makeHarness({
    routeFetch: (url) => {
      if (url.includes('/metrics')) return jsonResponse({requests_total: 0, recent_events: []});
      if (url.startsWith('/conversations?')) return jsonResponse({conversations: []});
      return jsonResponse(makeConversation('mismatch', 'security_reviewer', [
        makeMsg(1, 'assistant', 'restricted payload leak'),
      ]));
    },
  });
  await flush();
  await mismatch.sandbox.reopenConversation('mismatch');
  assert.equal(mismatch.eval('activeConversationId'), null);
  assert(!deepText(mismatch.$('claims')).includes('restricted payload leak'));
  console.log('PASS reopen race: abort + generation guards hold under out-of-order resolution; mismatched persona rejected');
}

async function testPerMessageDiagnosticsInEachBubble() {
  const h = makeHarness({
    routeFetch: (url) => {
      if (url.includes('/metrics')) return jsonResponse({requests_total: 0, recent_events: []});
      return jsonResponse({conversations: []});
    },
  });
  await flush();
  h.sandbox.testConv = makeConversation('diag-conv', 'on_call_engineer', [
    makeMsg(1, 'user', 'First question'),
    makeMsg(2, 'assistant', 'First answer', {diagnostics: {request_id: 'req-first', duration_ms: 11, revision_id: 1, stages: [{stage: 'pin_revision', status: 'ok'}]}}),
    makeMsg(3, 'user', 'Second question'),
    makeMsg(4, 'assistant', 'Second answer without stored diag', {basis: {revision_id: 2}, diagnostics: {}}),
    makeMsg(5, 'user', 'Third question'),
    makeMsg(6, 'assistant', 'Third answer', {diagnostics: {request_id: 'req-third', duration_ms: 99, stages: []}}),
  ]);
  h.eval('renderStoredMessages(testConv)');
  const bubbles = h.$('claims').children.filter(el => el.className === 'chat-message assistant');
  assert.equal(bubbles.length, 3);
  const diags = bubbles.map(b => findAll(b, el => el.tagName === 'DETAILS' && el.className === 'answer-diagnostics'));
  assert(diags.every(list => list.length === 1), 'every assistant bubble has its own collapsible diagnostics');
  for (const list of diags) {
    const summary = findAll(list[0], el => el.tagName === 'SUMMARY')[0];
    assert.equal(summary.textContent, 'Answer diagnostics (this response only)');
  }
  const pre0 = findAll(diags[0][0], el => el.tagName === 'PRE')[0].textContent;
  const pre1 = findAll(diags[1][0], el => el.tagName === 'PRE')[0].textContent;
  const pre2 = findAll(diags[2][0], el => el.tagName === 'PRE')[0].textContent;
  assert.equal(JSON.parse(pre0).request_id, 'req-first');
  assert.equal(JSON.parse(pre0).duration_ms, 11);
  assert(!pre0.includes('req-third'));
  assert.equal(JSON.parse(pre1).request_id, null);
  assert(JSON.parse(pre1).note.includes('not recorded'));
  assert(!pre1.includes('req-third') && !pre1.includes('req-first'), 'empty stored diagnostics never borrow latest request metrics');
  assert.equal(JSON.parse(pre2).request_id, 'req-third');
  assert(h.$('diagnostics').textContent.includes('req-third'), 'aggregate per-answer panel shows selected/last answer own diagnostics');
  console.log('PASS per-message diagnostics: own collapsible block per assistant bubble, no latest-metric substitution');
}

async function testLiveAskLazyCreateAndNewQuestionAbortsAsk() {
  const deferredAsk = deferred();
  let askCount = 0;
  const h = makeHarness({
    routeFetch: (url, opts) => {
      if (url.includes('/metrics')) return jsonResponse({requests_total: 0, recent_events: []});
      if (url === '/conversations' && opts.method === 'POST') {
        throw new Error('frontend must NOT pre-create empty conversation via POST');
      }
      if (url === '/conversations/conv-live-1?persona=on_call_engineer') {
        return jsonResponse(makeConversation('conv-live-1', 'on_call_engineer', []));
      }
      if (url.startsWith('/conversations?')) {
        return jsonResponse({conversations: [makeItem('conv-live-1', {first_question: 'First live question', preview: 'Live answer'})]});
      }
      if (url === '/ask') {
        askCount += 1;
        if (askCount === 1) {
          return jsonResponse({
            outcome: 'ANSWERED', complete: true, claims: [{claim_type: 'ownership_at_time', status: 'ANSWERED', display_text: 'Live answer one', citations: []}],
            unresolved: [], basis: {revision_id: 1}, conversation_id: 'conv-live-1', request_id: 'req-live-1',
            diagnostics: {request_id: 'req-live-1', duration_ms: 7, stages: []},
          });
        }
        return deferredAsk.promise;
      }
      throw new Error('Unexpected fetch ' + url);
    },
  });
  await flush();

  h.$('question').value = 'First live question';
  await h.sandbox.ask();
  assert.equal(h.eval('activeConversationId'), 'conv-live-1', 'live ask adopts conversation_id returned by /ask');
  const askBodies1 = h.callsMatching(url => url === '/ask').map(c => JSON.parse(c.opts.body));
  assert.equal(askBodies1[0].conversation_id, null, 'first ask sends conversation_id null (lazy server create)');
  const remembered = h.eval('rememberedActive(sessionToken())');
  assert.equal(remembered.conversation_id, 'conv-live-1');

  h.$('question').value = 'Second live question';
  const secondPromise = h.sandbox.ask();
  assert.equal(h.$('askBtn').disabled, true);
  const askBodies2 = h.callsMatching(url => url === '/ask').map(c => JSON.parse(c.opts.body));
  assert.equal(askBodies2[1].conversation_id, 'conv-live-1', 'follow-up sends active conversation_id');

  h.$('newBtn').fireSync('click');
  assert.equal(h.eval('activeConversationId'), null);
  assert.equal(h.$('claims').children.length, 0);
  assert.equal(h.$('askBtn').disabled, false);
  deferredAsk.resolve(jsonResponse({
    outcome: 'ANSWERED', complete: true, claims: [{claim_type: 'runbook_procedure', status: 'ANSWERED', display_text: 'LATE ANSWER MUST NOT APPEAR', citations: []}],
    unresolved: [], basis: {revision_id: 1}, conversation_id: 'conv-live-1', request_id: 'req-late',
  }));
  await secondPromise;
  await flush();
  assert(!deepText(h.$('claims')).includes('LATE ANSWER MUST NOT APPEAR'), 'late /ask response ignored after New question');
  assert.equal(h.eval('activeConversationId'), null);
  assert.equal(h.callsMatching((url, opts) => url === '/conversations' && opts.method === 'POST').length, 0);
  console.log('PASS live ask: lazy /ask persistence, follow-up reuses ID, New question aborts in-flight ask with zero empty POST');
}

function testClaimLevelCitationAdjacencyAndDialog() {
  const h = makeHarness({
    routeFetch: (url) => {
      if (url.includes('/metrics')) return jsonResponse({requests_total: 0, recent_events: []});
      if (url.startsWith('/conversations')) return jsonResponse({conversations: []});
      return jsonResponse({});
    },
  });
  const claims = [
    {claim_type: 'dependency_impact', status: 'ANSWERED', display_text: 'Checkout depends on payments upstream.',
      citations: [{source_id: 'DEP-CHECKOUT-PAYMENTS', version_id: 'v1', span_id: 'edge', span_text: 'row1 payments span', locator: 'row:1'}]},
    {claim_type: 'dependency_impact', status: 'ANSWERED', display_text: 'Checkout feeds orders downstream.',
      citations: [{source_id: 'DEP-CHECKOUT-ORDERS', version_id: 'v1', span_id: 'edge', span_text: 'row2 orders span', locator: 'row:2'}]},
  ];
  const basis = {revision_id: 7, impact_note: 'Edges are leads, not observed failures or proven root cause.'};
  const assertAdjacency = () => {
    const parts = findAll(h.$('claims'), el => el.className === 'claim-part');
    assert.equal(parts.length, 2, 'two distinct claim blocks rendered');
    for (let i = 0; i < parts.length; i += 1) {
      const btns = findAll(parts[i], el => el.className === 'citation-btn inline');
      assert.equal(btns.length, 1, 'each claim part has its own single citation button');
      const label = claims[i].citations[0].source_id + '@v1#edge';
      assert.equal(btns[0].title, label, 'button belongs to this exact claim');
      assert.deepEqual([btns[0].title], [label]);
      assert(deepText(parts[i]).includes(claims[i].display_text));
      for (let j = 0; j < claims.length; j += 1) {
        if (j !== i) assert(!deepText(parts[i]).includes(claims[j].citations[0].source_id));
      }
      h.$('evidenceDialog').close();
      btns[0].fireSync('click');
      assert.equal(h.$('evidenceDialog').open, true, 'click opens evidence dialog');
      const labelBox = findAll(h.$('citation-detail'), el => el.className === 'evidence-label')[0];
      assert.equal(labelBox.textContent, label);
      const span = findAll(h.$('citation-detail'), el => el.className === 'span-text')[0];
      assert.equal(span.textContent, claims[i].citations[0].span_text);
      const text = deepText(h.$('citation-detail'));
      assert(text.includes('Source: ' + claims[i].citations[0].source_id), 'dialog identifies source');
      assert(text.includes('Version: v1'), 'dialog identifies version');
      assert(text.includes('Span: edge'), 'dialog identifies span');
      assert(text.includes('Published revision: 7'), 'dialog identifies published revision');
      assert(text.includes('Locator: ' + claims[i].citations[0].locator), 'dialog identifies locator');
    }
    assert(deepText(h.$('claims')).includes(basis.impact_note), 'impact note displayed once per answer');
  };

  h.sandbox.render({outcome: 'ANSWERED', complete: true, claims, unresolved: [], basis, safe_next_step: '', request_id: 'req-live', diagnostics: {request_id: 'req-live'}}, 200);
  assertAdjacency();
  assert.equal(findAll(h.$('claims'), el => el.className === 'impact-note').length, 1, 'live answer has one impact note');

  h.sandbox.renderStoredMessages({
    conversation_id: 'conv-dep', persona: 'on_call_engineer', pending_question: null, pending_missing: null, context: {},
    messages: [
      {seq: 1, role: 'user', content: 'What dependencies could be affected?'},
      {seq: 2, role: 'assistant', outcome: 'ANSWERED', complete: true, content: 'stored', claims, citations: [], basis, diagnostics: {request_id: 'req-live'}},
    ],
  });
  assertAdjacency();
  assert.equal(findAll(h.$('claims'), el => el.className === 'impact-note').length, 1, 'reopened answer has one impact note');
  console.log('PASS claim-level citations: adjacent buttons per claim, dialog metadata, live & reopened parity');
}

async function main() {
  await testLoadRestoresOnlyRememberedAccessible();
  await testLoadNeverFallsBackToFirstItem();
  await testNewQuestionAndRefreshWithoutSending();
  await testPersonaSwitchClearsRestrictedDOMAndIgnoresStaleResponses();
  await testReopenRaceAndCrossPersonaMismatch();
  await testPerMessageDiagnosticsInEachBubble();
  await testLiveAskLazyCreateAndNewQuestionAbortsAsk();
  testClaimLevelCitationAdjacencyAndDialog();
  console.log('history state smoke: ALL PASS');
}

main().catch(err => { console.error(err); process.exitCode = 1; });
