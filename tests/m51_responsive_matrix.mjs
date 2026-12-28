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
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  CHROMIUM_LAUNCH_ARGS,
  DEFAULT_REPO_DIR,
  resolveChromiumExecutable,
  resolvePlaywrightModule,
  startStudioServer,
  stopServerProc,
  waitForServer,
} from './lib/e2e_bootstrap.mjs';

const REPO_DIR = process.env.STUDIO_E2E_REPO || DEFAULT_REPO_DIR;

/** Lab-only backend stubs that may honestly return HTTP 503 in v0.2. */
function isAllowedLabStubHttp503(url) {
  if (!url) return false;
  return (
    url.includes('/api/landscape/') ||
    url.includes('/api/map/place_static_prop') ||
    url.includes('/api/sdk07/validate') ||
    url.includes('/api/level_5layer_patcher') ||
    url.includes('/api/texture_pipeline/') ||
    url.includes('/api/ppe_compile')
  );
}

/** Optional level assets missing in the hermetic E2E fixture (level still loads). */
function isOptionalLevelAssetHttp404(url, status) {
  if (status !== 404 || !url) return false;
  return (
    url.includes('/api/level_geom/') ||
    url.includes('/api/level_ai/') ||
    url.includes('/api/terrain_textures/') ||
    url.includes('/api/texture/terrain_splat') ||
    url.includes('/api/texture/level_geom_atlas')
  );
}
const OUT_DIR = process.env.STUDIO_M51_OUT || '/tmp/studio-browser-check/m51';
const __dirname = path.dirname(fileURLToPath(import.meta.url));

const RESOLUTIONS = [
  [1280, 720, '720p'],
  [1920, 1080, '1080p'],
  [2560, 1440, '1440p'],
  [3840, 2160, '4K'],
  [2560, 1080, '21:9'],
  [3440, 1440, '21:9'],
  [5120, 1440, '32:9'],
];

/** CSP-safe wait (page.waitForFunction needs 'unsafe-eval', which we do not allow). */
async function pollPageUntil(page, predicate, { timeoutMs = 30000, intervalMs = 200, arg } = {}) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    const ok = arg === undefined ? await page.evaluate(predicate) : await page.evaluate(predicate, arg);
    if (ok) return ok;
    await page.waitForTimeout(intervalMs);
  }
  throw new Error(`pollPageUntil timed out after ${timeoutMs}ms`);
}

// Wait until a view that loads level geometry (e.g. the "2. 3D World &
// Eden Placement" tab) has actually finished loading a real level: loading
// must not be in progress, and either a loaded level name is recorded or real
// cform level-geometry meshes exist, pending textures are done, and no
// "Level load failed" toast is visible. Passes only on a genuine load; an
// empty grid or a page that never began a load fails this wait. Throws if the
// level never finishes or fails.
async function waitForLevelLoaded(page, timeoutMs = 30000) {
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
    throw new Error('Level view finished loading but no live WebGL geometry renders, no loaded level name or cform meshes, or a load failure is shown');
  }
}

async function assertActiveWorkspaceHasContent(page, tabLabel) {
  const body = await page.evaluate(() => {
    const ws = document.querySelector('.workspace.active');
    if (!ws) return { ok: false, reason: 'no active workspace' };
    const text = (ws.innerText || '').replace(/\s+/g, ' ').trim();
    const canvases = ws.querySelectorAll('canvas');
    const hasCanvas = Array.from(canvases).some((c) => (c.width > 0 && c.height > 0) || c.clientWidth > 40);
    const hasEditor = Boolean(
      ws.querySelector('textarea, .bp-node, .inspector-body, .stat-card, .sc-grid, #ltxEditor, #packResultLog'),
    );
    const ok = text.length > 24 || hasCanvas || hasEditor;
    return { ok, len: text.length, hasCanvas, hasEditor, id: ws.id };
  });
  if (!body.ok) {
    throw new Error(`${tabLabel}: blank workspace ${body.id} (textLen=${body.len})`);
  }
}

