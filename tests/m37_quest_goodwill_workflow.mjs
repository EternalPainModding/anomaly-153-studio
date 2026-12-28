/**
 * tests/m37_quest_goodwill_workflow.mjs
 *
 * Standalone Playwright workflow test for the Story-tab quest inspector
 * Goodwill field (R1 end-to-end workflow polish).
 *
 * Scenario: open a guided quest node, set Goodwill to 0, and verify
 *   - the generated X-Ray on_complete/target expressions use :0 (not :50),
 *   - "Save as Template" POSTs reward_goodwill: 0 to
 *     /api/quests/save_template,
 *   - fractional/empty Goodwill is rejected with a visible error and no
 *     request,
 *   - "Save Quest & Strings" POSTs a compiled_ltx that carries :0.
 *
 * All graph/node/template writes are route-aborted, so the real project is
 * never modified; the test only inspects the payloads the UI would send.
 *
 * Run: node tests/m37_quest_goodwill_workflow.mjs
 * Exit code 0 = pass.  Requires Playwright + Chromium (see
 * tests/lib/e2e_bootstrap.mjs).
 */
import {
  DEFAULT_REPO_DIR,
  resolveChromiumExecutable,
  resolvePlaywrightModule,
  startStudioServer,
  stopServerProc,
  waitForServer,
} from './lib/e2e_bootstrap.mjs';

const repo = process.env.STUDIO_E2E_REPO || DEFAULT_REPO_DIR;
const playwright = await resolvePlaywrightModule();
const { chromium } = playwright;
const { proc, baseUrl } = await startStudioServer(repo);
const browser = await chromium.launch({
  ...(resolveChromiumExecutable() ? { executablePath: resolveChromiumExecutable() } : {}),
  headless: true,
  args: ['--no-sandbox', '--enable-webgl', '--use-gl=angle', '--use-angle=swiftshader'],
});
const context = await browser.newContext({ viewport: { width: 1600, height: 1000 } });
const page = await context.newPage();
const pageErrors = [];
page.on('pageerror', (e) => pageErrors.push(e.message));

const results = [];
function check(name, cond, extra = '') {
  results.push({ name, ok: Boolean(cond) });
  console.log(`${cond ? 'PASS' : 'FAIL'} - ${name}${extra ? ' :: ' + String(extra).slice(0, 300) : ''}`);
}

async function clickReal(locator, { perAttemptMs = 30000, attempts = 3 } = {}) {
  let last;
  for (let i = 0; i < attempts; i++) {
    try { await locator.click({ timeout: perAttemptMs }); return; }
    catch (err) { last = err; }
  }
  throw last;
}

const captured = { saveTemplate: null, saveNode: null };
let graphWritesAborted = 0;

