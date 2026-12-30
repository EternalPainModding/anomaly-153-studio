/* P0/P1 regression coverage for the 2026-12-28 visual-review findings:
 * F1 (Project Workspace Manager modal at 1600x900: the 1180px two-pane layout
 * with one-line heading/script path/Project ID) and ND1 (header sixth nav tab,
 * including the 1800px two-row/one-row breakpoint).
 *
 * This is the direct P0/P1 repro for the review run 2026-12-28-1809.  The
 * assertions use the real browser DOM and geometry against the isolated sandbox
 * server, not source-string/regex checks.  Run:
 *   node tests/m57_visual_findings_p0p1_node_test.js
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

async function openPage(viewport) {
  const page = await browser.newPage({ viewport });
  const pageErrors = [];
  page.on("pageerror", (err) => pageErrors.push(err.message));
  return { page, pageErrors };
}

async function assertNoPageErrors(pageErrors) {
  assert.deepEqual(pageErrors, [], `page errors: ${pageErrors.join(" | ")}`);
}

async function openOtherProjectModal(page) {
  await page.evaluate(() => document.getElementById("btnV010ProjectMgr")?.click());
  await page.waitForFunction(() => {
    const m = document.getElementById("v010ProjectModal");
    return m && m.style.display === "flex"
      && (m.innerText || "").includes("Project Workspace Manager");
  }, null, { timeout: 15000 });
  await page.waitForFunction(() =>
    !!document.querySelector('.btn-switch-proj[data-pid="other_proj"]'), null, { timeout: 15000 });
  await page.evaluate(() => {
    document.querySelector('.btn-switch-proj[data-pid="other_proj"]').click();
  });
  await page.waitForFunction(() =>
    /mod_studio_spawns_other_proj\.script/.test(
      document.getElementById("lblLuaScriptRelPath")?.textContent || ""),
    null, { timeout: 15000 });
  await page.waitForTimeout(300);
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
      page: { w: document.documentElement.clientWidth, h: document.documentElement.clientHeight },
      dialog: rect(dialog), left: rect(left), right: rect(right),
      actionRow: rect(actionRow), preview: rect(preview),
      titleLines: lines(title), pathLines: lines(path), idLines: lines(idCode),
      pathWidth: rect(path).width,
      previewText: preview ? (preview.value || "").length : 0,
      projectId: idCode ? idCode.textContent : "",
    };
  });
}

async function assertF1Geometry(geom, label) {
  assert.ok(geom.dialog && geom.right && geom.left, `${label}: modal panes exist`);
  assert.ok(geom.dialog.x >= 0 && geom.dialog.right <= geom.page.w + 1,
    `${label}: dialog overflows viewport horizontally`);
  assert.ok(geom.dialog.y >= 0 && geom.dialog.bottom <= geom.page.h + 1,
    `${label}: dialog overflows viewport vertically`);
  // Root cause of F1: the global dialog cap was 760px and the fix raised the
  // Project Workspace Manager dialog to 1180px (96vw at small widths).  A
  // regression back to the 760px cap must fail here.
  assert.ok(geom.dialog.width >= 1100 && geom.dialog.width <= 1200,
    `${label}: dialog is ${Math.round(geom.dialog.width)}px, expected the 1180px two-pane layout`);
  assert.ok(geom.left.width >= 400, `${label}: left pane is ${Math.round(geom.left.width)}px (expected >= 400)`);
  assert.ok(geom.right.width >= 400, `${label}: right pane is ${Math.round(geom.right.width)}px (expected >= 400)`);
  assert.equal(geom.titleLines, 1, `${label}: Lua spawn heading wraps (lines=${geom.titleLines})`);
  assert.equal(geom.pathLines, 1, `${label}: script path wraps (lines=${geom.pathLines})`);
  assert.equal(geom.idLines, 1, `${label}: Project ID wraps mid-word (lines=${geom.idLines})`);
  assert.ok(geom.pathWidth >= 240, `${label}: script path is squeezed to ${Math.round(geom.pathWidth)}px (expected >= 240)`);
  assert.ok(geom.actionRow, `${label}: Lua action row exists`);
  assert.ok(geom.actionRow.x >= geom.right.x - 1 && geom.actionRow.right <= geom.right.right + 1,
    `${label}: Lua action row overflows its right pane`);
  assert.ok(geom.actionRow.height <= 40,
    `${label}: Lua action row wraps to more than one row (height=${Math.round(geom.actionRow.height)}px)`);
  assert.ok(geom.preview, `${label}: Lua preview exists`);
  assert.ok(geom.preview.x >= geom.right.x - 1 && geom.preview.right <= geom.right.right + 1
    && geom.preview.bottom <= geom.right.bottom + 1,
    `${label}: Lua preview overflows its right pane`);
  assert.ok(geom.preview.bottom <= geom.dialog.bottom + 1,
    `${label}: Lua preview overflows the dialog`);
  assert.ok(geom.previewText > 100, `${label}: Lua preview is unexpectedly empty`);
  assert.match(geom.projectId, /projects\/other_proj\/project\.anomaly/);
}

async function measureHeader(page) {
  return page.evaluate(() => {
    const header = document.querySelector("header");
    const nav = document.querySelector(".nav-tabs");
    const btn = nav.querySelector('.nav-btn[data-tab="howto"]');
    const nr = nav.getBoundingClientRect();
    const br = btn.getBoundingClientRect();
    const cs = getComputedStyle(header);
    const areaRows = (cs.gridTemplateAreas.match(/"[^"]*"/g) || []).length;
    return {
      gridAreas: cs.gridTemplateAreas,
      headerRows: areaRows,
      navRight: nr.right, navClient: nav.clientWidth, navScroll: nav.scrollWidth,
      btnRight: br.right, btnClient: btn.clientWidth, btnScroll: btn.scrollWidth,
      btnText: btn.textContent.trim(),
    };
  });
}

async function assertNavFits(meas, label) {
  assert.match(meas.btnText, /6\. Handbook & Shortcuts/);
  assert.ok(meas.btnRight <= meas.navRight + 1,
    `${label}: sixth nav tab is clipped: right=${Math.round(meas.btnRight)} container right=${Math.round(meas.navRight)}`);
  assert.ok(meas.btnScroll <= meas.btnClient + 1,
    `${label}: sixth nav tab ellipsizes: scrollWidth=${meas.btnScroll} clientWidth=${Math.round(meas.btnClient)}`);
  assert.ok(meas.navScroll <= meas.navClient + 1,
    `${label}: nav row overflows: scrollWidth=${meas.navScroll} clientWidth=${Math.round(meas.navClient)}`);
}

async function main() {
  const sandbox = await import("../tools/vision_review/lib/sandbox.mjs");
  const bootstrap = await import("./lib/e2e_bootstrap.mjs");
  const tabs = await import("../tools/vision_review/lib/tabs.mjs");

  const outDir = fs.mkdtempSync(path.join(os.tmpdir(), "studio-m57-p0p1-"));
  server = await sandbox.startIsolatedServer({ repoDir: REPO, outDir });
  baseUrl = server.baseUrl;

  const pw = await bootstrap.resolvePlaywrightModule();
  const chromium = pw.chromium || pw.default?.chromium;
  browser = await chromium.launch({
    executablePath: bootstrap.resolveChromiumExecutable(),
    args: bootstrap.CHROMIUM_LAUNCH_ARGS,
    headless: true,
  });

  // ---- F1: exact P1 repro at 1600x900 with other_proj active ----------------
  runner.check("F1: P1 Project Manager modal keeps the 1180px two-pane layout at 1600x900", async () => {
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

  // ---- ND1: exact P1 regression, including the 1800px breakpoint ------------
  runner.check("ND1: P1 header sixth tab fits and keeps the 1800px two-row breakpoint", async () => {
    for (const width of [1401, 1600, 1799, 1800, 1801, 2560]) {
      const { page, pageErrors } = await openPage({ width, height: 900 });
      try {
        await tabs.openStudio(page, baseUrl);
        const meas = await measureHeader(page);
        await assertNavFits(meas, `${width}px`);
        if (width === 1800) {
          assert.equal(meas.headerRows, 2,
            "1800px must use the two-row header (brand/actions + nav)");
          assert.ok(/nav\s+nav/.test(meas.gridAreas),
            "1800px must place nav in its own full-width row");
        }
        if (width === 1801) {
          assert.equal(meas.headerRows, 1,
            "1801px must use the one-row header (brand/nav/actions)");
          assert.ok(!/nav\s+nav/.test(meas.gridAreas),
            "1801px must not use the two-row nav row");
        }
        await assertNoPageErrors(pageErrors);
      } finally {
        await page.close();
      }
    }
  });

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