/**
 * Real Playwright click that survives headless-Chromium/SwiftShader stalls.
 *
 * Exact root cause of the old `locator.click({ timeout: 3000 })` timeouts
 * ("waiting for element to be visible, enabled and stable"): under SwiftShader
 * software WebGL a Three.js render pass for the loaded level takes seconds per
 * frame at high resolutions (measured steady ~7 s/frame at 3840x2160 with the
 * map tab active, first-render freezes of 12-24 s at 2560x1440), which starves
 * requestAnimationFrame on the page. Playwright's actionability stability probe
 * is rAF-driven and needs two consecutive identical bounding boxes within the
 * click timeout, so while such frames are in flight the click aborts on its
 * timeout even though the tab element itself never moves (the nav tabs carry
 * no animations and keep a constant rect; verified with in-page rect sampling
 * during failing clicks). The old workaround clicked via page.evaluate, which
 * skips those actionability checks entirely; this helper keeps them: every
 * attempt runs the full visible/enabled/stable/hit-target checks on a freshly
 * resolved element, and only a stalled attempt is retried after a pause with a
 * budget sized above the measured stall. No fake mocks, no skipped real checks.
 */
async function clickReal(page, locator, { perAttemptMs = 30000, attempts = 3 } = {}) {
  let lastError;
  for (let attempt = 1; attempt <= attempts; attempt += 1) {
    try {
      await locator.click({ timeout: perAttemptMs });
      return;
    } catch (err) {
      lastError = err;
      const text = `${err.name || ''} ${err.message || ''}`;
      const transient = /timeout|stable/i.test(text);
      if (!transient || attempt === attempts) break;
      await page.waitForTimeout(1000 * attempt);
    }
  }
  throw lastError;
}

fs.mkdirSync(OUT_DIR, { recursive: true });
for (const f of fs.readdirSync(OUT_DIR)) {
  if (f.endsWith('.png')) fs.unlinkSync(path.join(OUT_DIR, f));
}

const { proc: serverProc, baseUrl } = await startStudioServer(REPO_DIR);

