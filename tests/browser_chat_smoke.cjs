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
    .filter(c => c.token === token && c.persona === persona)
    .map(c => ({
      conversation_id: c.id,
      persona: c.persona,
      first_question: (c.messages.find(m => m.role === 'user') || {}).content || 'New conversation',
      message_count: c.messages.length,
      pending_missing: c.pending_missing,
      updated_at: '2026-03-01T02:14:00+00:00',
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
      const body = req.postDataJSON();
      const id = 'conv-' + nextId++;
      conversations.set(id, {id, token, persona: body.persona, messages: [], context: {}, pending_question: null, pending_missing: null});
      return route.fulfill({status: 201, contentType: 'application/json', body: JSON.stringify({conversation_id: id, persona: body.persona, messages: []})});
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
      const c = conversations.get(body.conversation_id);
      if (!c || c.token !== token || c.persona !== body.demo_persona) return route.fulfill({status: 404, body: '{}'});
      const missing = c.pending_missing === 'service_id' || (body.question.includes('timeout runbook') && !body.question.includes('checkout') && !c.pending_question);
      const restricted = c.persona !== 'public' && body.question.includes('restricted');
      const data = {
        outcome: missing ? 'CLARIFICATION_NEEDED' : 'ANSWERED',
        complete: !missing,
        claims: missing ? [] : [restricted ? claim('Fictional summary.', true) : claim('Check checkout diagnostics.')],
        unresolved: missing ? [{missing: 'service_id', reason: 'Which service do you mean?'}] : [],
        basis: {revision_id: 2, time_view: 'latest_available'},
        conversation_context: body.question === 'checkout' ? {service_id: 'checkout'} : c.context,
        conversation_id: c.id,
        request_id: 'synthetic-id',
      };
      c.messages.push({role: 'user', content: body.question},
        {role: 'assistant', content: data.claims.map(x => x.display_text).join(' ') || 'Which service do you mean?',
          outcome: data.outcome, complete: data.complete, citations: data.claims.flatMap(x => x.citations), basis: data.basis});
      c.pending_question = missing ? (c.pending_question || body.question) : null;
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
    await page.locator('.citation-btn').last().click();
    assert(await page.locator('#evidenceDialog').evaluate(el => el.open));
    assert.equal(await page.locator('.span-text').textContent(), 'diagnose checkout latency first');
    await page.keyboard.press('Escape');
    assert(!(await page.locator('#evidenceDialog').evaluate(el => el.open)));
    await page.locator('#question').fill('What does the checkout timeout runbook recommend?');
    await page.locator('#question').press('Enter');
    await page.getByText('Check checkout diagnostics.').last().waitFor();
    await page.locator('details:has(#conversationList) summary').click();
    assert.equal(await page.locator('.conversation-item').count(), 1);
    const savedId = requests[0].conversation_id;
    await page.reload();
    await page.locator('details:has(#conversationList) summary').click();
    assert.equal(await page.locator('.conversation-item').count(), 2);
    await page.locator('.conversation-item', {hasText: 'What does the timeout runbook recommend?'}).click();
    await page.getByText('Which service do you mean?').waitFor();
    await page.locator('.citation-btn').last().click();
    assert.equal(await page.locator('.span-text').textContent(), 'diagnose checkout latency first');
    await page.keyboard.press('Escape');
    await page.locator('#question').fill('What is the restricted security note for checkout?');
    await page.locator('#question').press('Enter');
    await page.getByText('Fictional summary.').waitFor();
    await page.locator('.citation-btn').last().click();
    await page.locator('#demo_persona').selectOption('public');
    assert(!(await page.locator('#evidenceDialog').evaluate(el => el.open)));
    assert.equal(await page.locator('.span-text').count(), 0);
    assert.equal(await page.locator('.conversation-item', {hasText: 'restricted security note'}).count(), 0, 'persona-scoped conversation list excludes restricted conversation');
    await page.locator('#question').fill('slow');
    await page.locator('#question').press('Enter');
    await page.waitForTimeout(50);
    await page.locator('#newBtn').click();
    await page.waitForTimeout(550);
    assert.equal(await page.locator('.chat-message').count(), 0, 'late response cannot repopulate new conversation');
    assert.notEqual(await page.evaluate(() => JSON.parse(localStorage.getItem('incident-desk-demo-session-v1')).length >= 24), false);
    assert.equal(savedId.startsWith('conv-'), true);
    await page.setViewportSize({width: 390, height: 740});
    const mobile = await page.locator('.chat-card').boundingBox();
    const composer = await page.locator('.composer').boundingBox();
    assert(mobile.width <= 390 && composer.y + composer.height <= 740, 'mobile composer remains visible');
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true, 'no horizontal overflow');
    console.log('browser chat smoke: desktop, mobile, keyboard, clarification, citation, persona, conversation persistence, race PASS');
  } finally { await browser.close(); }
}
main().catch(error => {console.error(error); process.exitCode = 1;});
