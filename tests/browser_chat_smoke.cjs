// Optional local browser smoke: node tests/browser_chat_smoke.cjs
// Uses the current server-rendered HTML and mocked synthetic /ask replies.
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
  const claim = (text, restricted = false) => ({claim_type: restricted ? 'restricted_note_summary' : 'runbook_procedure',
    status: 'ANSWERED', display_text: text, citations: [{source_id: 'SYNTHETIC', version_id: 'v1', span_id: 'line-1',
      span_text: restricted ? 'fictional restricted summary' : 'diagnose checkout latency first'}]});
  await page.route('https://demo.invalid/**', async route => {
    const req = route.request();
    if (req.url().endsWith('/')) return route.fulfill({status: 200, contentType: 'text/html', body: result.stdout});
    if (req.url().includes('/metrics')) return route.fulfill({status: 200, contentType: 'application/json', body: JSON.stringify({requests_total: 0, recent_events: []})});
    if (req.url().endsWith('/ask')) {
      const body = req.postDataJSON();
      requests.push(body);
      if (body.question === 'slow') await new Promise(resolve => setTimeout(resolve, 450));
      const missing = body.question.includes('timeout runbook') && !body.question.includes('checkout') && !body.pending_question;
      const restricted = body.question.includes('restricted');
      const publicView = body.demo_persona === 'public';
      const data = {outcome: missing ? 'CLARIFICATION_NEEDED' : 'ANSWERED',
        claims: missing ? [] : [restricted && !publicView ? claim('Fictional summary.', true) : publicView ?
          {claim_type: 'restricted_note_summary', status: 'INSUFFICIENT_EVIDENCE', display_text: 'No accessible evidence.', citations: []} :
          claim('Check checkout diagnostics.')],
        unresolved: missing ? [{missing: 'service_id', reason: 'Which service do you mean?'}] : [],
        basis: {revision_id: 2, time_view: 'latest_available'},
        conversation_context: body.question === 'checkout' ? {service_id: 'checkout'} : {}, request_id: 'synthetic-id'};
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
    assert.equal(requests.at(-1).pending_question, 'What does the timeout runbook recommend?');
    await page.locator('.citation-btn').last().click();
    assert(await page.locator('#evidenceDialog').evaluate(el => el.open));
    assert.equal(await page.locator('.span-text').textContent(), 'diagnose checkout latency first');
    await page.keyboard.press('Escape');
    assert(!(await page.locator('#evidenceDialog').evaluate(el => el.open)));
    await page.locator('#question').fill('What does the checkout timeout runbook recommend?');
    await page.locator('#question').press('Enter');
    await page.getByText('Check checkout diagnostics.').last().waitFor();
    await page.locator('details:has(#recentQuestions) summary').click();
    assert.equal(await page.locator('#recentQuestions button').count(), 1);
    await page.reload();
    await page.locator('details:has(#recentQuestions) summary').click();
    assert.equal(await page.locator('#recentQuestions button').count(), 1);
    await page.locator('#recentQuestions button').click();
    assert.equal(await page.locator('#question').inputValue(), 'What does the checkout timeout runbook recommend?');
    await page.locator('#question').fill('What is the restricted security note for checkout?');
    await page.locator('#question').press('Enter');
    await page.getByText('Fictional summary.').waitFor();
    await page.locator('.citation-btn').last().click();
    await page.locator('#demo_persona').selectOption('public');
    assert(!(await page.locator('#evidenceDialog').evaluate(el => el.open)));
    assert.equal(await page.locator('.span-text').count(), 0);
    assert.equal(await page.locator('#recentQuestions button').count(), 1, 'restricted question cannot enter history');
    await page.locator('#question').fill('slow');
    await page.locator('#question').press('Enter');
    await page.locator('#newBtn').click();
    await page.waitForTimeout(550);
    assert.equal(await page.locator('.chat-message').count(), 0, 'late response cannot repopulate new conversation');
    await page.setViewportSize({width: 390, height: 740});
    const mobile = await page.locator('.chat-card').boundingBox();
    const composer = await page.locator('.composer').boundingBox();
    assert(mobile.width <= 390 && composer.y + composer.height <= 740, 'mobile composer remains visible');
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true, 'no horizontal overflow');
    console.log('browser chat smoke: desktop, mobile, keyboard, clarification, citation, persona, history, race PASS');
  } finally { await browser.close(); }
}
main().catch(error => {console.error(error); process.exitCode = 1;});