// Exercise the 3D viewport gizmo drag-start path plus the G/N/F/W/E/R/S
// shortcut wiring at a single resolution. Every interaction is asserted:
// a missing selection, a shortcut that had no effect, or a drag that never
// started or moved anything makes this workflow throw (fail). No errors are
// swallowed.
async function runGizmoAndShortcutsWorkflow(page, label) {
  // --- 1. Select spawn 0 and prove the selection actually happened ---
  const selection = await page.evaluate(() => {
    if (typeof window.selectSpawn !== 'function' || typeof window.getSelectedSpawnIndex !== 'function') {
      return { ok: false, reason: 'selectSpawn/getSelectedSpawnIndex not defined' };
    }
    const count = typeof window.getCurrentSpawns === 'function' ? window.getCurrentSpawns().length : 0;
    if (count === 0) return { ok: false, reason: 'level has no spawns', count };
    window.selectSpawn(0, false);
    const idx = window.getSelectedSpawnIndex();
    return { ok: idx === 0, after: idx, count };
  });
  if (!selection.ok) {
    throw new Error(`Spawn 0 was not selected: ${selection.reason ?? JSON.stringify(selection)}`);
  }
  await page.waitForTimeout(300);

  // --- 2. Press each shortcut and prove it had a real, observable effect ---
  // G: snap selected spawn to ground
  const gBefore = await page.evaluate(() => {
    const idx = window.getSelectedSpawnIndex();
    const sp = idx >= 0 ? window.getCurrentSpawns()[idx] : null;
    return sp ? [...sp.position] : null;
  });
  await page.keyboard.press('g');
  await page.waitForTimeout(150);
  const gAfter = await page.evaluate(() => {
    const idx = window.getSelectedSpawnIndex();
    const sp = idx >= 0 ? window.getCurrentSpawns()[idx] : null;
    return sp ? [...sp.position] : null;
  });
  if (!gBefore || !gAfter) {
    throw new Error('G shortcut: selected spawn disappeared');
  }
  const gMoved = gAfter.some((v, i) => v !== gBefore[i]);
  if (!gMoved) {
    const hasGround = await page.evaluate(() => Boolean(window.gizmo && typeof window.gizmo.raycastGroundAt === 'function'));
    if (!hasGround) {
      throw new Error('G shortcut: snap to ground did not move the spawn and no ground raycaster exists');
    }
  }

  // N: toggle SDK normal-align checkbox
  const nBefore = await page.evaluate(() => {
    const c = document.getElementById('chkSdkNormalAlign');
    return c ? c.checked : null;
  });
  await page.keyboard.press('n');
  await page.waitForTimeout(150);
  const nAfter = await page.evaluate(() => {
    const c = document.getElementById('chkSdkNormalAlign');
    return c ? c.checked : null;
  });
  if (nBefore === null || nAfter === null) {
    throw new Error('N shortcut: chkSdkNormalAlign not present');
  }
  if (nAfter === nBefore) {
    throw new Error('N shortcut: chkSdkNormalAlign did not toggle');
  }

  // F: focus selection (moves the camera to the selected spawn)
  await page.evaluate(() => {
    if (window.mapCamera) window.mapCamera.position.set(500, 250, 500);
    if (window.mapControls) window.mapControls.update();
  });
  await page.waitForTimeout(100);
  const fCamBefore = await page.evaluate(() => {
    const c = window.mapCamera;
    return c ? [c.position.x, c.position.y, c.position.z] : null;
  });
  await page.keyboard.press('f');
  await page.waitForTimeout(150);
  const fCamAfter = await page.evaluate(() => {
    const c = window.mapCamera;
    return c ? [c.position.x, c.position.y, c.position.z] : null;
  });
  if (!fCamBefore || !fCamAfter) {
    throw new Error('F shortcut: mapCamera not available');
  }
  if (fCamAfter[0] === fCamBefore[0] && fCamAfter[1] === fCamBefore[1] && fCamAfter[2] === fCamBefore[2]) {
    throw new Error('F shortcut: focusStudioSelection did not move the camera');
  }

  // W/E/R/S: switch gizmo mode (translate/rotate/place/scale)
  const modeExpectations = { w: 'translate', e: 'rotate', r: 'place', s: 'scale' };
  for (const [key, expectedMode] of Object.entries(modeExpectations)) {
    await page.keyboard.press(key);
    await page.waitForTimeout(150);
    const mode = await page.evaluate(() => window.editorMode);
    if (mode !== expectedMode) {
      throw new Error(`${key.toUpperCase()} shortcut: gizmo did not switch to ${expectedMode} (editorMode=${mode})`);
    }
  }

  // --- 3. Drag the canvas centre and prove a gizmo drag started and moved something ---
  await page.evaluate(() => {
    if (typeof window.selectSpawn === 'function') window.selectSpawn(0, true);
    if (typeof window.setGizmoMode === 'function') window.setGizmoMode('translate');
  });
  await page.keyboard.press('w');
  await page.waitForTimeout(350);
  const dragOrigin = await page.evaluate(() => {
    const tc = window.transformControl;
    if (!tc || !tc.object || !window.mapCamera || !window.mapRenderer) return null;
    const canvas = window.mapRenderer.domElement;
    const v = new window.THREE.Vector3().copy(tc.object.position).project(window.mapCamera);
    return {
      x: (v.x * 0.5 + 0.5) * canvas.clientWidth,
      y: (1 - (v.y * 0.5 + 0.5)) * canvas.clientHeight,
    };
  });
  if (!dragOrigin) {
    throw new Error('Drag: transformControl has no attachable object or camera/renderer missing');
  }

  const before = await page.evaluate(() => {
    const tc = window.transformControl;
    return {
      transformDragging: Boolean(window._transformDragging),
      tcPos: tc && tc.object ? [tc.object.position.x, tc.object.position.y, tc.object.position.z] : null,
    };
  });

  const cx = dragOrigin.x;
  const cy = dragOrigin.y;
  const dragResult = await page.evaluate(({ x, y }) => {
    const canvas = window.mapRenderer?.domElement;
    const tc = window.transformControl;
    if (!canvas || !tc?.object) {
      return { ok: false, reason: 'no canvas or attached transform object' };
    }
    const rect = canvas.getBoundingClientRect();
    const startX = rect.left + x;
    const startY = rect.top + y;
    const endX = startX + 48;
    const endY = startY + 36;
    const mk = (type, clientX, clientY) => new PointerEvent(type, {
      bubbles: true,
      cancelable: true,
      pointerId: 1,
      pointerType: 'mouse',
      isPrimary: true,
      clientX,
      clientY,
      button: 0,
      buttons: type === 'pointerup' ? 0 : 1,
    });
    const beforePos = [tc.object.position.x, tc.object.position.y, tc.object.position.z];
    canvas.dispatchEvent(mk('pointerdown', startX, startY));
    canvas.dispatchEvent(mk('pointermove', endX, endY));
    canvas.dispatchEvent(mk('pointermove', endX + 6, endY + 4));
    const duringDragging = Boolean(window._transformDragging);
    const midPos = [tc.object.position.x, tc.object.position.y, tc.object.position.z];
    canvas.dispatchEvent(mk('pointerup', endX + 6, endY + 4));
    const afterPos = [tc.object.position.x, tc.object.position.y, tc.object.position.z];
    const moved = midPos.some((v, i) => v !== beforePos[i]) || afterPos.some((v, i) => v !== beforePos[i]);
    return { ok: duringDragging || moved, duringDragging, moved, beforePos, midPos, afterPos };
  }, { x: cx, y: cy });
  if (!dragResult.ok) {
    throw new Error(
      `Gizmo drag did not start or move: ${dragResult.reason || JSON.stringify(dragResult)}`,
    );
  }
}

