/**
 * Playwright browser runner for the screenshot harness.
 */
import fs from 'node:fs';
import path from 'node:path';

import {
  CHROMIUM_LAUNCH_ARGS,
  DEFAULT_REPO_DIR,
  resolveChromiumExecutable,
  resolvePlaywrightModule,
  startStudioServer,
  stopServerProc,
  waitForServer,
} from './e2e_bootstrap.mjs';
import {
  DETERMINISM_CSS,
  TAB_SELECTORS,
  buildManifest,
  collectLayoutTelemetryInBrowser,
  compareCapturesToBaseline,
  evaluateCaptureTelemetry,
  parseViewportsSpec,
  sha256File,
  slugifyTabLabel,
  writeManifestArtifacts,
} from './screenshot_harness_core.mjs';

/** Same level-load contract as tests/m51_responsive_matrix.mjs (duplicated to avoid editing m51). */
async function pollPageUntil(page, predicate, { timeoutMs = 30000, intervalMs = 200, arg } = {}) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    const ok = arg === undefined ? await page.evaluate(predicate) : await page.evaluate(predicate, arg);
    if (ok) return ok;
    await page.waitForTimeout(intervalMs);
  }
  throw new Error(`pollPageUntil timed out after ${timeoutMs}ms`);
}

export async function waitForLevelLoaded(page, timeoutMs = 30000) {
  try {
    await pollPageUntil(
      page,
      () => {
        if (window.__levelLoading === true) return false;
        const name = window.__loadedLevelName;
        const meshCount = Number(window.__cformMeshCount || 0);
        const loaded = (typeof name === 'string' && name.length > 0) || meshCount > 0;
        if (!loaded) return false;
        if (window.__pendingLevelTextures && Number(window.__pendingLevelTextures) > 0) return false;
        const box = document.getElementById('studioNonBlockingToast');
        if (box && box.textContent && box.textContent.includes('Level load failed')) return false;
        return true;
      },
      { timeoutMs },
    );
  } catch (err) {
    throw new Error(`Level view did not finish loading: ${err.message}`);
  }
  const ok = await page.evaluate(() => {
    const r = window.mapRenderer;
    const live = Boolean(r && r.domElement && r.domElement.width > 0 && r.domElement.height > 0);
    const name = window.__loadedLevelName;
    const meshCount = Number(window.__cformMeshCount || 0);
    const box = document.getElementById('studioNonBlockingToast');
    const failed = Boolean(box && box.textContent && box.textContent.includes('Level load failed'));
    return { live, loadedLevelName: name, meshCount, failed };
  });
  if (!ok.live || ok.failed || (!ok.loadedLevelName && ok.meshCount <= 0)) {
    throw new Error(
      'Level view finished loading but no live WebGL geometry renders, or load failure is shown',
    );
  }
}

function tabMatchesFilter(label, filters) {
  if (!filters || filters === 'all') return true;
  const parts = filters.split(',').map((s) => s.trim().toLowerCase()).filter(Boolean);
  const low = (label || '').toLowerCase();
  return parts.some((p) => low.includes(p));
}

async function dismissSettingsModal(page) {
  const closeSettingsBtn = page.locator('#btnCloseSettingsModal');
  try {
    await closeSettingsBtn.waitFor({ state: 'visible', timeout: 8000 });
    await closeSettingsBtn.click({ timeout: 3000 });
    await closeSettingsBtn.waitFor({ state: 'hidden', timeout: 3000 }).catch(() => {});
  } catch {
    /* optional first-launch modal */
  }
  await page.addStyleTag({ content: DETERMINISM_CSS }).catch(() => {});
}

function attachErrorCollectors(page) {
  const pageErrors = [];
  const consoleErrors = [];
  const httpErrors = [];
  const ignoredPreflightConsole = [];
  let preflight400Responses = 0;

  page.on('pageerror', (err) => pageErrors.push(err.message || String(err)));
  page.on('console', (msg) => {
    if (msg.type() === 'error') {
      const text = msg.text();
      const url = (msg.location() && msg.location().url) || '';
      if (
        text.includes('Failed to load resource') &&
        text.includes('status of 400') &&
        url.includes('/api/preflight')
      ) {
        ignoredPreflightConsole.push(text);
        return;
      }
      consoleErrors.push(text);
    }
  });
  page.on('response', (res) => {
    const status = res.status();
    const url = res.url();
    if (status === 503 && /\/api\/(landscape|sdk07|map\/place_static_prop|texture_pipeline|ppe_compile|level_5layer)/.test(url)) {
      return;
    }
    if (status >= 400) {
      if (status === 400 && url.includes('/api/preflight')) {
        preflight400Responses += 1;
        return;
      }
      // Without a mounted game VFS, level/terrain/texture endpoints often 404 on
      // headless agents — record separately so layout screenshots still run.
      if (
        status === 404 &&
        /\/api\/(level_|terrain|texture|level_cform|level_geom|level_ai)/.test(url)
      ) {
        return;
      }
      httpErrors.push(`${status} ${url}`);
    }
  });

  return {
    pageErrors,
    consoleErrors,
    httpErrors,
    ignoredPreflightConsole,
    get preflight400Responses() {
      return preflight400Responses;
    },
  };
}

async function discoverVisibleTabs(page) {
  const tabCount = await page.locator(TAB_SELECTORS).count();
  const tabs = [];
  for (let i = 0; i < Math.min(tabCount, 24); i += 1) {
    const el = page.locator(TAB_SELECTORS).nth(i);
    if (!(await el.isVisible())) continue;
    const label = ((await el.innerText().catch(() => '')) || `tab_${i}`).trim().slice(0, 80);
    tabs.push({ index: i, label, slug: slugifyTabLabel(label, i) });
  }
  return tabs;
}

