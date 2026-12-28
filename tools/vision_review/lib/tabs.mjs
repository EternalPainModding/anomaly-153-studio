/**
 * Tab discovery, robust evaluate-based switching and per-tab DOM snapshots.
 */

export const DETERMINISM_CSS = `
*, *::before, *::after {
  animation-duration: 0s !important;
  animation-delay: 0s !important;
  transition-duration: 0s !important;
  transition-delay: 0s !important;
  caret-color: transparent !important;
}
#v010SettingsModal { display: none !important; }
`;

const TAB_SELECTOR = '.nav-tabs .nav-btn[data-tab], .nav-tabs .nav-btn, [data-tab]';
const SWITCH_TIMEOUT_MS = 15000;
const MAX_ATTEMPTS = 3;

export function attachCollectors(page) {
  const errors = [];
  const failedRequests = [];
  page.on('pageerror', (err) => {
    errors.push(`pageerror: ${err.message || String(err)}`);
  });
  page.on('console', (msg) => {
    if (msg.type() !== 'error') return;
    const loc = msg.location();
    const where = loc && loc.url ? ` (${loc.url}${loc.lineNumber != null ? `:${loc.lineNumber}` : ''})` : '';
    errors.push(`console: ${msg.text()}${where}`);
  });
  page.on('requestfailed', (req) => {
    const failure = req.failure()?.errorText || 'request failed';
    failedRequests.push(`${req.method()} ${req.url()} - ${failure}`);
  });
  page.on('response', (res) => {
    if (res.status() >= 400) {
      failedRequests.push(`${res.status()} ${res.url()}`);
    }
  });
  return { errors, failedRequests };
}

export async function waitForShell(page) {
  await page.goto('/', { waitUntil: 'domcontentloaded', timeout: 45000 }).catch(async () => {
    // page.goto('/') needs an absolute URL; caller normally passes baseUrl.
    throw new Error('waitForShell requires an absolute URL');
  });
}

export async function openStudio(page, baseUrl) {
  await page.goto(baseUrl, { waitUntil: 'domcontentloaded', timeout: 45000 });
  await page.waitForFunction(
    () => document.querySelectorAll('.nav-tabs .nav-btn[data-tab], [data-tab]').length > 0,
    { timeout: 30000 },
  );
  await page.waitForTimeout(1200);
  // Close a first-run modal without locator.click (frame starvation safe).
  await page.evaluate(() => {
    const close = document.getElementById('btnCloseSettingsModal');
    if (close) close.click();
  }).catch(() => {});
  await page.addStyleTag({ content: DETERMINISM_CSS }).catch(() => {});
  await page.waitForTimeout(250);
}

export async function discoverTabs(page) {
  const raw = await page.evaluate((selector) => {
    const nodes = Array.from(document.querySelectorAll(selector));
    const seen = new Set();
    const out = [];
    for (const el of nodes) {
      if (!el.closest('.nav-tabs') && !el.matches('.nav-btn[data-tab]')) continue;
      const style = getComputedStyle(el);
      if (style.display === 'none' || style.visibility === 'hidden' || el.offsetParent === null) continue;
      const id = (el.dataset && el.dataset.tab)
        || (el.getAttribute('onclick') || '').match(/switchTab\(['"]([^'"]+)['"]\)/)?.[1]
        || '';
      if (!id || seen.has(id)) continue;
      seen.add(id);
      const label = (el.textContent || el.getAttribute('aria-label') || id).trim().slice(0, 120);
      out.push({ id, label: label || id });
    }
    return out;
  }, TAB_SELECTOR);
  return raw;
}

export async function clickTabForSwitch(page, tabId) {
  const clicked = await page.evaluate((id) => {
    const candidates = Array.from(
      document.querySelectorAll(`.nav-tabs .nav-btn[data-tab="${CSS.escape(id)}"], .nav-btn[data-tab="${CSS.escape(id)}"], [data-tab="${CSS.escape(id)}"]`),
    );
    const el = candidates.find((node) => node.offsetParent !== null) || candidates[0];
    if (!el) return false;
    el.click();
    return true;
  }, tabId);
  if (!clicked) throw new Error(`Tab button "${tabId}" not found`);
}

export async function waitForActiveTab(page, tabId, timeoutMs = SWITCH_TIMEOUT_MS) {
  await page.waitForFunction((id) => {
    const panel = document.getElementById(`tab-${id}`);
    if (!panel) return false;
    const style = getComputedStyle(panel);
    const active = panel.classList.contains('active')
      && style.display !== 'none'
      && style.visibility !== 'hidden';
    if (!active) return false;
    const btn = document.querySelector(`.nav-btn[data-tab="${CSS.escape(id)}"]`);
    if (btn && !btn.classList.contains('active')) return false;
    return true;
  }, tabId, { timeout: timeoutMs });
}

/**
 * Give async tab content a bounded chance to finish rendering before capture:
 * World level geometry, Quests overview, and LTX/OGF tree loads. Bounded so a
 * genuinely empty or error state still gets captured deterministically.
 */