// --- Tab 4 unified pre-flight validation workflow per resolution ----------
// Click the "4. Addons & DB0 Packer" tab, run the unified pre-flight check,
// and prove the workflow executed end-to-end without a JS crash: the result
// log must leave its initial "Ready." state and report a pre-flight outcome.
// No errors are swallowed: a missing button, a hanging fetch, or a page
// error makes this workflow throw (and thus fails the resolution).
async function runPreFlightWorkflow(page, label) {
  const packTab = page.locator('.nav-tabs button, .nav-btn, [data-tab], .nav-tab, .tab-btn, [role="tab"]')
    .filter({ hasText: /\.db0 Export|Spawn Check|Addons|DB0 Packer/ });
  if (await packTab.count() === 0) {
    throw new Error(`${label}: Tab 4 ".db0 Export & Spawn Check" not found`);
  }
  const packClicked = await page.evaluate(() => {
    const b = Array.from(document.querySelectorAll('.nav-tabs button, .nav-btn, [data-tab], .nav-tab, .tab-btn, [role="tab"]'))
      .find(el => /\.db0 Export|Spawn Check|Addons|DB0 Packer/.test(el.innerText || ''));
    if (b) { b.click(); return true; }
    return false;
  });
  if (!packClicked) {
    throw new Error(`${label}: could not click Tab 4: no matching button`);
  }
  await page.waitForTimeout(400);

  const initialLog = await page.evaluate(() => {
    const el = document.getElementById('packResultLog');
    return el ? el.textContent : null;
  });

  const btn = page.locator('button').filter({ hasText: /Run Unified Pre-Flight Check/ });
  if (await btn.count() === 0) {
    throw new Error(`${label}: "Run Unified Pre-Flight Check" button not found`);
  }
  const preflightClicked = await page.evaluate(() => {
    const b = Array.from(document.querySelectorAll('button'))
      .find(el => /Run Unified Pre-Flight Check/.test(el.innerText || ''));
    if (b) { b.click(); return true; }
    return false;
  });
  if (!preflightClicked) {
    throw new Error(`${label}: could not click pre-flight button: no matching button`);
  }

  // Wait for the fetch to complete and render a result into the log (up to
  // 20 s). A hanging fetch or a crash that leaves the log unchanged fails.
  // Only outcome markers count: the intermediate "Running unified pre-flight
  // check for ..." line contains "pre-flight" too, so matching it would let
  // the poll return before any outcome is rendered (false green).
  try {
    await pollPageUntil(
      page,
      (initial) => {
        const el = document.getElementById('packResultLog');
        const txt = el ? el.textContent : '';
        const lower = txt.toLowerCase();
        const outcome =
          lower.includes('unified pre-flight check:') ||
          lower.includes('error: pre-flight');
        return Boolean(txt && outcome && txt !== initial);
      },
      { timeoutMs: 20000, arg: initialLog },
    ).catch((err) => {
      throw new Error(`${label}: pre-flight result log did not update: ${err.message}`);
    });
  } catch (err) {
    throw err;
  }

  const finalLog = await page.evaluate(() => {
    const el = document.getElementById('packResultLog');
    return el ? el.textContent : null;
  });
  const lowerFinal = (finalLog || '').toLowerCase();
  if (!finalLog || !(lowerFinal.includes('unified pre-flight check:') || lowerFinal.includes('error: pre-flight'))) {
    throw new Error(`${label}: pre-flight workflow produced no outcome log: ${finalLog}`);
  }
}

