/* Third-pass / common-size regression coverage for the 2026-12-28 visual-review
 * finding F1 (Project Workspace Manager modal).
 *
 * The earlier suites cover F1 at 1024x768 (m52), 1366x768 and 2560x1440 (m54),
 * and 1600x900 (m51/m52). This file locks the common 1280/1440/1920 sizes,
 * which were not covered, using the same real-browser DOM/geometry assertions
 * against the isolated sandbox server. Run:
 *   node tests/m55_visual_findings_third_pass_node_test.js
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
  const isOther = await page.evaluate(() =>
    /mod_studio_spawns_other_proj\.script/.test(
      document.getElementById("lblLuaScriptRelPath")?.textContent || "",
    ));
  if (!isOther) {
    await page.waitForFunction(() =>
      !!document.querySelector('.btn-switch-proj[data-pid="other_proj"]'), null, { timeout: 15000 });
    await page.evaluate(() =>
      document.querySelector('.btn-switch-proj[data-pid="other_proj"]').click());
    await page.waitForFunction(() =>
      /mod_studio_spawns_other_proj\.script/.test(
        document.getElementById("lblLuaScriptRelPath")?.textContent || ""),
      null, { timeout: 15000 });
  }
  await page.waitForTimeout(250);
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
      actionRow: rect(actionRow), title: rect(title), path: rect(path),
      idCode: rect(idCode), preview: rect(preview),
      titleLines: lines(title), pathLines: lines(path), idLines: lines(idCode),
      previewText: preview ? (preview.value || "").length : 0,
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
  assert.ok(geom.path.width >= 240,
    `${label}: script path is squeezed to ${Math.round(geom.path.width)}px (expected >= 240)`);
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
}

async function main() {
  const sandbox = await import("../tools/vision_review/lib/sandbox.mjs");
  const bootstrap = await import("./lib/e2e_bootstrap.mjs");
  const tabs = await import("../tools/vision_review/lib/tabs.mjs");

  const outDir = fs.mkdtempSync(path.join(os.tmpdir(), "studio-m55-visual-"));
  server = await sandbox.startIsolatedServer({ repoDir: REPO, outDir });
  baseUrl = server.baseUrl;

  const pw = await bootstrap.resolvePlaywrightModule();
  const chromium = pw.chromium || pw.default?.chromium;
  browser = await chromium.launch({
    executablePath: bootstrap.resolveChromiumExecutable(),
    args: bootstrap.CHROMIUM_LAUNCH_ARGS,
    headless: true,
  });

  // F1 at the common 1280/1440/1920 sizes, all with other_proj active so the
  // long script path (the F1 trigger) is present in every measurement.
  for (const viewport of [
    { width: 1280, height: 800 },
    { width: 1440, height: 900 },
    { width: 1920, height: 1080 },
  ]) {
    const label = `${viewport.width}x${viewport.height}`;
    runner.check(`F1: Project Manager modal fits at ${label}`, async () => {
      const { page, pageErrors } = await openPage(viewport);
      try {
        await tabs.openStudio(page, baseUrl);
        await openOtherProjectModal(page);
        const geom = await measureF1(page);
        await assertF1Geometry(geom, label);
        await assertNoPageErrors(pageErrors);
      } finally {
        await page.close();
      }
    });
  }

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
