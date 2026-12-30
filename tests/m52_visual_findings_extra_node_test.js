/* Extra regression coverage for the 2026-12-28 visual-review findings:
 * F1 (Project Manager modal header/action row at 1600x900 and narrow fit to
 * 1024x768) and ND1 (header sixth nav tab in the two-row 1024-1400 range,
 * which the main m51 ND1 test starts at 1401).
 *
 * Real-browser DOM/geometry assertions against the isolated sandbox server,
 * not source-string/regex checks. Run:
 *   node tests/m52_visual_findings_extra_node_test.js
 * Exits non-zero if any assertion fails.
 */
"use strict";

const assert = require("assert");
const fs = require("fs");
const os = require("os");
const path = require("path");
const { createNodeTestRunner } = require("./node_test_harness.js");

const runner = createNodeTestRunner();
const REPO = path.resolve(__dirname, "..");

let server = null;
let browser = null;
let baseUrl = "";

function rectInfo(page, selector) {
  return page.evaluate((sel) => {
    const el = document.querySelector(sel);
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return {
      x: r.x, y: r.y, width: r.width, height: r.height,
      right: r.right, bottom: r.bottom,
      scrollWidth: el.scrollWidth, clientWidth: el.clientWidth,
      text: (el.textContent || "").trim().slice(0, 200),
    };
  }, selector);
}

function lineCount(page, selector) {
  return page.evaluate((sel) => {
    const el = document.querySelector(sel);
    if (!el) return -1;
    const range = document.createRange();
    range.selectNodeContents(el);
    const rects = [...range.getClientRects()].filter((r) => r.width > 0 && r.height > 0);
    return new Set(rects.map((r) => Math.round(r.top))).size;
  }, selector);
}

async function openPage(viewport) {
  const page = await browser.newPage({ viewport });
  const pageErrors = [];
  page.on("pageerror", (err) => pageErrors.push(err.message));
  return { page, pageErrors };
}

async function assertNoPageErrors(pageErrors) {
  assert.deepEqual(pageErrors, [], `page errors: ${pageErrors.join(" | ")}`);
}

async function openProjectModal(page) {
  await page.evaluate(() => document.getElementById("btnV010ProjectMgr")?.click());
  await page.waitForFunction(() => {
    const m = document.getElementById("v010ProjectModal");
    return m && m.style.display === "flex"
      && (m.innerText || "").includes("Project Workspace Manager");
  }, null, { timeout: 15000 });
  await page.waitForFunction(() => {
    return !!document.querySelector(".btn-switch-proj");
  }, null, { timeout: 15000 });
  await page.waitForTimeout(300);
}

async function ensureOtherProjectActive(page) {
  const hasSwitch = await page.evaluate(() =>
    !!document.querySelector('.btn-switch-proj[data-pid="other_proj"]'));
  if (hasSwitch) {
    await page.evaluate(() => {
      document.querySelector('.btn-switch-proj[data-pid="other_proj"]').click();
    });
    await page.waitForFunction(() => {
      const el = document.getElementById("lblLuaScriptRelPath");
      return el && /mod_studio_spawns_other_proj\.script/.test(el.textContent || "");
    }, null, { timeout: 15000 });
  }
  await page.waitForTimeout(300);
}

async function openOtherProjectModal(page) {
  await openProjectModal(page);
  await ensureOtherProjectActive(page);
}

async function measureF1(page) {
  return page.evaluate(() => {
    const modal = document.getElementById("v010ProjectModal");
    const dialog = modal.firstElementChild;
    const grid = dialog.querySelector("div[style*='grid-template-columns']");
    const right = grid ? grid.children[1] : null;
    const left = grid ? grid.children[0] : null;
    const header = right ? right.firstElementChild : null;
    const actionRow = header ? header.lastElementChild : null;
    const title = document.getElementById("lblLuaSpawnTitle");
    const path = document.getElementById("lblLuaScriptRelPath");
    const idCode = left ? left.querySelector("code") : null;
    const preview = document.getElementById("txtLuaSpawnPreview");
    const rect = (el) => {
      if (!el) return null;
      const r = el.getBoundingClientRect();
      return { x: r.x, y: r.y, width: r.width, height: r.height, right: r.right, bottom: r.bottom };
    };
    const lines = (el) => {
      if (!el) return -1;
      const range = document.createRange();
      range.selectNodeContents(el);
      const rects = [...range.getClientRects()].filter((r) => r.width > 0 && r.height > 0);
      return new Set(rects.map((r) => Math.round(r.top))).size;
    };
    return {
      dialog: rect(dialog),
      right: rect(right),
      left: rect(left),
      actionRow: rect(actionRow),
      title: rect(title),
      path: rect(path),
      idCode: rect(idCode),
      preview: rect(preview),
      titleLines: lines(title),
      pathLines: lines(path),
      idLines: lines(idCode),
      previewText: preview ? (preview.value || "").length : 0,
      page: { w: document.documentElement.clientWidth, h: document.documentElement.clientHeight },
    };
  });
}