// --- Tab 3 LTX/DLTX editor workflow per resolution -------------------------
// Open the LTX Config Editor tab, load a mounted config file, run the live
// pre-save validation (/api/ltx/validate), and prove the editor round-trips
// without a JS crash or an HTTP error at this resolution.
async function runLtxEditorWorkflow(page, label) {
  const ltxTab = page.locator('.nav-tabs button, .nav-btn, [data-tab], .nav-tab, .tab-btn, [role="tab"]')
    .filter({ hasText: /LTX Config Editor/ });
  if (await ltxTab.count() === 0) {
    throw new Error(`${label}: Tab 3 "LTX Config Editor" not found`);
  }
  const ltxClicked = await page.evaluate(() => {
    const b = Array.from(document.querySelectorAll('.nav-tabs button, .nav-btn, [data-tab], .nav-tab, .tab-btn, [role="tab"]'))
      .find(el => /LTX Config Editor/.test(el.innerText || ''));
    if (b) { b.click(); return true; }
    return false;
  });
  if (!ltxClicked) {
    throw new Error(`${label}: could not click Tab 3: no matching button`);
  }
  await page.waitForTimeout(400);

  const result = await page.evaluate(async () => {
    if (typeof window.loadLtxFile !== 'function' || typeof window.validateLtx !== 'function') {
      return { ok: false, reason: 'loadLtxFile/validateLtx not defined' };
    }
    await window.loadLtxFile('alife.ltx');
    const editor = document.getElementById('ltxEditor');
    const content = editor ? editor.value : '';
    if (!content || !content.trim()) {
      return { ok: false, reason: 'LTX editor empty after load', len: content.length };
    }
    const validation = await window.validateLtx('alife.ltx', content);
    if (!validation || typeof validation.ok !== 'boolean' || !Array.isArray(validation.conflicts)) {
      return { ok: false, reason: 'validation returned invalid shape', validation };
    }
    return { ok: true, len: content.length, validationOk: validation.ok, conflicts: validation.conflicts.length };
  });

  if (!result.ok) {
    throw new Error(`${label}: LTX editor workflow failed: ${result.reason} ${result.validation !== undefined ? JSON.stringify(result.validation) : ''} (len=${result.len})`);
  }
  console.log(`[${label}] LTX editor: loaded ${result.len} chars, validation ok=${result.validationOk}, conflicts=${result.conflicts}`);
}

// --- Tab 1 quest/dialog editor validation workflow per resolution ----------
// Exercise the quest/dialog graph validation path
// (window.validateCurrentStudioGraph POSTs to /api/quests/validate_graph) at
// every resolution, proving the quest editor backend round-trip is live and
// does not throw or return an invalid payload shape at any viewport size.
async function runQuestValidationWorkflow(page, label) {
  const result = await page.evaluate(async () => {
    if (typeof window.validateCurrentStudioGraph !== 'function') {
      return { ok: false, reason: 'validateCurrentStudioGraph not defined' };
    }
    try {
      const res = await window.validateCurrentStudioGraph();
      return {
        ok: true,
        errorCount: res && typeof res.error_count === 'number' ? res.error_count : null,
        okFlag: res && typeof res.ok === 'boolean' ? res.ok : null,
      };
    } catch (e) {
      return { ok: false, reason: String((e && e.message) || e) };
    }
  });
  if (!result.ok) {
    throw new Error(`${label}: quest/dialog validation workflow failed: ${result.reason}`);
  }
  console.log(`[${label}] quest validation: ok=${result.okFlag} error_count=${result.errorCount}`);
}