export async function waitForTabContent(page, tabId, timeoutMs = 8000) {
  const started = Date.now();
  if (tabId === 'map') {
    while (Date.now() - started < timeoutMs) {
      const done = await page.evaluate(() => {
        if (window.__levelLoading === true) return false;
        const loaded = Boolean(window.__loadedLevelName) || Number(window.__cformMeshCount || 0) > 0;
        const toast = document.getElementById('studioNonBlockingToast');
        const failed = Boolean(toast && toast.textContent && toast.textContent.includes('Level load failed'));
        return loaded || failed;
      }).catch(() => true);
      if (done) break;
      await page.waitForTimeout(200);
    }
    await page.waitForTimeout(600);
    return;
  }
  if (tabId === 'quests') {
    while (Date.now() - started < Math.min(timeoutMs, 5000)) {
      const settled = await page.evaluate(() => {
        const badge = document.getElementById('qGraphBadge');
        const text = badge ? badge.textContent || '' : '';
        return text.length > 0 && !text.includes('loading');
      }).catch(() => true);
      if (settled) break;
      await page.waitForTimeout(200);
    }
    await page.waitForTimeout(400);
    return;
  }
  if (tabId === 'ltx' || tabId === 'ogf') {
    await page.waitForTimeout(1400);
    return;
  }
  await page.waitForTimeout(600);
}

export async function writeTabArtifacts(page, {
  outDir,
  screenshotRel,
  domRel,
  tabId,
  label,
}) {
  const fs = await import('node:fs');
  const path = await import('node:path');
  const shotAbs = path.join(outDir, screenshotRel);
  fs.mkdirSync(path.dirname(shotAbs), { recursive: true });
  await page.screenshot({
    path: shotAbs,
    type: 'jpeg',
    quality: 80,
    animations: 'disabled',
    timeout: 120000,
  });

  const snapshot = await page.evaluate((id) => {
    const panel = document.getElementById(`tab-${id}`)
      || document.querySelector('.workspace.active');
    if (!panel) return { containers: [], text: '' };
    const nodes = [panel, ...Array.from(panel.querySelectorAll(':scope > *'))];
    const containers = [];
    for (const el of nodes) {
      if (el.id === 'tab-' + id && panel !== el) continue;
      const style = getComputedStyle(el);
      if (style.display === 'none' || style.visibility === 'hidden') continue;
      const text = (el.innerText || '').trim();
      if (!text) continue;
      const tag = el.tagName.toLowerCase();
      const ident = `${tag}${el.id ? `#${el.id}` : ''}${el.className && typeof el.className === 'string' ? `.${el.className.trim().split(/\s+/).join('.')}` : ''}`;
      containers.push({ ident, text });
    }
    if (!containers.length) {
      containers.push({ ident: `workspace#tab-${id}`, text: (panel.innerText || '').trim() });
    }
    return { containers, text: (panel.innerText || '').trim() };
  }, tabId);

  const parts = [
    `# Tab: ${label} (${tabId})`,
    `# Active panel: #tab-${tabId}`,
    '',
  ];
  for (const c of snapshot.containers) {
    parts.push(`===== ${c.ident} =====`, c.text, '');
  }
  const domAbs = path.join(outDir, domRel);
  fs.mkdirSync(path.dirname(domAbs), { recursive: true });
  fs.writeFileSync(domAbs, `${parts.join('\n')}\n`, 'utf8');
}

/**
 * Capture a single tab on a freshly created page. Retries up to 3 times,
 * each retry on a new page (frame starvation must not abort the run).
 */
export async function captureTabWithRetry({
  browser,
  contextOptions,
  baseUrl,
  tab,
  outDir,
  screenshotRel,
  domRel,
}) {
  const result = {
    id: tab.id,
    label: tab.label,
    status: 'failed',
    screenshot: null,
    dom: null,
    errors: [],
    failed_requests: [],
  };
  let lastError = null;

  for (let attempt = 1; attempt <= MAX_ATTEMPTS; attempt += 1) {
    let context;
    let page;
    let collectors;
    try {
      context = await browser.newContext({ ...contextOptions });
      page = await context.newPage();
      collectors = attachCollectors(page);
      await openStudio(page, baseUrl);
      await clickTabForSwitch(page, tab.id);
      await waitForActiveTab(page, tab.id, SWITCH_TIMEOUT_MS);
      await page.addStyleTag({ content: DETERMINISM_CSS }).catch(() => {});
      await waitForTabContent(page, tab.id);
      await page.addStyleTag({ content: DETERMINISM_CSS }).catch(() => {});

      await writeTabArtifacts(page, {
        outDir,
        screenshotRel,
        domRel,
        tabId: tab.id,
        label: tab.label,
      });

      result.status = 'pass';
      result.screenshot = screenshotRel;
      result.dom = domRel;
      result.errors.push(...collectors.errors);
      result.failed_requests.push(...collectors.failedRequests);
      await context.close().catch(() => {});
      return result;
    } catch (err) {
      lastError = err;
      const message = `attempt ${attempt}/${MAX_ATTEMPTS}: ${err.message || String(err)}`;
      if (collectors) {
        result.errors.push(...collectors.errors);
        result.failed_requests.push(...collectors.failedRequests);
      }
      result.errors.push(`tab switch/capture failed: ${message}`);
      if (page) await page.close().catch(() => {});
      if (context) await context.close().catch(() => {});
    }
  }

  result.status = 'failed';
  result.screenshot = null;
  result.dom = null;
  result.errors.unshift(`Gave up after ${MAX_ATTEMPTS} attempts: ${lastError?.message || String(lastError)}`);
  return result;
}