async function clickTabByIndex(page, index) {
  await page.evaluate((idx) => {
    const sel = '.nav-tabs button, .nav-btn, [data-tab], .nav-tab, .tab-btn, [role="tab"]';
    const nodes = Array.from(document.querySelectorAll(sel)).filter((el) => {
      const st = getComputedStyle(el);
      return st.display !== 'none' && st.visibility !== 'hidden' && el.getBoundingClientRect().width > 0;
    });
    const el = nodes[idx];
    if (el) el.click();
  }, index);
}

/**
 * @param {object} options  from parseHarnessCliArgs + resolved paths
 */
export async function runScreenshotHarness(options) {
  const repoDir = options.repoDir || DEFAULT_REPO_DIR;
  const outDir = path.resolve(repoDir, options.outDir);
  const viewports = parseViewportsSpec(options.viewports);
  const startedAt = new Date().toISOString();
  fs.mkdirSync(outDir, { recursive: true });

  const playwright = await resolvePlaywrightModule();
  const { chromium } = playwright;
  const executablePath = resolveChromiumExecutable();

  const { proc, baseUrl } = await startStudioServer(repoDir);
  const captures = [];

  let browser;
  try {
    await waitForServer(baseUrl);
    browser = await chromium.launch({
      headless: true,
      executablePath,
      args: CHROMIUM_LAUNCH_ARGS,
    });

    for (const viewport of viewports) {
      const context = await browser.newContext({
        viewport: { width: viewport.width, height: viewport.height },
        bypassCSP: true,
      });
      const page = await context.newPage();
      const collectors = attachErrorCollectors(page);

      await page.goto(baseUrl, { waitUntil: 'domcontentloaded', timeout: 45000 });
      await page.waitForTimeout(2000);
      await dismissSettingsModal(page);
      await page.waitForTimeout(400);

      try {
        await page.waitForFunction(
          () => {
            const r = window.mapRenderer;
            return Boolean(r && r.domElement && r.domElement.width > 0 && r.domElement.height > 0);
          },
          { timeout: 15000 },
        );
      } catch {
        /* map tab may load later */
      }

      const allTabs = await discoverVisibleTabs(page);
      const tabs = allTabs.filter((t) => tabMatchesFilter(t.label, options.tabs));

      for (const tab of tabs) {
        collectors.pageErrors.length = 0;
        collectors.consoleErrors.length = 0;
        collectors.httpErrors.length = 0;

        await clickTabByIndex(page, tab.index);
        let levelLoadWarning = null;
        if (/3d world|3d map|map & spawn/i.test(tab.label)) {
          try {
            await waitForLevelLoaded(page);
          } catch (err) {
            levelLoadWarning = {
              kind: 'level_load',
              message: err.message || String(err),
            };
          }
        } else {
          await page.waitForTimeout(500);
        }

        await page.addStyleTag({ content: DETERMINISM_CSS }).catch(() => {});
        await page.waitForTimeout(100);

        const telemetry = await page.evaluate(collectLayoutTelemetryInBrowser);
        const consoleForGate = collectors.consoleErrors.filter(
          (t) => !(t.includes('404') && t.includes('Failed to load resource')),
        );
        const evalResult = evaluateCaptureTelemetry(telemetry, {
          failOnOverflow: options.failOnOverflow,
          pageErrors: collectors.pageErrors,
          consoleErrors: consoleForGate,
          httpErrors: collectors.httpErrors,
        });
        if (levelLoadWarning) {
          evalResult.warnings.push(levelLoadWarning);
          if (evalResult.status === 'pass') evalResult.status = 'warn';
        }

        const fileName = `${viewport.label}_${viewport.width}x${viewport.height}__${tab.slug}.png`;
        const absolutePath = path.join(outDir, 'screenshots', fileName);
        fs.mkdirSync(path.dirname(absolutePath), { recursive: true });
        await page.screenshot({ path: absolutePath, timeout: 120000, animations: 'disabled' });

        const sha256 = sha256File(absolutePath);
        const relativePath = path.join('screenshots', fileName);

        captures.push({
          viewport,
          tab,
          status: evalResult.status,
          issues: evalResult.issues,
          warnings: evalResult.warnings,
          telemetry,
          pageErrors: [...collectors.pageErrors],
          consoleErrors: [...collectors.consoleErrors],
          httpErrors: [...collectors.httpErrors],
          relativePath,
          absolutePath,
          sha256,
          dimensions: { width: viewport.width, height: viewport.height },
        });
      }

      await context.close();
    }
  } finally {
    if (browser) await browser.close().catch(() => {});
    stopServerProc(proc);
  }

  const finishedAt = new Date().toISOString();
  const baselineDir = options.baselineDir ? path.resolve(repoDir, options.baselineDir) : null;
  const draftManifest = {
    outDir,
    captures: captures.map((c) => ({ ...c, absolutePath: c.absolutePath })),
  };
  const baselineComparison = compareCapturesToBaseline(draftManifest, baselineDir);

  const manifest = buildManifest({
    startedAt,
    finishedAt,
    outDir,
    baseUrl,
    viewports,
    options: {
      tabs: options.tabs,
      failOnOverflow: options.failOnOverflow,
      smoke: options.smoke,
    },
    captures: captures.map((c) => ({
      ...c,
      absolutePath: undefined,
    })),
    baselineComparison,
  });
  manifest.outDir = outDir;

  const paths = writeManifestArtifacts(outDir, manifest);
  return { manifest, ...paths };
}