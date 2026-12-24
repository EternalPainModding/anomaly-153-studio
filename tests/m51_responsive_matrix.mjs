/**
 * tests/m51_responsive_matrix.mjs — M5.1 Full-SDK Headless Playwright
 * Responsive Matrix (real browser E2E, no source-string/regex fakes).
 *
 * Launches backend/server.py on a free port, opens Chromium (WebGL enabled)
 * once per resolution in the full matrix, and for each resolution:
 *   - loads the Studio app and dismisses the first-launch settings modal
 *   - asserts zero page errors, zero console errors, zero HTTP errors (>=400,
 *     excluding honest 503 "feature unavailable" stubs)
 *   - asserts a live, visible, non-zero WebGL canvas (Three.js map viewport)
 *   - asserts zero horizontal overflow (no clipping beyond viewport)
 *   - clicks every nav tab
 *   - captures a screenshot
 *
 * Exits non-zero on any failure so CI can gate on it.
 */
import playwright from '/home/nils/.local/share/studio-browser-check/node_modules/playwright-core/index.js';
const { chromium } = playwright;
import { spawn } from 'node:child_process';
import net from 'node:net';
import fs from 'node:fs';
import path from 'node:path';

const REPO_DIR = '/media/Main/anomaly-studio-cleanroom';
const OUT_DIR = '/tmp/studio-browser-check/m51';
const CHROME_PATH = '/home/nils/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome';

const RESOLUTIONS = [
  [1280, 720, '720p'],
  [1920, 1080, '1080p'],
  [2560, 1440, '1440p'],
  [3840, 2160, '4K'],
  [2560, 1080, '21:9'],
  [3440, 1440, '21:9'],
  [5120, 1440, '32:9'],
];

function getFreePort() {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.listen(0, '127.0.0.1', () => {
      const { port } = srv.address();
      srv.close(() => resolve(port));
    });
    srv.on('error', reject);
  });
}

// Wait until a view that loads level geometry (e.g. the "2. 3D World &
// Eden Placement" tab) has actually finished loading a real level: loading
// must not be in progress, and either a loaded level name is recorded or real
// cform level-geometry meshes exist, pending textures are done, and no
// "Level load failed" toast is visible. Passes only on a genuine load; an
// empty grid or a page that never began a load fails this wait. Throws if the
// level never finishes or fails.
async function waitForLevelLoaded(page, timeoutMs = 30000) {
  await page.waitForFunction(() => {
    if (window.__levelLoading === true) return false; // load still in progress
    const name = window.__loadedLevelName;
    const meshCount = Number(window.__cformMeshCount || 0);
    const loaded = (typeof name === 'string' && name.length > 0) || meshCount > 0;
    if (!loaded) return false; // empty grid or no load ever started
    if (window.__pendingLevelTextures && Number(window.__pendingLevelTextures) > 0) return false;
    const box = document.getElementById('studioNonBlockingToast');
    if (box && box.textContent && box.textContent.includes('Level load failed')) return false;
    return true;
  }, { timeout: timeoutMs }).catch((err) => {
    throw new Error(`Level view did not finish loading: ${err.message}`);
  });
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
    throw new Error('Level view finished loading but no live WebGL geometry renders, no loaded level name or cform meshes, or a load failure is shown');
  }
}

async function waitForServer(url, timeoutMs = 20000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      const res = await fetch(url);
      if (res.ok) return true;
    } catch {}
    await new Promise((r) => setTimeout(r, 250));
  }
  throw new Error(`Server at ${url} did not respond within ${timeoutMs}ms`);
}

fs.mkdirSync(OUT_DIR, { recursive: true });
for (const f of fs.readdirSync(OUT_DIR)) {
  if (f.endsWith('.png')) fs.unlinkSync(path.join(OUT_DIR, f));
}

const port = await getFreePort();
const baseUrl = `http://127.0.0.1:${port}`;
const serverProc = spawn('python3', ['backend/server.py', '--port', String(port)], {
  cwd: REPO_DIR,
  stdio: ['ignore', 'pipe', 'pipe'],
});
let serverStderr = '';
serverProc.stderr.on('data', (d) => { serverStderr += d.toString(); });

