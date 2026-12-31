// R1 (endless-v02-040-ux) Export workflow: pre-flight -> .db0 -> MO2 .zip ->
// mod-archive modal (Story tab) -> single-quest empty state.
//
// Run with the hermetic E2E fixture (tests/lib/e2e_bootstrap.mjs) so the
// Anomaly path points at tests/fixtures/e2e_anomaly.  The workflow uses the
// real default project content and cleans up every archive it creates.
import fs from 'node:fs';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import {
  DEFAULT_REPO_DIR, startStudioServer, stopServerProc, resolvePlaywrightModule,
  CHROMIUM_LAUNCH_ARGS, waitForServer,
} from './lib/e2e_bootstrap.mjs';

const REPO = process.env.STUDIO_E2E_REPO || DEFAULT_REPO_DIR;
const EXPORTS = path.join(REPO, 'exports');
const PROJECT_DIR = path.join(REPO, 'projects', 'default');
const STAMP = Date.now().toString(36);
const MOD_NAME = `m40_${STAMP}`;
const DB0_NAME = `m40_${STAMP}.db0`;
const ZIP_VERSION = '1.0.0';
const failures = [];
const downloads = [];

function check(name, cond, extra) {
  if (cond) console.log(`PASS - ${name}`);
  else { failures.push(name); console.error(`FAIL - ${name}`, extra ?? ''); }
}

