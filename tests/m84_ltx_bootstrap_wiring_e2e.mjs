// R1 084 — World bootstrap LTX default-selection wiring (real browser).
//
// The World bootstrap must auto-open the canonical w_ak74.ltx when the mount
// lists it, fall back to any other w_ak74.ltx when the canonical is absent,
// and — when the mount has no w_ak74 at all — leave the editor empty WITHOUT
// probing a hardcoded path (the old code emitted a 404 and a misleading load
// error on every boot).  The mount list is served through the real
// /api/ltx_list endpoint (intervened) and the file body through the real
// /api/ltx/<path> endpoint (intervened), so the bootstrap wiring itself is
// exercised, not just the pure helper.
import {
  DEFAULT_REPO_DIR, startStudioServer, stopServerProc, resolvePlaywrightModule,
  CHROMIUM_LAUNCH_ARGS, waitForServer,
} from './lib/e2e_bootstrap.mjs';

const REPO = process.env.STUDIO_E2E_REPO || DEFAULT_REPO_DIR;
const CANONICAL = 'items/weapons/w_ak74.ltx';
const FALLBACK = 'addons/weapons/w_ak74.ltx';
const OTHER = 'configs/alife.ltx';
const FILE_BODY = '[main]\nname = e2e_bootstrap_default\n';

const failures = [];
function check(name, cond, extra) {
  if (cond) console.log(`PASS - ${name}`);
  else { failures.push(name); console.error(`FAIL - ${name}`, extra ?? ''); }
}

const pw = await resolvePlaywrightModule();
const chromium = pw.chromium || pw.default?.chromium;
const exe = process.env.CHROME_PATH
  || (process.env.HOME || '') + '/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome';

