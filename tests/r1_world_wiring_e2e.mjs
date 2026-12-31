// R1 World-tab wiring E2E (real browser, hermetic e2e fixture).
//
// Regression coverage for the split that left these inline-handler globals
// undefined and broke the level load with "updateUndoRedoButtons is not
// defined": the level must finish loading, the spawn gizmo must attach, the
// Inspector must commit edits (and reject non-finite input without writing 0),
// and the logic-zones / spawn-model toggles must not throw.
import fs from 'node:fs';
import {
  DEFAULT_REPO_DIR, startStudioServer, stopServerProc, resolvePlaywrightModule,
  CHROMIUM_LAUNCH_ARGS, waitForServer,
} from './lib/e2e_bootstrap.mjs';

const REPO = process.env.STUDIO_E2E_REPO || DEFAULT_REPO_DIR;
const pw = await resolvePlaywrightModule();
const chromium = pw.chromium || pw.default?.chromium;
const exe = process.env.CHROME_PATH
  || (process.env.HOME || '') + '/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome';

const failures = [];
const isRed = (v) => v === '#d29a86' || v === 'rgb(210, 154, 134)';
function check(name, cond, extra) {
  if (cond) console.log(`PASS - ${name}`);
  else { failures.push(name); console.error(`FAIL - ${name}`, extra ?? ''); }
}

const { proc, baseUrl } = await startStudioServer(REPO);
await waitForServer(baseUrl);
let browser;
try {
  browser = await chromium.launch({ headless: true, executablePath: exe, args: CHROMIUM_LAUNCH_ARGS });
  const context = await browser.newContext({ viewport: { width: 1920, height: 1080 } });
  const page = await context.newPage();
  const pageErrors = [];
  const consoleErrors = [];
  page.on('pageerror', e => pageErrors.push(e.message));
  page.on('console', m => { if (m.type() === 'error') consoleErrors.push(m.text()); });
  await page.goto(baseUrl, { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => typeof window.studioStore === 'object'
    && typeof window.studioStore.getState === 'function', null, { timeout: 20000 });

  // Inline handlers used by index.html must all be live globals.
  const inlineGlobals = [
    'applyGizmoSpace', 'applyGridSnap', 'applySdkAxisLock', 'buildDbArchive',
    'cancelLevelLoad', 'deleteSelectedSpawn', 'duplicateSelectedSpawn',
    'filterLevels', 'filterSpawns', 'hideLtxDiff', 'loadSpawn3DModelsBatch',
    'onAddonFilterChange', 'onToggleSpawnModels', 'openSelectedSpawnInOgfViewer',
    'pushUndoSnapshot', 'rebuildSpawnMarkers', 'refreshLtxOverrides',
    'reloadCurrentOgf', 'resetCamera', 'saveCurrentLtx', 'saveCurrentSpawns',
    'searchLtxList', 'searchOgfList', 'setGizmoMode', 'setLanguage',
    'snapSelectedSpawnToGround', 'toggleMapLayers', 'toggleOgfWireframe',
    'updateSelectedSpawnField',
  ];
  const missing = await page.evaluate((names) => names.filter(n => typeof window[n] !== 'function'), inlineGlobals);
  check('all inline-handler globals exist', missing.length === 0, missing);

  // Open the World tab and wait for a real, completed level load.
  await page.evaluate(() => {
    const tabs = Array.from(document.querySelectorAll('.nav-tabs button, .nav-tabs .tab-btn, .nav-tabs a'));
    const t = tabs.find(x => /world|eden|3d map/i.test(x.textContent || ''));
    if (t) t.click();
  });
  await page.waitForFunction(() => {
    if (window.__levelLoading === true) return false;
    const name = window.__loadedLevelName;
    const group = window.spawnGroup;
    const failed = document.getElementById('studioNonBlockingToast')?.textContent?.includes('Level load failed');
    return Boolean(name) && group && group.children.length > 0 && !failed;
  }, null, { timeout: 60000 });
  const loaded = await page.evaluate(() => ({
    name: window.__loadedLevelName,
    spawns: window.getCurrentSpawns()?.length,
    markers: window.spawnGroup?.children.length,
    meta: document.getElementById('infoLevelMeta')?.textContent,
  }));
  check('level load completes with a spawn group', loaded.name && loaded.spawns > 0 && loaded.markers > 0, loaded);
  check('no level-load failure toast', !/Level load failed/i.test(loaded.meta || ''), loaded.meta);

  // Select a spawn and prove the transform gizmo attaches.
  const selected = await page.evaluate(() => {
    window.selectSpawn(0, true);
    return {
      index: window.getSelectedSpawnIndex(),
      attached: Boolean(window.transformControl?.object),
      y: window.getCurrentSpawns()[0]?.position[1],
    };
  });
  check('spawn 0 selected and gizmo attached',
    selected.index === 0 && selected.attached, selected);

  // Invalid numeric input must block the commit (no silent 0) and mark red.
  const invalid = await page.evaluate(() => {
    const red = (v) => v === '#d29a86' || v === 'rgb(210, 154, 134)';
    const sp = window.getCurrentSpawns()[window.getSelectedSpawnIndex()];
    const before = sp.position[1];
    const y = document.getElementById('inspPosY');
    y.value = '';
    y.dispatchEvent(new Event('input', { bubbles: true }));
    return {
      before,
      after: sp.position[1],
      marked: red(y.style.borderColor),
    };
  });
  check('invalid Y blocks the commit and does not write 0',
    invalid.after === invalid.before && invalid.marked, invalid);

  // A valid Y must commit.
  const valid = await page.evaluate(() => {
    const red = (v) => v === '#d29a86' || v === 'rgb(210, 154, 134)';
    const sp = window.getCurrentSpawns()[window.getSelectedSpawnIndex()];
    const before = sp.position[1];
    const y = document.getElementById('inspPosY');
    y.value = '123.5';
    y.dispatchEvent(new Event('input', { bubbles: true }));
    return { before, after: sp.position[1], marked: red(y.style.borderColor) };
  });
  check('valid Y commits and clears the invalid marking',
    Math.abs(valid.after - 123.5) < 1e-9 && !valid.marked, valid);

  // The two inline toggles must not throw / leave the group broken.
  const toggles = await page.evaluate(() => {
    const errors = [];
    const before = window.spawnGroup?.children.length;
    const logic = document.getElementById('chkLogicZones');
    if (logic) { logic.checked = !logic.checked; logic.dispatchEvent(new Event('change', { bubbles: true })); }
    const models = document.getElementById('chkSpawnModels');
    if (models) { models.checked = !models.checked; models.dispatchEvent(new Event('change', { bubbles: true })); }
    return {
      before,
      after: window.spawnGroup?.children.length,
      stillHasGroup: Boolean(window.spawnGroup && window.spawnGroup.children.length > 0),
    };
  });
  await page.waitForTimeout(500);
  check('logic-zones / spawn-model toggles run without losing the spawn group',
    toggles.stillHasGroup, toggles);
  check('no page errors during toggles', pageErrors.length === 0, pageErrors);
  check('no unexpected console errors',
    consoleErrors.filter(t => !/Failed to load resource/i.test(t)).length === 0,
    consoleErrors.filter(t => !/Failed to load resource/i.test(t)));

  await context.close();
  await browser.close();
  browser = null;
} finally {
  if (browser) await browser.close();
  stopServerProc(proc);
}
console.log(`\nR1_WORLD_WIRING_E2E_FAILURES=${failures.length}`);
if (failures.length) process.exit(1);
console.log('R1_WORLD_WIRING_E2E_PASS');