async function assertF1Geometry(geom, label) {
  assert.ok(geom.dialog, `${label}: dialog exists`);
  assert.ok(geom.right && geom.left, `${label}: both modal panes exist`);
  assert.ok(geom.dialog.x >= 0 && geom.dialog.right <= geom.page.w + 1,
    `${label}: dialog overflows viewport horizontally`);
  assert.ok(geom.dialog.y >= 0 && geom.dialog.bottom <= geom.page.h + 1,
    `${label}: dialog overflows viewport vertically`);
  assert.ok(geom.left.width >= 400, `${label}: left pane is ${Math.round(geom.left.width)}px (expected >= 400)`);
  assert.ok(geom.right.width >= 400, `${label}: right pane is ${Math.round(geom.right.width)}px (expected >= 400)`);
  assert.equal(geom.titleLines, 1, `${label}: Lua spawn heading wraps (lines=${geom.titleLines})`);
  assert.equal(geom.pathLines, 1, `${label}: script path wraps (lines=${geom.pathLines})`);
  assert.equal(geom.idLines, 1, `${label}: Project ID wraps mid-word (lines=${geom.idLines})`);
  assert.ok(geom.path.width >= 240, `${label}: script path is squeezed to ${Math.round(geom.path.width)}px (expected >= 240)`);
  assert.ok(geom.actionRow, `${label}: Lua action row exists`);
  assert.ok(geom.actionRow.x >= geom.right.x - 1 && geom.actionRow.right <= geom.right.right + 1,
    `${label}: Lua action row overflows its right pane`);
  assert.ok(geom.actionRow.height <= 40,
    `${label}: Lua action row wraps to more than one row (height=${Math.round(geom.actionRow.height)}px)`);
  assert.ok(geom.preview, `${label}: Lua preview exists`);
  assert.ok(geom.preview.x >= geom.right.x - 1 && geom.preview.right <= geom.right.right + 1
    && geom.preview.bottom <= geom.right.bottom + 1,
    `${label}: Lua preview overflows its right pane`);
  assert.ok(geom.previewText > 100, `${label}: Lua preview is unexpectedly empty`);
}

async function main() {
  const sandbox = await import("../tools/vision_review/lib/sandbox.mjs");
  const bootstrap = await import("./lib/e2e_bootstrap.mjs");
  const tabs = await import("../tools/vision_review/lib/tabs.mjs");

  const outDir = fs.mkdtempSync(path.join(os.tmpdir(), "studio-m52-visual-"));
  server = await sandbox.startIsolatedServer({ repoDir: REPO, outDir });
  baseUrl = server.baseUrl;

  const pw = await bootstrap.resolvePlaywrightModule();
  const chromium = pw.chromium || pw.default?.chromium;
  browser = await chromium.launch({
    executablePath: bootstrap.resolveChromiumExecutable(),
    args: bootstrap.CHROMIUM_LAUNCH_ARGS,
    headless: true,
  });

  // ---- F1: modal header/action row at 1600x900 -----------------------------
  runner.check("F1: Project Manager Lua header/action row fits at 1600x900", async () => {
    const { page, pageErrors } = await openPage({ width: 1600, height: 900 });
    try {
      await tabs.openStudio(page, baseUrl);
      await openOtherProjectModal(page);
      const geom = await measureF1(page);
      await assertF1Geometry(geom, "1600x900");
      await assertNoPageErrors(pageErrors);
    } finally {
      await page.close();
    }
  });

  // ---- F1: modal stays usable down to 1024x768 -----------------------------
  runner.check("F1: Project Manager modal stays usable at 1024x768", async () => {
    const { page, pageErrors } = await openPage({ width: 1024, height: 768 });
    try {
      await tabs.openStudio(page, baseUrl);
      await openOtherProjectModal(page);
      const geom = await measureF1(page);
      await assertF1Geometry(geom, "1024x768");
      await assertNoPageErrors(pageErrors);
    } finally {
      await page.close();
    }
  });

  // ---- ND1: sixth nav tab in the two-row 1024-1400 range -------------------
  runner.check("ND1: header sixth nav tab fits from 1024 to 1400 px", async () => {
    for (const width of [1024, 1280, 1366, 1400]) {
      const { page, pageErrors } = await openPage({ width, height: 900 });
      try {
        await tabs.openStudio(page, baseUrl);
        const nav = await page.evaluate(() => {
          const nav = document.querySelector(".nav-tabs");
          const btn = nav.querySelector('.nav-btn[data-tab="howto"]');
          const nr = nav.getBoundingClientRect();
          const br = btn.getBoundingClientRect();
          return {
            navScroll: nav.scrollWidth,
            navClient: nav.clientWidth,
            navRight: nr.right,
            btnRight: br.right,
            btnScroll: btn.scrollWidth,
            btnClient: btn.clientWidth,
            text: btn.textContent.trim(),
          };
        });
        assert.match(nav.text, /6\. Handbook & Shortcuts/);
        assert.ok(nav.btnRight <= nav.navRight + 1,
          `sixth nav tab is clipped at ${width}px: right=${nav.btnRight} container right=${nav.navRight}`);
        assert.ok(nav.btnScroll <= nav.btnClient + 1,
          `sixth nav tab ellipsizes at ${width}px: scrollWidth=${nav.btnScroll} clientWidth=${nav.btnClient}`);
        assert.ok(nav.navScroll <= nav.navClient + 1,
          `nav row overflows at ${width}px: scrollWidth=${nav.navScroll} clientWidth=${nav.navClient}`);
        await assertNoPageErrors(pageErrors);
      } finally {
        await page.close();
      }
    }
  });

  // Cleanup must run after every check, including failures, before the
  // runner exits so the isolated server/browser cannot linger.
  runner.check("cleanup: close browser and stop isolated server", async () => {
    if (browser) await browser.close();
    if (server && server.proc) {
      const exited = new Promise((resolve) => {
        const timer = setTimeout(resolve, 5000);
        server.proc.once("exit", () => { clearTimeout(timer); resolve(); });
      });
      server.proc.kill("SIGTERM");
      await exited;
      if (!server.proc.killed) server.proc.kill("SIGKILL");
    }
  });

  runner.finish();
}

main().catch((err) => {
  console.error("SETUP FAIL:", err && err.stack ? err.stack : err);
  process.exit(1);
});