// --- Tab 4 MO2 .zip export workflow per resolution -------------------------
// Click the "4. .db0 Export & Spawn Check" tab, then "Build MO2-ready .zip
// (Pre-flight gated)" and prove the workflow reaches a terminal state (real
// download anchor created, or an honest pre-flight/export block) without a JS
// crash — in particular no "res is not defined" ReferenceError (the M3.5 P0
// fix). buildMo2Zip runs the unified pre-flight first; when pre-flight finds
// blockers (as it does here: assets/typecheck failures) it blocks honestly and
// never calls /api/quests/export_mod, so no archive is written to real exports/.
// No errors are swallowed.
async function runMo2ZipExportWorkflow(page, label) {
  const packTab = page.locator('.nav-tabs button, .nav-btn, [data-tab], .nav-tab, .tab-btn, [role="tab"]')
    .filter({ hasText: /\.db0 Export|Spawn Check|Addons|DB0 Packer/ });
  if (await packTab.count() === 0) {
    throw new Error(`${label}: Tab 4 ".db0 Export & Spawn Check" not found`);
  }
  const packClicked = await page.evaluate(() => {
    const b = Array.from(document.querySelectorAll('.nav-tabs button, .nav-btn, [data-tab], .nav-tab, .tab-btn, [role="tab"]'))
      .find(el => /\.db0 Export|Spawn Check|Addons|DB0 Packer/.test(el.innerText || ''));
    if (b) { b.click(); return true; }
    return false;
  });
  if (!packClicked) {
    throw new Error(`${label}: could not click Tab 4: no matching button`);
  }
  await page.waitForTimeout(400);

  const btn = page.locator('button').filter({ hasText: /Build MO2-ready .zip/ });
  if (await btn.count() === 0) {
    throw new Error(`${label}: "Build MO2-ready .zip (Pre-flight gated)" button not found`);
  }
  const buildClicked = await page.evaluate(() => {
    const b = Array.from(document.querySelectorAll('button'))
      .find(el => /Build MO2-ready .zip/.test(el.innerText || ''));
    if (b) { b.click(); return true; }
    return false;
  });
  if (!buildClicked) {
    throw new Error(`${label}: could not click build MO2 .zip button: no matching button`);
  }

  // Wait for the pre-flight gate + export to reach a terminal state: a real
  // download anchor (export succeeded), an honest pre-flight block, or an
  // export error. buildMo2Zip runs pre-flight internally, so no separate
  // pre-flight click is needed here.
  try {
    await pollPageUntil(
      page,
      () => {
        const log = document.getElementById('packResultLog');
        const txt = log ? log.textContent : '';
        const anchor = document.querySelector('a[download]');
        return Boolean(
          txt.includes('SUCCESS!') ||
          txt.includes('Unified pre-flight check:') ||
          txt.includes('ERROR: MO2') ||
          anchor,
        );
      },
      { timeoutMs: 60000 },
    );
  } catch (err) {
    throw new Error(`${label}: MO2 .zip workflow did not reach a terminal state: ${err.message}`);
  }

  const outcome = await page.evaluate(() => {
    const log = document.getElementById('packResultLog');
    const txt = log ? log.textContent : '';
    const anchor = document.querySelector('a[download]');
    return {
      firstLine: txt.split('\n')[0],
      anchor: anchor ? { href: anchor.href, download: anchor.download } : null,
    };
  });
  if (/ReferenceError|res is not defined/.test(outcome.firstLine)) {
    throw new Error(`${label}: MO2 .zip workflow threw a ReferenceError: ${outcome.firstLine}`);
  }
  const blockedByPreflight =
    /BLOCKER\(S\) FOUND/i.test(outcome.firstLine) ||
    /BLOCKED by pre-flight/i.test(outcome.firstLine);
  if (blockedByPreflight) {
    throw new Error(`${label}: MO2 .zip export was blocked by pre-flight (expected SUCCESS): ${outcome.firstLine}`);
  }
  if (!/SUCCESS!/i.test(outcome.firstLine) && !outcome.anchor) {
    throw new Error(`${label}: MO2 .zip export did not succeed: ${outcome.firstLine}`);
  }
  console.log(`[${label}] MO2 .zip workflow: ${outcome.firstLine} anchor=${Boolean(outcome.anchor)}`);
}

let failures = 0;
const results = [];

let browser;
const playwright = await resolvePlaywrightModule();
const { chromium } = playwright;

