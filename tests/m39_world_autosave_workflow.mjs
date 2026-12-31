// R1 (endless-v02-029-ux) World-tab workflow: inspector edit -> live
// auto-save -> reload -> persisted spawn.
//
// Regression: triggerAutoSaveSpawns() read window.levelLoading /
// window.loadedLevelName, which are never assigned, so with Auto-Save
// checked every inspector edit silently skipped /api/save_spawns and the
// "Live Auto-Save..." state never completed.  The fix routes the guard
// through map_viewport_state_core.js (the same state saveCurrentSpawns
// uses).  This test drives the real UI in Chromium and proves the edit is
// persisted after a full page reload.
import fs from 'node:fs';
import path from 'node:path';
import {
  DEFAULT_REPO_DIR, startStudioServer, stopServerProc, resolvePlaywrightModule,
  CHROMIUM_LAUNCH_ARGS, waitForServer,
} from './lib/e2e_bootstrap.mjs';

const REPO = process.env.STUDIO_E2E_REPO || DEFAULT_REPO_DIR;
const SPAWNS_DIR = path.join(REPO, 'projects', 'default', 'spawns');
const AUTOSAVE_DIR = path.join(REPO, 'projects', 'default', 'autosave');

// The e2e server uses the real studio root for project spawn files, so the
// workflow test snapshots and restores the mutable project runtime state to
// keep the working tree clean between runs.
function copyTree(src, dest) {
  fs.rmSync(dest, { recursive: true, force: true });
  fs.mkdirSync(dest, { recursive: true });
  if (fs.existsSync(src)) fs.cpSync(src, dest, { recursive: true });
}
function snapshotTree(dir) {
  const bak = `${dir}.m39-bak`;
  const existed = fs.existsSync(dir);
  if (existed) copyTree(dir, bak);
  else fs.rmSync(bak, { recursive: true, force: true });
  return { dir, bak, existed };
}
function restoreTree(snap) {
  if (snap.existed) copyTree(snap.bak, snap.dir);
  else fs.rmSync(snap.dir, { recursive: true, force: true });
  if (fs.existsSync(snap.bak)) fs.rmSync(snap.bak, { recursive: true, force: true });
}

const pw = await resolvePlaywrightModule();
const chromium = pw.chromium || pw.default?.chromium;
const exe = process.env.CHROME_PATH
  || (process.env.HOME || '') + '/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome';

const failures = [];
function check(name, cond, extra) {
  if (cond) console.log(`PASS - ${name}`);
  else { failures.push(name); console.error(`FAIL - ${name}`, extra ?? ''); }
}