const { proc, baseUrl } = await startStudioServer(REPO);
await waitForServer(baseUrl);
let browser;
try {
  browser = await chromium.launch({ headless: true, executablePath: exe, args: CHROMIUM_LAUNCH_ARGS });

  async function runScenario({ name, matches, loadPath, expectedTitle, expectLoaded }) {
    const context = await browser.newContext({ viewport: { width: 1280, height: 720 } });
    const page = await context.newPage();
    const ltxRequests = [];
    const loadStatuses = {};
    const pageErrors = [];
    page.on('request', (req) => {
      const u = req.url();
      if (u.includes('/api/ltx/') && !u.includes('/api/ltx_list') && !u.includes('/api/ltx_browse')) {
        ltxRequests.push(u);
      }
    });
    page.on('response', async (res) => {
      const u = res.url();
      if (u.includes('/api/ltx/') && !u.includes('/api/ltx_list') && !u.includes('/api/ltx_browse')) {
        loadStatuses[u] = res.status();
      }
    });
    page.on('pageerror', (e) => pageErrors.push(e.message));

    await page.route('**/api/ltx_list*', (route) => route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        ok: true, total: matches.length, matches,
        returned: matches.length, limit: 250, truncated: false,
      }),
    }));
    // The frontend encodes the relative path (encodeURIComponent turns the
    // slashes into %2F), so match the encoded form.
    const loadUrl = loadPath ? `/api/ltx/${encodeURIComponent(loadPath)}` : null;
    if (loadPath) {
      await page.route('**/api/ltx/*', async (route) => {
        const u = route.request().url();
        if (u.includes(loadUrl)) {
          return route.fulfill({
            status: 200,
            contentType: 'application/json',
            body: JSON.stringify({ content: FILE_BODY, source: 'mount', project: '' }),
          });
        }
        return route.continue();
      });
    }

    await page.goto(baseUrl, { waitUntil: 'domcontentloaded' });
    await page.waitForFunction(() => typeof window.studioStore === 'object'
      && typeof window.studioStore.getState === 'function', null, { timeout: 20000 });
    // Open the World tab: the level/OGF load (and the LTX bootstrap that
    // follows it in initApp) only completes once the tab is active.
    await page.evaluate(() => {
      const tabs = Array.from(document.querySelectorAll('.nav-tabs button, .nav-tabs .tab-btn, .nav-tabs a'));
      const t = tabs.find((x) => /world|eden|3d map/i.test(x.textContent || ''));
      if (t) t.click();
    });
    // The LTX bootstrap runs after the World level/OGF load in initApp.
    await page.waitForFunction(() => {
      if (window.__levelLoading === true) return false;
      const group = window.spawnGroup;
      const failed = document.getElementById('studioNonBlockingToast')?.textContent?.includes('Level load failed');
      return Boolean(window.__loadedLevelName) && group && group.children.length > 0 && !failed;
    }, null, { timeout: 60000 });

    if (expectLoaded) {
      await page.waitForFunction((expected) => {
        const editor = document.getElementById('ltxEditor');
        return editor && editor.value.includes('e2e_bootstrap_default')
          && document.getElementById('currentLtxPath')?.textContent === expected;
      }, expectedTitle, { timeout: 40000 });
    } else {
      await page.waitForFunction(() => document.getElementById('currentLtxPath')?.textContent === 'No LTX loaded'
        && /No LTX file open/.test(document.getElementById('ltxSaveStatus')?.textContent || ''), null, { timeout: 20000 });
    }

    const canonicalProbe = ltxRequests.some((u) => u.includes(CANONICAL) || u.includes(encodeURIComponent(CANONICAL)));
    const fallbackProbe = ltxRequests.some((u) => u.includes(FALLBACK) || u.includes(encodeURIComponent(FALLBACK)));
    const loadedStatus = loadUrl ? loadStatuses[`${baseUrl}${loadUrl}`] : undefined;

    if (expectLoaded) {
      check(`${name}: loads the expected w_ak74.ltx`, Boolean(loadPath) && loadedStatus === 200,
        { loadPath, loadedStatus, ltxRequests });
      if (loadPath !== CANONICAL) {
        check(`${name}: falls back to another w_ak74.ltx`, fallbackProbe, ltxRequests);
        check(`${name}: does not probe the unmounted canonical`, !canonicalProbe, ltxRequests);
      }
      const title = await page.evaluate(() => document.getElementById('currentLtxPath')?.textContent);
      check(`${name}: editor title is the loaded path`, title === expectedTitle, { title, expectedTitle });
      const editorValue = await page.evaluate(() => document.getElementById('ltxEditor')?.value);
      check(`${name}: editor shows the loaded file`, Boolean(editorValue && editorValue.includes('e2e_bootstrap_default')),
        { editorValue: editorValue?.slice(0, 80) });
    } else {
      check(`${name}: does not probe any w_ak74.ltx`, !canonicalProbe && !fallbackProbe, ltxRequests);
      const editorEmpty = await page.evaluate(() => (document.getElementById('ltxEditor')?.value || '').trim() === '');
      check(`${name}: leaves the LTX editor honestly empty`, editorEmpty);
    }
    check(`${name}: no page errors`, pageErrors.length === 0, pageErrors);

    await context.close();
  }

  // Negative: mount has configs but no w_ak74 at all -> no hardcoded probe.
  await runScenario({
    name: 'no w_ak74 in mount',
    matches: [OTHER],
    loadPath: null,
    expectedTitle: 'No LTX loaded',
    expectLoaded: false,
  });

  // Positive: canonical mounted -> bootstrap opens it.
  await runScenario({
    name: 'canonical mounted',
    matches: [OTHER, CANONICAL],
    loadPath: CANONICAL,
    expectedTitle: CANONICAL,
    expectLoaded: true,
  });

  // Positive fallback: only a non-canonical w_ak74.ltx is mounted -> bootstrap
  // must open that file instead of the canonical (and must not probe it).
  await runScenario({
    name: 'non-canonical w_ak74 fallback',
    matches: [OTHER, FALLBACK],
    loadPath: FALLBACK,
    expectedTitle: FALLBACK,
    expectLoaded: true,
  });
} finally {
  if (browser) await browser.close().catch(() => {});
  stopServerProc(proc);
}

console.log(`\nM84_LTX_BOOTSTRAP_WIRING_FAILURES=${failures.length}`);
if (failures.length) process.exit(1);
console.log('M84_LTX_BOOTSTRAP_WIRING_PASS');