try {
  await waitForServer(baseUrl);
  // Never let the test persist graph/node/template changes to the real project.
  await page.route('**/api/quests/graph', async (route) => {
    if (route.request().method() === 'POST') graphWritesAborted++;
    await route.abort();
  });
  await page.route('**/api/quests/save_node', async (route) => {
    try { captured.saveNode = JSON.parse(route.request().postData() || 'null'); } catch { captured.saveNode = null; }
    await route.abort();
  });
  await page.route('**/api/quests/save_template', async (route) => {
    try { captured.saveTemplate = JSON.parse(route.request().postData() || 'null'); } catch { captured.saveTemplate = null; }
    await route.abort();
  });
  await page.route('**/api/quest_templates/save_custom', async (route) => {
    try { captured.saveTemplate = JSON.parse(route.request().postData() || 'null'); } catch { captured.saveTemplate = null; }
    await route.abort();
  });

  await page.goto(baseUrl, { waitUntil: 'domcontentloaded', timeout: 20000 });
  await page.waitForTimeout(2500);
  const close = page.locator('#btnCloseSettingsModal');
  if (await close.count().catch(() => 0)) { try { await clickReal(close); } catch {} }
  await page.waitForTimeout(300);

  const switched = await page.evaluate(() => {
    const b = Array.from(document.querySelectorAll('.nav-tabs button, .nav-btn, [data-tab], .nav-tab, .tab-btn, [role="tab"]'))
      .find(el => /Story|Quest/.test(el.innerText || ''));
    if (b) { b.click(); return true; }
    return false;
  });
  check('Story tab reachable', switched);
  await page.waitForTimeout(2500);

  // Open a guided quest node (one with a numeric goodwill value) if the
  // inspector is still on its idle state.
  const prep = await page.evaluate(async () => {
    const body = document.getElementById('qInspectorBody');
    const idle = !body || body.textContent.includes('Select a storyline/quest');
    let nodeId = null;
    if (idle) {
      const g = window.studioQuestGraph || window.getCurrentQuestGraph?.();
      const nodes = (g && (g.nodes || [])) || [];
      const target = nodes.find((n) => typeof n.reward_goodwill === 'number') || nodes[0];
      if (!target) return { ok: false, reason: 'no graph nodes' };
      if (typeof window.selectBlueprintNode !== 'function') return { ok: false, reason: 'selectBlueprintNode missing' };
      await window.selectBlueprintNode(target);
      nodeId = target.id;
      await new Promise((r) => setTimeout(r, 500));
    }
    const gw = document.getElementById('qiRewardGoodwill');
    const fac = document.getElementById('qiRewardFaction');
    return {
      ok: !!gw && !!fac,
      nodeId,
      gw: gw ? gw.value : null,
      faction: fac ? fac.value : null,
      onComplete: document.getElementById('qiOnComplete')?.value || '',
    };
  });
  check('guided quest inspector ready', prep.ok, JSON.stringify(prep).slice(0, 300));
  const faction = prep.faction || 'stalker';

  // 1) Goodwill 0 must regenerate the :0 expression, not :50.
  await page.evaluate(() => {
    const el = document.getElementById('qiRewardGoodwill');
    el.value = '0';
    el.dispatchEvent(new Event('input', { bubbles: true }));
    el.dispatchEvent(new Event('change', { bubbles: true }));
  });
  await page.waitForTimeout(300);
  const zeroExpr = await page.evaluate(() => ({
    onComplete: document.getElementById('qiOnComplete')?.value || '',
    target: document.getElementById('qiTarget')?.value || '',
    msg: document.getElementById('qiSaveMsg')?.textContent || '',
  }));
  check('goodwill 0 generates :0 expression',
    new RegExp(`inc_faction_goodwill_to_actor\\(${escapeRe(faction)}:0\\)`).test(zeroExpr.onComplete),
    zeroExpr.onComplete.slice(0, 260));
  check('goodwill 0 does not generate :50 expression',
    !new RegExp(`inc_faction_goodwill_to_actor\\(${escapeRe(faction)}:50\\)`).test(zeroExpr.onComplete));

  // 2) Save as Template sends the raw 0, not the default.
  await page.evaluate(() => { document.getElementById('qiCustomTplName').value = 'r1_zero_goodwill_probe'; });
  await clickReal(page.locator('#btnSaveCustomTpl'));
  await page.waitForTimeout(800);
  check('save_template sends reward_goodwill 0',
    captured.saveTemplate && captured.saveTemplate.reward_goodwill === 0,
    captured.saveTemplate && { gw: captured.saveTemplate.reward_goodwill, name: captured.saveTemplate.name_en });
  check('save_template did not coerce 0 to 50',
    !(captured.saveTemplate && captured.saveTemplate.reward_goodwill === 50));

  // 3) Fractional Goodwill is rejected with a visible error and no request.
  let requestsAfterInvalid = 0;
  await page.route('**/api/quests/save_template', async (route) => {
    requestsAfterInvalid++;
    await route.abort();
  });
  await page.evaluate(() => {
    const el = document.getElementById('qiRewardGoodwill');
    el.value = '50.5';
    el.dispatchEvent(new Event('input', { bubbles: true }));
    el.dispatchEvent(new Event('change', { bubbles: true }));
  });
  await page.waitForTimeout(200);
  await page.evaluate(() => { document.getElementById('qiCustomTplName').value = 'r1_invalid_probe'; });
  await clickReal(page.locator('#btnSaveCustomTpl'));
  await page.waitForTimeout(500);
  const invalidMsg = await page.evaluate(() => document.getElementById('qiSaveMsg')?.textContent || '');
  check('fractional goodwill rejected (no request)', requestsAfterInvalid === 0, `requests=${requestsAfterInvalid}`);
  check('fractional goodwill shows error', /whole number/i.test(invalidMsg), invalidMsg.slice(0, 160));

  // 4) Empty Goodwill is rejected too.
  await page.evaluate(() => {
    const el = document.getElementById('qiRewardGoodwill');
    el.value = '';
    el.dispatchEvent(new Event('input', { bubbles: true }));
    el.dispatchEvent(new Event('change', { bubbles: true }));
  });
  await page.waitForTimeout(200);
  await page.evaluate(() => { document.getElementById('qiCustomTplName').value = 'r1_empty_probe'; });
  await clickReal(page.locator('#btnSaveCustomTpl'));
  await page.waitForTimeout(500);
  const emptyMsg = await page.evaluate(() => document.getElementById('qiSaveMsg')?.textContent || '');
  check('empty goodwill rejected (no request)', requestsAfterInvalid === 0, `requests=${requestsAfterInvalid}`);
  check('empty goodwill shows error', /whole number/i.test(emptyMsg), emptyMsg.slice(0, 160));

  // 5) Save Quest & Strings carries the :0 expression in compiled_ltx.
  await page.evaluate(() => {
    const el = document.getElementById('qiRewardGoodwill');
    el.value = '0';
    el.dispatchEvent(new Event('input', { bubbles: true }));
    el.dispatchEvent(new Event('change', { bubbles: true }));
  });
  await page.waitForTimeout(300);
  captured.saveNode = null;
  await clickReal(page.locator('#btnSaveQuestNode'));
  await page.waitForTimeout(1200);
  const compiled = captured.saveNode && (captured.saveNode.compiled_ltx || '');
  check('save_node compiled_ltx carries :0', compiled.includes(`inc_faction_goodwill_to_actor(${faction}:0)`), compiled.slice(0, 300));
  check('save_node compiled_ltx does not carry :50', !compiled.includes(`inc_faction_goodwill_to_actor(${faction}:50)`));

  check('no page errors', pageErrors.length === 0, pageErrors.join(' | '));
  check('graph writes were aborted (no real project mutation)', graphWritesAborted > 0, `aborted=${graphWritesAborted}`);
} finally {
  await browser.close().catch(() => {});
  stopServerProc(proc);
}

function escapeRe(s) {
  return String(s).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

const failed = results.filter((r) => !r.ok).length;
console.log(`\nQUEST_GOODWILL_WORKFLOW ${failed === 0 ? 'PASS' : 'FAIL'} (${results.length - failed}/${results.length})`);
process.exitCode = failed === 0 ? 0 : 1;