const { proc, baseUrl } = await startStudioServer(REPO);
await waitForServer(baseUrl);
const bakSpawns = snapshotTree(SPAWNS_DIR);
const bakAutosave = snapshotTree(AUTOSAVE_DIR);
let browser;
try {
  browser = await chromium.launch({ headless: true, executablePath: exe, args: CHROMIUM_LAUNCH_ARGS });
  const context = await browser.newContext({ viewport: { width: 1920, height: 1080 } });
  const page = await context.newPage();
  const pageErrors = [];
  const consoleErrors = [];
  const httpErrors = [];
  page.on('pageerror', (e) => pageErrors.push(e.message));
  page.on('console', (m) => { if (m.type() === 'error') consoleErrors.push(m.text()); });
  page.on('response', (res) => {
    if (res.status() >= 400 && res.status() !== 503) httpErrors.push(`${res.status()} ${res.url()}`);
  });
  const saveRequests = [];
  page.on('request', (r) => {
    if (r.url().includes('/api/save_spawns')) saveRequests.push(r.postData());
  });

  await page.goto(baseUrl, { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => typeof window.studioStore === 'object'
    && typeof window.studioStore.getState === 'function', null, { timeout: 20000 });

  const openWorld = () => page.evaluate(() => {
    const tabs = Array.from(document.querySelectorAll('.nav-tabs button, .nav-tabs .tab-btn, .nav-tabs a'));
    const t = tabs.find((x) => /world|eden|3d map/i.test(x.textContent || ''));
    if (t) t.click();
  });
  const waitForLevel = () => page.waitForFunction(() => {
    if (window.__levelLoading === true) return false;
    const name = window.__loadedLevelName;
    const group = window.spawnGroup;
    const failed = document.getElementById('studioNonBlockingToast')?.textContent?.includes('Level load failed');
    const pending = Number(window.__pendingLevelTextures || 0);
    const saveBtn = document.getElementById('btnSaveSpawns');
    return Boolean(name) && group && group.children.length > 0 && !failed
      && pending === 0 && saveBtn && !saveBtn.disabled;
  }, null, { timeout: 60000 });

  await openWorld();
  await waitForLevel();
  // Let any deferred OGF/texture batches settle before the edit so the
  // 450ms auto-save debounce is not starved by first-load rendering.
  await page.waitForTimeout(1000);
  await page.evaluate(() => window.selectSpawn(0, true));

  const before = await page.evaluate(() => ({
    y: window.getCurrentSpawns()[window.getSelectedSpawnIndex()].position[1],
  }));
  const targetY = Number((before.y + 17.5).toFixed(3));
  await page.evaluate((y) => {
    const el = document.getElementById('inspPosY');
    el.value = String(y);
    el.dispatchEvent(new Event('input', { bubbles: true }));
  }, targetY);

  let saveStatus = '';
  try {
    saveStatus = await page.waitForFunction(() => {
      const st = document.getElementById('saveSpawnStatus')?.textContent || '';
      if (/Spawns saved/.test(st)) return st;
      if (/Spawn save failed/i.test(st)) return st;
      return null;
    }, null, { timeout: 30000 });
  } catch (e) {
    saveStatus = await page.evaluate(() => document.getElementById('saveSpawnStatus')?.textContent || '');
  }

  check('live auto-save issues /api/save_spawns after an inspector edit', saveRequests.length > 0,
    `requests=${saveRequests.length}`);
  check('auto-save payload contains the edited Y',
    saveRequests.some((b) => b.includes(String(targetY))), `target=${targetY}`);
  check('auto-save reports success for the loaded level',
    /Spawns saved for l01_escape/.test(saveStatus), saveStatus);
  check('auto-save does not leave the transient Live Auto-Save state',
    !/Live Auto-Save/.test(saveStatus), saveStatus);

  // Full round trip: reload the app and prove the edited spawn persisted.
  await page.reload({ waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => typeof window.studioStore === 'object'
    && typeof window.studioStore.getState === 'function', null, { timeout: 20000 });
  await openWorld();
  await waitForLevel();
  await page.evaluate(() => window.selectSpawn(0, true));
  const afterReload = await page.evaluate(() => ({
    y: window.getCurrentSpawns()[window.getSelectedSpawnIndex()].position[1],
    name: window.__loadedLevelName,
  }));
  check('reloaded level is l01_escape', afterReload.name === 'l01_escape', afterReload.name);
  check('edited spawn Y persisted across reload',
    Math.abs(afterReload.y - targetY) < 1e-6,
    `before=${before.y} target=${targetY} after=${afterReload.y}`);

  const optional404 = (u) => /\/api\/(level_geom|level_ai|terrain_textures|texture\/terrain_splat|texture\/level_geom_atlas)(?:\?|$)/.test(u);
  const realHttpErrors = httpErrors.filter((e) => !optional404(e.split(' ').slice(1).join(' ')));
  check('no unexpected page errors', pageErrors.length === 0, pageErrors);
  check('no unexpected console errors',
    consoleErrors.filter((t) => !/Failed to load resource/i.test(t)).length === 0,
    consoleErrors.filter((t) => !/Failed to load resource/i.test(t)));
  check('no unexpected HTTP errors', realHttpErrors.length === 0, realHttpErrors);
} finally {
  if (browser) await browser.close();
  stopServerProc(proc);
  restoreTree(bakSpawns);
  restoreTree(bakAutosave);
}
console.log(`\nWORLD_AUTOSAVE_FAILURES=${failures.length}`);
if (failures.length) process.exit(1);
console.log('WORLD_AUTOSAVE_PASS');