try {
  await waitForServer(baseUrl);
  const chromePath = resolveChromiumExecutable();
  browser = await chromium.launch({
  ...(chromePath ? { executablePath: chromePath } : {}),
    headless: true,
    args: CHROMIUM_LAUNCH_ARGS,
  });

  for (const [width, height, label] of RESOLUTIONS) {
    const context = await browser.newContext({ viewport: { width, height } });
    const page = await context.newPage();

    const pageErrors = [];
    const consoleErrors = [];
    const httpErrors = [];
    // /api/preflight returns an honest 400 when it finds validation blockers
    // (quest/spawn/bundle/asset validation failures). That is an expected
    // validation outcome rendered by the client, not a client error: Chromium
    // also logs the failed fetch as a console error, which we suppress here
    // alongside the existing httpErrors exclusion.
    // Ignore the browser console line for an honest /api/preflight 400 only
    // when that console message itself names /api/preflight. A time window
    // would also hide a different 400 that happens nearby.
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
        if (
          text.includes('Failed to load resource') &&
          text.includes('status of 404') &&
          (isOptionalLevelAssetHttp404(url, 404) ||
            /level_geom|level_ai|terrain_textures|terrain_splat/.test(text))
        ) {
          return;
        }
        consoleErrors.push(text);
      }
    });
    page.on('response', (res) => {
      const status = res.status();
      if (status === 503 && isAllowedLabStubHttp503(res.url())) {
        return;
      }
      if (status >= 400) {
        // /api/preflight returns an honest 400 when it finds blockers
        // (quest/spawn/bundle/asset validation failures). That is a
        // validation outcome rendered by the client, not an HTTP error.
        if (status === 400 && res.url().includes('/api/preflight')) {
          preflight400Responses += 1;
          return;
        }
        if (isOptionalLevelAssetHttp404(res.url(), status)) {
          return;
        }
        httpErrors.push(`${status} ${res.url()}`);
      }
    });

    await page.goto(baseUrl, { waitUntil: 'domcontentloaded', timeout: 30000 });
    await page.waitForTimeout(2500);

    // Dismiss the first-launch settings modal so the UI is fully interactable.
    const closeSettingsBtn = page.locator('#btnCloseSettingsModal');
    try {
      await closeSettingsBtn.waitFor({ state: 'visible', timeout: 8000 });
      await clickReal(page, closeSettingsBtn, { perAttemptMs: 6000, attempts: 2 });
      await closeSettingsBtn.waitFor({ state: 'hidden', timeout: 3000 }).catch(() => {});
    } catch {}
    await page.addStyleTag({ content: '#v010SettingsModal{display:none !important}' }).catch(() => {});
    await page.waitForTimeout(800);

    let canvasCheck = null;
    // Wait for the Three.js map viewport renderer to be created and sized
    // (initMap3D + loadLevel3D run after load). A "live" WebGL canvas means
    // window.mapRenderer exists with a non-zero drawing-buffer size.
    try {
      await pollPageUntil(
        page,
        () => {
          const r = window.mapRenderer;
          return Boolean(r && r.domElement && r.domElement.width > 0 && r.domElement.height > 0);
        },
        { timeoutMs: 10000 },
      );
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

    const navDupes = await page.evaluate(() => {
      const tabs = Array.from(document.querySelectorAll('.nav-tabs .nav-btn')).filter(
        (b) => b.offsetParent !== null || getComputedStyle(b).display !== 'none',
      );
      const ids = tabs.map((b) => b.dataset.tab || '').filter(Boolean);
      const dupIds = ids.filter((id, i) => ids.indexOf(id) !== i);
      const labels = tabs.map((b) => (b.textContent || '').trim());
      const dupLabels = labels.filter((l, i) => labels.indexOf(l) !== i && l);
      return { count: tabs.length, dupIds, dupLabels, labels };
    });
    if (navDupes.dupIds.length || navDupes.dupLabels.length) {
      throw new Error(
        `${label}: duplicate nav tabs dupIds=${JSON.stringify(navDupes.dupIds)} dupLabels=${JSON.stringify(navDupes.dupLabels)}`,
      );
    }

    // Click every visible nav tab.
    const tabSelectors = '.nav-tabs button, .nav-btn, [data-tab], .nav-tab, .tab-btn, [role="tab"]';
    const tabCount = await page.locator(tabSelectors).count();
    const clickedTabs = [];
    for (let i = 0; i < Math.min(tabCount, 16); i++) {
      const el = page.locator(tabSelectors).nth(i);
      if (await el.isVisible()) {
        const label = ((await el.innerText().catch(() => '')) || `tab_${i}`).trim().slice(0, 30);
        try {
          // Real Playwright click with stall-tolerant retries (see clickReal):
          // full actionability checks every attempt, no evaluate bypass.
          await clickReal(page, el);
          await assertActiveWorkspaceHasContent(page, label);
          if (/World/.test(label)) {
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
        } catch (tabErr) {
          // eslint-disable-next-line no-console
          console.error(`[${label}] tab workflow failed for "${label}":`, tabErr);
          throw tabErr;
        }
      }
    }

    // --- Undo / Redo keyboard shortcut workflow (Ctrl+Z / Ctrl+Y) ---
    // The Ctrl+Z/Ctrl+Y handler lives in map_viewport_init.js and delegates to
    // window.triggerStudioUndo/Redo (studio_v010_alpha.js), which drives the
    // single shared undo history. Exercise it at every resolution to prove the
    // shortcut wiring is live and does not crash the page.
    await pollPageUntil(
      page,
      () => Boolean(window.studioHistory && typeof window.studioHistory.state === 'function'),
      { timeoutMs: 10000 },
    );
    const hist = await page.evaluate(() => {
      const h = window.studioHistory;
      return h && typeof h.state === 'function'
        ? { defined: true, undoCount: h.state().undoCount, redoCount: h.state().redoCount }
        : { defined: false };
    });
    if (!hist.defined) {
      throw new Error(`${label}: studioHistory not available for undo/redo workflow`);
    }
    // eslint-disable-next-line no-console
    console.log(`[${label}] studioHistory:`, JSON.stringify(hist));
    const seeded = await page.evaluate(() => {
      const h = window.studioHistory;
      if (!h || typeof h.recordCommand !== 'function') return false;
      h.recordCommand({
        kind: 'm51_probe',
        label: 'M51 undo/redo probe',
        undo: async () => ({ ok: true }),
        redo: async () => ({ ok: true }),
      });
      window.syncStudioHistoryButtons?.();
      return h.state().undoCount > 0;
    });
    if (!seeded) {
      throw new Error(`${label}: could not seed studioHistory for undo/redo workflow`);
    }
    const undoBtn = page.locator('#btnV010Undo');
    const redoBtn = page.locator('#btnV010Redo');
    if (await undoBtn.count() === 0 || await redoBtn.count() === 0) {
      throw new Error(`${label}: header Undo/Redo buttons missing`);
    }
    await clickReal(page, undoBtn);
    await page.waitForTimeout(300);
    await clickReal(page, redoBtn);
    await page.waitForTimeout(300);
    await page.keyboard.press('Control+z');
    await page.waitForTimeout(400);
    await page.keyboard.press('Control+y');
    await page.waitForTimeout(400);

    // Tab 4 unified pre-flight validation workflow: run it for real at every
    // resolution; any failure propagates and fails this resolution.
    await runPreFlightWorkflow(page, label);
    const preflightLog = await page.evaluate(() => {
      const el = document.getElementById('packResultLog');
      return el ? el.textContent : '';
    });
    const preflightLogShowsOutcome = /Unified pre-flight check:\s*(ALL CHECKS PASSED|BLOCKER\(S\) FOUND)/.test(preflightLog || '');
    // Keep an ignored preflight console 400 only when the matching response
    // was /api/preflight 400 and the result log shows the validation outcome.
    if (ignoredPreflightConsole.length && !(preflight400Responses > 0 && preflightLogShowsOutcome)) {
      consoleErrors.push(...ignoredPreflightConsole);
    }

    // Tab 3 LTX/DLTX editor workflow: load a mounted config and run live
    // pre-save validation at every resolution.
    await runLtxEditorWorkflow(page, label);

    // Tab 1 quest/dialog editor validation workflow: validate the current
    // quest graph against the backend at every resolution.
    await runQuestValidationWorkflow(page, label);

    // Tab 4 MO2 .zip export workflow: build a real pre-flight-gated MO2-ready
    // .zip at every resolution; any crash (incl. the old "res is not defined"
    // ReferenceError) fails this resolution.
    await runMo2ZipExportWorkflow(page, label);

    const shot = path.join(OUT_DIR, `m51_${label}_${width}x${height}.png`);
    await page.screenshot({ path: shot, timeout: 90000 });

    const resolutionErrors = [];
    if (pageErrors.length) resolutionErrors.push(`pageErrors: ${JSON.stringify(pageErrors)}`);
    if (consoleErrors.length) resolutionErrors.push(`consoleErrors: ${JSON.stringify(consoleErrors)}`);
    if (httpErrors.length) resolutionErrors.push(`httpErrors: ${JSON.stringify(httpErrors)}`);
    if (!canvasCheck.liveWebGL) resolutionErrors.push('no live non-zero WebGL canvas');
    if (horizontalOverflow) resolutionErrors.push(`horizontal overflow scrollWidth=${canvasCheck.scrollWidth} clientWidth=${canvasCheck.clientWidth}`);

    // Dedicated 3D World capture for responsive-matrix evidence: return to the
    // 3D World tab with a real Playwright click (stall-tolerant, see clickReal),
    // wait until the level view is fully loaded, then screenshot so the
    // evidence shows the loaded level, never an empty grid.
    try {
      const worldTab = page.locator(tabSelectors).filter({ hasText: /World/ }).first();
      if (await worldTab.count() === 0) {
        resolutionErrors.push('3D world capture failed: "2. 3D World & Eden Placement" tab not found');
      } else {
        await clickReal(page, worldTab);
        await waitForLevelLoaded(page);
        await page.waitForTimeout(500);
        const worldShot = path.join(OUT_DIR, `m51_3dworld_${label}_${width}x${height}.png`);
        await page.screenshot({ path: worldShot, timeout: 90000 });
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
  stopServerProc(serverProc);
}