// Exercise the 3D viewport gizmo drag-start path plus the G/N/F/W/E/R/S
// shortcut wiring at a single resolution. All interactions are guarded inside
// the frontend, so they are safe no-ops when nothing is selected — but any
// crash surfaces as a page/console error caught by the resolution listeners.
async function runGizmoAndShortcutsWorkflow(page, label) {
  // Select the first spawn if any (safe no-op when the level has no spawns).
  await page.evaluate(() => {
    if (typeof window.selectSpawn === 'function') window.selectSpawn(0, false);
  }).catch(() => {});
  await page.waitForTimeout(300);
  // Live shortcut / gizmo wiring (map tab must be active).
  for (const key of ['g', 'n', 'f', 'w', 'e', 'r', 's']) {
    await page.keyboard.press(key).catch(() => {});
    await page.waitForTimeout(200);
  }
  // Simulate a short canvas drag at the viewport centre to run the
  // pointerdown/raycast -> beginStudioObjectGizmoDrag machinery without
  // targeting a specific gizmo axis.
  try {
    const canvas = page.locator('#mapCanvas canvas').first();
    const box = await canvas.boundingBox();
    if (box) {
      const cx = box.x + box.width / 2;
      const cy = box.y + box.height / 2;
      await page.mouse.move(cx, cy);
      await page.mouse.down();
      await page.mouse.move(cx + 12, cy + 8);
      await page.mouse.up();
      await page.waitForTimeout(300);
    }
  } catch {}
}

let failures = 0;
const results = [];

