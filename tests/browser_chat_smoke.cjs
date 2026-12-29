const {spawnSync} = require('node:child_process');
const assert = require('node:assert/strict');
const {chromium} = require('playwright');

async function main() {
  const result = spawnSync('uv', ['run', 'python', '-c',
    'from incident_desk.api import DEMO_HTML; print(DEMO_HTML)'], {encoding: 'utf8'});
  assert.equal(result.status, 0, result.stderr);
  const browser = await chromium.launch({headless: true});
  const page = await browser.newPage({viewport: {width: 1440, height: 900}});
  const requests = [];
  const conversations = new Map();
  let nextId = 1;
  const claim = (text, restricted = false) => ({claim_type: restricted ? 'restricted_note_summary' : 'runbook_procedure',
    status: 'ANSWERED', display_text: text, citations: [{source_id: 'SYNTHETIC', version_id: 'v1', span_id: 'line-1',
      span_text: restricted ? 'fictional restricted summary' : 'diagnose checkout latency first'}]});
  const listFor = (token, persona) => [...conversations.values()]
    .filter(c => c.token === token && c.persona === persona && c.messages.length > 0)
    .sort((a, b) => b.updated_seq - a.updated_seq)
    .map(c => ({
      conversation_id: c.id,
      persona: c.persona,
      first_question: (c.messages.find(m => m.role === 'user') || {}).content || 'Saved conversation',
      preview: (c.messages[c.messages.length - 1] || {}).content || '',
      message_count: c.messages.length,
      pending_missing: c.pending_missing,
      created_at: '2026-03-01T02:14:03+00:00',
      updated_at: '2026-03-01T02:14:09+00:00',
    }));
  await page.route('https://demo.invalid/**', async route => {
    const req = route.request();
    const url = req.url();
    const token = req.headers()['x-demo-session'];
    if (url.endsWith('/')) return route.fulfill({status: 200, contentType: 'text/html', body: result.stdout});
    if (url.includes('/metrics')) return route.fulfill({status: 200, contentType: 'application/json', body: JSON.stringify({requests_total: 0, recent_events: []})});
    if (url.includes('/conversations?')) {
      const persona = new URL(url).searchParams.get('persona');
      return route.fulfill({status: 200, contentType: 'application/json', body: JSON.stringify({conversations: listFor(token, persona)})});
    }
    if (url.endsWith('/conversations') && req.method() === 'POST') {
      return route.fulfill({status: 500, contentType: 'application/json', body: JSON.stringify({error: 'unexpected_manual_create'})});
    }
    const getMatch = url.match(/\/conversations\/([^?]+)\?persona=([^&]+)$/);
    if (getMatch && req.method() === 'GET') {
      const c = conversations.get(decodeURIComponent(getMatch[1]));
      const persona = decodeURIComponent(getMatch[2]);
      if (!c || c.token !== token || c.persona !== persona) return route.fulfill({status: 404, body: '{}'});
      return route.fulfill({status: 200, contentType: 'application/json', body: JSON.stringify(c)});
    }
    if (url.endsWith('/ask')) {
      const body = req.postDataJSON();
      requests.push(body);
      if (body.question === 'slow') await new Promise(resolve => setTimeout(resolve, 450));
      let c = body.conversation_id ? conversations.get(body.conversation_id) : null;
      if (c && (c.token !== token || c.persona !== body.demo_persona)) return route.fulfill({status: 404, body: '{}'});
      if (!c) {
        const id = 'conv-' + nextId++;
        c = {id, token, persona: body.demo_persona, messages: [], context: {}, pending_question: null, pending_missing: null, updated_seq: nextId};
        conversations.set(id, c);
      }
      const missing = body.question === 'What does the timeout runbook recommend?' && !c.pending_question;
      const restricted = c.persona !== 'public' && body.question.includes('restricted');
      const data = {
        outcome: missing ? 'CLARIFICATION_NEEDED' : 'ANSWERED',
        complete: !missing,
        claims: missing ? [] : [restricted ? claim('Fictional summary.', true) : claim('Check checkout diagnostics.')],
        unresolved: missing ? [{missing: 'service_id', reason: 'Which service do you mean?'}] : [],
        basis: {revision_id: 2, time_view: 'latest_available'},
        diagnostics: {request_id: 'req-' + c.id, duration_ms: 4, stages: [{stage: 'fetch', status: 'ok', duration_ms: 0}]},
        conversation_context: {service_id: 'checkout'},
        conversation_id: c.id,
        request_id: 'req-' + c.id,
      };
      c.updated_seq = nextId++;
      c.context = data.conversation_context;
      c.messages.push(
        {seq: c.messages.length + 1, role: 'user', content: body.question, citations: [], claims: [], basis: {}, diagnostics: {}},
        {seq: c.messages.length + 2, role: 'assistant', content: data.claims.map(x => x.display_text).join(' ') || 'Which service do you mean?',
          outcome: data.outcome, complete: data.complete, claims: data.claims,
          citations: data.claims.flatMap(x => x.citations), basis: data.basis, diagnostics: data.diagnostics}
      );
      c.pending_question = missing ? body.question : null;
      c.pending_missing = missing ? 'service_id' : null;
      return route.fulfill({status: 200, contentType: 'application/json', body: JSON.stringify(data)});
    }
    return route.abort();
  });
  try {
    await page.goto('https://demo.invalid/');
    const card = await page.locator('.chat-card').boundingBox();
    assert(card.width > 1000, 'desktop chat must use available width');
    assert((await page.locator('#question').boundingBox()).y < 900, 'composer visible on desktop');
    await page.locator('details:has(#conversationList) summary').click();
    assert.equal(await page.locator('.conversation-item').count(), 0, 'initial load creates no empty history rows');

    await page.locator('#question').fill('line one');
    await page.locator('#question').press('Shift+Enter');
    assert.equal(await page.locator('#question').inputValue(), 'line one\n');
    await page.locator('#question').fill('What does the timeout runbook recommend?');
    await page.locator('#question').press('Enter');
    await page.getByText('Which service do you mean?').waitFor();
    await page.locator('#question').fill('checkout');
    await page.locator('#question').press('Enter');
    await page.getByText('Check checkout diagnostics.').waitFor();
    assert.equal(requests.at(-1).conversation_id, requests[0].conversation_id);
    assert(requests[0].conversation_id.startsWith('conv-'), 'first turn got server-assigned conversation_id');
    await page.locator('.citation-btn').last().click();
    assert(await page.locator('#evidenceDialog').evaluate(el => el.open));
    assert.equal(await page.locator('.span-text').textContent(), 'diagnose checkout latency first');
    await page.keyboard.press('Escape');
    assert(!(await page.locator('#evidenceDialog').evaluate(el => el.open)));

    await page.locator('details:has(#conversationList) summary').click();
    assert.equal(await page.locator('.conversation-item').count(), 1, 'one multi-turn conversation listed once');
    const savedId = requests[0].conversation_id;
    const rowMeta = await page.locator('.conversation-item').first().getAttribute('data-conversation-id');
    assert.equal(rowMeta, savedId);
    assert.equal(await page.locator('.answer-diagnostics').count(), 2, 'each saved live assistant bubble has own diagnostics details');

    await page.locator('#newBtn').click();
    assert.equal(await page.locator('.chat-message').count(), 0, 'New question clears current view locally');
    assert.equal(await page.locator('.conversation-item').count(), 1, 'New question keeps prior saved history');

    await page.locator('#question').fill('What is the restricted security note for checkout?');
    await page.locator('#question').press('Enter');
    await page.getByText('Fictional summary.').waitFor();
    await page.locator('details:has(#conversationList) summary').click();
    assert.equal(await page.locator('.conversation-item').count(), 2, 'second distinct conversation gets own row');

    await page.reload();
    await page.getByText('Fictional summary.').waitFor();
    assert.equal(await page.locator('.conversation-item').count(), 2, 'reload lists non-empty conversations');
    const reopenedDiags = page.locator('.answer-diagnostics summary');
    assert(await reopenedDiags.count() >= 1, 'reopened conversation renders per-message diagnostics');

    await page.locator('.citation-btn').last().click();
    await page.locator('#demo_persona').selectOption('public');
    assert(!(await page.locator('#evidenceDialog').evaluate(el => el.open)));
    assert.equal(await page.locator('.span-text').count(), 0);
    assert.equal(await page.locator('.chat-message').count(), 0, 'persona switch immediately clears prior conversation bubbles');
    assert.equal(await page.locator('.conversation-item', {hasText: 'restricted security note'}).count(), 0, 'persona-scoped conversation list excludes other-role conversations');
    await page.locator('details:has(#conversationList) summary').click();
    assert.equal(await page.locator('.conversation-item').count(), 0, 'public list is empty before any public turn is saved');

    await page.locator('#question').fill('slow');
    await page.locator('#question').press('Enter');
    await page.waitForTimeout(50);
    await page.locator('#newBtn').click();
    await page.waitForTimeout(550);
    assert.equal(await page.locator('.chat-message').count(), 0, 'late response cannot repopulate new conversation');
    assert.equal(await page.evaluate(() => JSON.parse(localStorage.getItem('incident-desk-demo-session-v1')).length >= 24), true);
    assert.equal(savedId.startsWith('conv-'), true);

    await page.locator('#demo_persona').selectOption('on_call_engineer');
    await page.locator('details:has(#conversationList) summary').click();
    assert.equal(await page.locator('.conversation-item').count(), 2, 'switching back lists own-role saved conversations');
    await page.locator('.conversation-item', {hasText: 'What does the timeout runbook recommend?'}).click();
    await page.getByText('Check checkout diagnostics.').first().waitFor();

    await page.setViewportSize({width: 390, height: 740});
    const mobile = await page.locator('.chat-card').boundingBox();
    const composer = await page.locator('.composer').boundingBox();
    assert(mobile.width <= 390 && composer.y + composer.height <= 740, 'mobile composer remains visible');
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true, 'no horizontal overflow');
    console.log('browser chat smoke: desktop, mobile, keyboard, clarification, citation, persona, history, diagnostics, races PASS');
  } finally { await browser.close(); }
}
main().catch(error => {console.error(error); process.exitCode = 1;});