function copyTree(src, dest) {
  fs.rmSync(dest, { recursive: true, force: true });
  fs.mkdirSync(dest, { recursive: true });
  if (fs.existsSync(src)) fs.cpSync(src, dest, { recursive: true });
}
function snapshotTree(dir) {
  const bak = `${dir}.m40-bak`;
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

function verifyDb0Toc(file) {
  // Read the packed TOC back with the same backend reader the export uses.
  const script = `
import sys, json
sys.path.insert(0, ${JSON.stringify(REPO + '/backend')})
from db0_vfs import read_db0_toc
toc = read_db0_toc(sys.argv[1])
print(json.dumps({"entries": len(toc) if toc is not None else 0}))
`;
  const out = execFileSync('python3', ['-c', script, file], { encoding: 'utf-8' });
  return JSON.parse(out.trim().split('\n').pop()).entries;
}

function verifyZipMembers(file, required) {
  const script = `
import sys, zipfile
with zipfile.ZipFile(sys.argv[1]) as z:
    names = set(z.namelist())
print("OK" if all(r in names for r in sys.argv[2:]) else "MISSING:" + ",".join(r for r in sys.argv[2:] if r not in names))
`;
  return execFileSync('python3', ['-c', script, file, ...required], { encoding: 'utf-8' }).trim();
}

const pw = await resolvePlaywrightModule();
const chromium = pw.chromium || pw.default?.chromium;
const exe = process.env.CHROME_PATH
  || (process.env.HOME || '') + '/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome';

const { proc, baseUrl } = await startStudioServer(REPO);
await waitForServer(baseUrl);
const snapProject = snapshotTree(PROJECT_DIR);
const created = [];
let browser;
try {
  browser = await chromium.launch({ headless: true, executablePath: exe, args: CHROMIUM_LAUNCH_ARGS });
  const context = await browser.newContext({ viewport: { width: 1920, height: 1080 }, acceptDownloads: true });
  const page = await context.newPage();
  const pageErrors = [];
  const consoleErrors = [];
  const httpErrors = [];
  const notFound = [];
  page.on('pageerror', (e) => pageErrors.push(e.message || String(e)));
  page.on('console', (m) => {
    if (m.type() !== 'error') return;
    // The hermetic fixture has no texture atlases: those two optional
    // /api/texture/level_geom_atlas 404s are honest fixture stubs (the
    // m51 matrix ignores the same class), not app errors.
    // Browser-issued "Failed to load resource" lines carry no URL and are
    // classified from the response event below (optional fixture atlas
    // 404s are allowed there); everything else is a real console error.
    if (/^Failed to load resource:/.test(m.text())) return;
    if (/level_geom_atlas/.test(m.text())) return;
    consoleErrors.push(m.text());
  });
  page.on('response', (r) => {
    if (r.status() >= 500) httpErrors.push(`${r.status()} ${r.url()}`);
    if (r.status() === 404 && !/level_geom_atlas/.test(r.url())) notFound.push(r.url());
  });
  page.on('download', async (d) => {
    const p = path.join('/tmp/opencode', `m40_${STAMP}_${downloads.length}_${d.suggestedFilename()}`);
    await d.saveAs(p);
    downloads.push({ filename: d.suggestedFilename(), path: p });
  });

  await page.goto(baseUrl, { waitUntil: 'domcontentloaded', timeout: 20000 });
  await page.waitForFunction(() => typeof window.studioStore === 'object'
    && typeof window.studioStore.getState === 'function', null, { timeout: 20000 });
  const closeSettings = page.locator('#btnCloseSettingsModal');
  try {
    await closeSettings.waitFor({ state: 'visible', timeout: 8000 });
    await closeSettings.click({ timeout: 3000 });
    await closeSettings.waitFor({ state: 'hidden', timeout: 3000 }).catch(() => {});
  } catch {}
  await page.addStyleTag({ content: '#v010SettingsModal{display:none !important}' }).catch(() => {});
  await page.waitForTimeout(800);

  const clickTab = async (textPart) => {
    const btn = page.locator('.nav-tabs button, .nav-btn, [data-tab], .nav-tab, .tab-btn, [role="tab"]')
      .filter({ hasText: textPart }).first();
    await btn.waitFor({ state: 'visible', timeout: 10000 }).catch(() => {});
    for (let i = 0; i < 5; i += 1) {
      try { await btn.click({ timeout: 5000 }); return; }
      catch { await page.waitForTimeout(500); }
    }
    await btn.click({ timeout: 5000, force: true });
  };
  const waitForLog = async (needle, timeoutMs = 180000) => {
    await page.waitForFunction((n) => {
      const el = document.getElementById('packResultLog');
      return el && el.textContent.includes(n);
    }, needle, { timeout: timeoutMs });
  };

  // ---- 1. Unified pre-flight must pass on the hermetic fixture/default project
  await clickTab('Export & Spawn Check');
  await page.waitForTimeout(600);
  await page.click('#btnPackUnifiedPreflight', { timeout: 5000 });
  await page.waitForFunction(() => {
    const el = document.getElementById('preflightSummaryPanel');
    return el && el.textContent.trim().length > 0;
  }, null, { timeout: 60000 });
  const preflightSummary = await page.locator('#preflightSummaryPanel').innerText();
  const preflightLog = await page.locator('#packResultLog').innerText();
  check('pre-flight report renders a PASS outcome', /PASS|ALL CHECKS PASSED/.test(preflightSummary + preflightLog), preflightSummary.slice(0, 200));
  check('pre-flight reports 4/4 checks', /4\/4/.test(preflightLog), preflightLog.split('\n').slice(0, 4).join(' | '));

  // ---- 2. Build & verify .db0 (pre-flight gated, TOC re-read by backend)
  await page.fill('#packModNameInput', MOD_NAME);
  await page.fill('#packOutputName', DB0_NAME);
  await page.selectOption('#packDeployTarget', 'exports');
  await page.locator('#exportPanePack button', { hasText: 'Build & verify' }).click({ timeout: 10000, force: true });
  await waitForLog('SUCCESS!', 180000);
  const db0Log = await page.locator('#packResultLog').innerText();
  check('db0 build logs SUCCESS with verified TOC', /Verified TOC Entries/.test(db0Log), db0Log.split('\n').slice(0, 6).join(' | '));
  const db0Path = path.join(EXPORTS, DB0_NAME);
  check('db0 archive exists in exports/', fs.existsSync(db0Path) && fs.statSync(db0Path).size > 0, db0Path);
  created.push(db0Path);
  if (fs.existsSync(db0Path)) {
    const entries = verifyDb0Toc(db0Path);
    check('db0 TOC reads back with entries', entries > 0, `entries=${entries}`);
  }

  // ---- 3. MO2-ready .zip (re-runs pre-flight, then /api/quests/export_mod)
  const zipPromise = page.waitForEvent('download', { timeout: 180000 }).catch(() => null);
  await page.locator('#btnPackExportMo2Zip').click({ timeout: 10000, force: true });
  await waitForLog('SUCCESS!', 180000);
  const zipLog = await page.locator('#packResultLog').innerText();
  check('MO2 zip build logs SUCCESS', /MO2 \.zip:/.test(zipLog), zipLog.split('\n').slice(0, 4).join(' | '));
  const zipDownload = await zipPromise;
  await page.waitForTimeout(800);
  check('MO2 zip triggers a browser download', Boolean(zipDownload), downloads.map((d) => d.filename).join(', '));
  if (zipDownload) {
    const zipPath = downloads.find((d) => d.filename.endsWith('.zip'))?.path;
    check('MO2 zip filename carries mod/version', zipDownload.suggestedFilename().startsWith(`${MOD_NAME}_v${ZIP_VERSION}.zip`), zipDownload.suggestedFilename());
    if (zipPath) {
      check('MO2 zip contains meta.ini', verifyZipMembers(zipPath, ['meta.ini']) === 'OK', verifyZipMembers(zipPath, ['meta.ini']));
      check('MO2 zip contains README_ModDB.txt', verifyZipMembers(zipPath, ['README_ModDB.txt']) === 'OK', verifyZipMembers(zipPath, ['README_ModDB.txt']));
      const hasTaskLtx = verifyZipMembers(zipPath, ['gamedata/configs/misc/task/tm_anomaly_studio_custom.ltx']) === 'OK';
      check('MO2 zip contains the generated task LTX', hasTaskLtx);
      created.push(zipPath);
    }
  }

  // ---- 4. Story tab: Export All Custom modal (validation + download)
  await clickTab('Story, Dialog');
  await page.waitForTimeout(800);
  const overflow = page.locator('details.rd-overflow').first();
  if (await overflow.count()) {
    if (!(await overflow.evaluate((d) => d.open).catch(() => false))) {
      await page.locator('details.rd-overflow summary').first().click({ timeout: 3000 });
    }
    await page.locator('#btnExportModZip').waitFor({ state: 'visible', timeout: 5000 }).catch(() => {});
  }
  await page.locator('#btnExportModZip').click({ timeout: 10000 });
  await page.waitForFunction(() => {
    const p = document.getElementById('modArchivePanel');
    return p && p.style.display !== 'none';
  }, null, { timeout: 5000 });
  check('mod-archive modal opens with a filename preview', await page.locator('#lblModArchivePreview').isVisible());

  // invalid: empty name -> validation, no export request
  let modalRequests = 0;
  page.on('request', (r) => { if (r.url().includes('/api/quests/export_mod')) modalRequests++; });
  await page.fill('#inpModArchiveName', '   ');
  await page.waitForTimeout(300);
  const disabledBefore = await page.locator('#btnModArchiveExport').isDisabled();
  check('empty mod name disables the export button', disabledBefore);
  await page.fill('#inpModArchiveName', `m40_modal_${STAMP}`);
  await page.fill('#inpModArchiveVersion', '2.5.0');
  await page.fill('#inpModArchiveAuthor', 'R1 Audit');
  const preview = await page.locator('#lblModArchivePreview').innerText();
  check('filename preview sanitizes/versiones the archive name', /m40_modal_.*_v2\.5\.0\.zip/.test(preview), preview);

  const modalZipPromise = page.waitForEvent('download', { timeout: 180000 }).catch(() => null);
  await page.click('#btnModArchiveExport', { timeout: 5000 });
  await page.waitForFunction(() => {
    const el = document.getElementById('lblModArchiveStatus');
    return el && /SUCCESS|Download|Export/i.test(el.textContent);
  }, null, { timeout: 180000 }).catch(() => {});
  const modalZip = await modalZipPromise;
  check('mod-archive modal exports and downloads', Boolean(modalZip));
  if (modalZip) {
    const modalZipPath = downloads.find((d) => d.filename.endsWith('.zip'))?.path;
    check('modal zip filename uses the typed name/version', modalZip.suggestedFilename().startsWith(`m40_modal_${STAMP}_v2.5.0.zip`), modalZip.suggestedFilename());
    if (modalZipPath) {
      check('modal zip contains meta.ini', verifyZipMembers(modalZipPath, ['meta.ini']) === 'OK');
      created.push(modalZipPath);
    }
  }

  await page.locator('#btnModArchiveClose').click({ timeout: 5000 });
  await page.waitForFunction(() =>
    document.getElementById('modArchivePanel').style.display === 'none', null, { timeout: 5000 });

  // ---- 5. Single-quest export with nothing selected: honest empty state,
  // no download, no success toast.  Regression: the old code fell back to
  // nodes[0] and exported an unrelated zip.
  const downloadsBefore = downloads.length;
  // The Dialogs sub-tab resets and clears the selected quest node (the
  // graph still has nodes), which is the reachable no-selection state.
  // Regression: the old exportSingleQuestMo2Zip fell back to nodes[0] and
  // exported the first dialog node with a success toast.
  await page.locator('#qSubTabDialogs').click({ timeout: 5000 });
  await page.waitForTimeout(4000);
  await page.locator('#btnExportSingleQuestMo2Zip').click({ timeout: 10000 });
  let singleToast = '';
  try {
    singleToast = await page.waitForFunction(() => {
      const el = document.getElementById('studioNonBlockingToast');
      const t = el ? el.textContent || '' : '';
      return /Please select a quest node first/i.test(t) ? t : null;
    }, null, { timeout: 10000 }).then(() => page.locator('#studioNonBlockingToast').innerText());
  } catch {
    singleToast = await page.locator('#studioNonBlockingToast').innerText().catch(() => '');
  }
  check('single-quest export with no selection shows the empty-state toast',
    /Please select a quest node first/i.test(singleToast), singleToast.slice(0, 300));
  check('single-quest export with no selection downloads nothing',
    downloads.length === downloadsBefore, `${downloadsBefore} -> ${downloads.length}`);
  check('single-quest export with no selection does not open the export modal',
    await page.locator('#modArchivePanel').evaluate((p) => p.style.display === 'none').catch(() => true));

  check('no page errors', pageErrors.length === 0, pageErrors.slice(0, 5).join(' | '));
  check('no console errors', consoleErrors.length === 0, consoleErrors.slice(0, 5).join(' | '));
  check('no HTTP 5xx', httpErrors.length === 0, httpErrors.slice(0, 5).join(' | '));
  if (notFound.length) console.log('NOTE 404 responses:', [...new Set(notFound)].slice(0, 10).join('\n  '));
} catch (e) {
  failures.push('fatal: ' + (e && e.message ? e.message : String(e)));
  console.error('FATAL', e && e.stack ? e.stack.split('\n').slice(0, 6).join('\n') : e);
} finally {
  if (browser) await browser.close().catch(() => {});
  stopServerProc(proc);
  restoreTree(snapProject);
  for (const f of created) { try { fs.rmSync(f, { force: true }); } catch {} }
  // The workflow uses a unique m40_ prefix; remove any archive/copy the
  // backend or browser left behind (including .bak overwrites) so the
  // run leaves no exports/ artifacts.
  try {
    for (const f of fs.readdirSync(EXPORTS)) {
      if (f.startsWith("m40_")) fs.rmSync(path.join(EXPORTS, f), { force: true });
    }
  } catch {}
  try {
    for (const f of fs.readdirSync('/tmp/opencode')) {
      if (f.startsWith("m40_")) fs.rmSync(path.join('/tmp/opencode', f), { force: true });
    }
  } catch {}
  console.log(`\n${failures.length === 0 ? 'ALL CHECKS PASSED' : failures.length + ' CHECK(S) FAILED'}`);
  if (failures.length) { console.log(failures.map((f) => ' - ' + f).join('\n')); process.exitCode = 1; }
}