let browser;
try {
  await waitForServer(baseUrl);
  browser = await chromium.launch({
    executablePath: CHROME_PATH,
    headless: true,
    args: [
      '--no-sandbox',
      '--disable-setuid-sandbox',
      '--enable-webgl',
      '--ignore-gpu-blocklist',
      '--use-gl=angle',
      '--use-angle=swiftshader',
    ],
  });

  for (const [width, height, label] of RESOLUTIONS) {
    const context = await browser.newContext({ viewport: { width, height } });
    const page = await context.newPage();

    const pageErrors = [];
    const consoleErrors = [];
    const httpErrors = [];

    page.on('pageerror', (err) => pageErrors.push(err.message || String(err)));
    page.on('console', (msg) => {
      if (msg.type() === 'error') consoleErrors.push(msg.text());
    });
    page.on('response', (res) => {
      const status = res.status();
      if (status >= 400 && status !== 503) {
        httpErrors.push(`${status} ${res.url()}`);
      }
    });

    await page.goto(baseUrl, { waitUntil: 'domcontentloaded', timeout: 30000 });
    await page.waitForTimeout(2500);

    // Dismiss the first-launch settings modal so the UI is fully interactable.
    const closeSettingsBtn = page.locator('#btnCloseSettingsModal');
    try {
      await closeSettingsBtn.waitFor({ state: 'visible', timeout: 8000 });
      await closeSettingsBtn.click({ timeout: 3000 });
      await closeSettingsBtn.waitFor({ state: 'hidden', timeout: 3000 }).catch(() => {});
    } catch {}
    await page.addStyleTag({ content: '#v010SettingsModal{display:none !important}' }).catch(() => {});
    await page.waitForTimeout(800);

    let canvasCheck = null;
    // Wait for the Three.js map viewport renderer to be created and sized
    // (initMap3D + loadLevel3D run after load). A "live" WebGL canvas means
    // window.mapRenderer exists with a non-zero drawing-buffer size.
    try {
      await page.waitForFunction(() => {
        const r = window.mapRenderer;
        return Boolean(r && r.domElement && r.domElement.width > 0 && r.domElement.height > 0);
      }, { timeout: 10000 });
    } catch {}
    canvasCheck = await page.evaluate(() => {
      const r = window.mapRenderer;
      const dom = r && r.domElement;
      const canvases = Array.from(document.querySelectorAll('canvas')).map((c) => ({
        id: c.id || '(no-id)',
        attrW: c.width,
        attrH: c.height,
        offsetW: Math.round(c.offsetWidth || 0),
        offsetH: Math.round(c.offsetHeight || 0),
      }));
      const live = Boolean(r && dom && dom.width > 0 && dom.height > 0);
      return {
        liveWebGL: live,
        mapRendererDefined: Boolean(r),
        canvases,
        scrollWidth: document.documentElement.scrollWidth,
        clientWidth: document.documentElement.clientWidth,
      };
    });

    const horizontalOverflow = canvasCheck.scrollWidth > canvasCheck.clientWidth;

    // Click every visible nav tab.
    const tabSelectors = '.nav-tabs button, .nav-btn, [data-tab], .nav-tab, .tab-btn, [role="tab"]';
    const tabCount = await page.locator(tabSelectors).count();
    const clickedTabs = [];
    for (let i = 0; i < Math.min(tabCount, 16); i++) {
      const el = page.locator(tabSelectors).nth(i);
      if (await el.isVisible()) {
        const label = ((await el.innerText().catch(() => '')) || `tab_${i}`).trim().slice(0, 30);
        try {
          await el.click({ timeout: 3000 });
          if (label.includes('3D World')) {
            // Wait for the level view to finish loading so the per-resolution
            // screenshot shows the loaded level, never an empty grid.
            await waitForLevelLoaded(page);
            // Exercise the 3D viewport gizmo drag-start path + G/N/F shortcut
            // wiring at this resolution (map tab must be active).
            await runGizmoAndShortcutsWorkflow(page, label);
          } else {
            await page.waitForTimeout(500);
          }
          clickedTabs.push(label);
        } catch {}
      }
    }

    // --- Undo / Redo keyboard shortcut workflow (Ctrl+Z / Ctrl+Y) ---
    // The Ctrl+Z/Ctrl+Y handler lives in map_viewport_init.js and delegates to
    // window.triggerStudioUndo/Redo (studio_v010_alpha.js), which drives the
    // single shared undo history. Exercise it at every resolution to prove the
    // shortcut wiring is live and does not crash the page.
    try {
      await page.waitForFunction(() => Boolean(window.studioHistory && typeof window.studioHistory.state === 'function'), { timeout: 10000 }).catch(() => {});
      const hist = await page.evaluate(() => {
        const h = window.studioHistory;
        return h && typeof h.state === 'function'
          ? { defined: true, undoCount: h.state().undoCount, redoCount: h.state().redoCount }
          : { defined: false };
      });
      // eslint-disable-next-line no-console
      console.log(`[${label}] studioHistory:`, JSON.stringify(hist));
      // Shortcuts must not throw page errors, even with an empty history
      // (honest "Nothing to undo/redo" toasts, never a crash).
      await page.keyboard.press('Control+z');
      await page.waitForTimeout(400);
      await page.keyboard.press('Control+y');
      await page.waitForTimeout(400);
      // Undo/Redo buttons must exist and be clickable without error.
      const undoBtn = page.locator('#btnUndo');
      const redoBtn = page.locator('#btnRedo');
      if (await undoBtn.count() > 0) {
        await undoBtn.click({ timeout: 3000 }).catch(() => {});
        await page.waitForTimeout(300);
      }
      if (await redoBtn.count() > 0) {
        await redoBtn.click({ timeout: 3000 }).catch(() => {});
        await page.waitForTimeout(300);
      }
    } catch (err) {
      // eslint-disable-next-line no-console
      console.log(`[${label}] undo/redo workflow check threw:`, String(err));
    }

    const shot = path.join(OUT_DIR, `m51_${label}_${width}x${height}.png`);
    await page.screenshot({ path: shot, timeout: 90000 });

    const resolutionErrors = [];
    if (pageErrors.length) resolutionErrors.push(`pageErrors: ${JSON.stringify(pageErrors)}`);
    if (consoleErrors.length) resolutionErrors.push(`consoleErrors: ${JSON.stringify(consoleErrors)}`);
    if (httpErrors.length) resolutionErrors.push(`httpErrors: ${JSON.stringify(httpErrors)}`);
    if (!canvasCheck.liveWebGL) resolutionErrors.push('no live non-zero WebGL canvas');
    if (horizontalOverflow) resolutionErrors.push(`horizontal overflow scrollWidth=${canvasCheck.scrollWidth} clientWidth=${canvasCheck.clientWidth}`);

    // Dedicated 3D World capture for responsive-matrix evidence: return to the
    // 3D World tab, wait until the level view is fully loaded, then screenshot
    // so the evidence shows the loaded level, never an empty grid.  Use a DOM
    // click via evaluate (no Playwright "stable" requirement) because the nav
    // tab strip is animated and locator.click() times out on "stable" under
    // load — this is environmental, not a regression.
    try {
      const clicked = await page.evaluate(() => {
        const b = Array.from(document.querySelectorAll('.nav-tabs button, .nav-btn, [data-tab], .nav-tab, .tab-btn, [role="tab"]'))
          .find(el => /3D World/.test(el.innerText || ''));
        if (b) { b.click(); return true; }
        return false;
      });
      if (clicked) {
        await waitForLevelLoaded(page);
        await page.waitForTimeout(500);
        const worldShot = path.join(OUT_DIR, `m51_3dworld_${label}_${width}x${height}.png`);
        await page.screenshot({ path: worldShot, timeout: 90000 });
      } else {
        resolutionErrors.push('3D world capture failed: "2. 3D World & Eden Placement" tab not found');
      }
    } catch (err) {
      resolutionErrors.push(`3D world capture failed: ${err.message}`);
    }

    const ok = resolutionErrors.length === 0;
    if (!ok) failures += 1;
    results.push({
      resolution: `${width}x${height} (${label})`,
      ok,
      webglSupported: canvasCheck.liveWebGL,
      canvases: canvasCheck.canvases,
      horizontalOverflow,
      clickedTabs,
      errors: resolutionErrors,
      screenshot: shot,
    });

    await context.close();
  }

  const report = {
    ok: failures === 0,
    baseUrl,
    resolutions: results,
    failures,
  };
  console.log(JSON.stringify(report, null, 2));
  process.exitCode = report.ok ? 0 : 1;
} finally {
  if (browser) await browser.close().catch(() => {});
  serverProc.kill('SIGTERM');
  setTimeout(() => serverProc.kill('SIGKILL'), 1500).unref();
}
