/* Second-pass / ultrawide regression coverage for the 2026-12-28 visual-review
 * findings F1 (Project Manager modal) and ND1 (header sixth nav tab).
 *
 * The original m51/m52 suites cover F1 at 1600x900 and 1024x768 and ND1 from
 * 1024 to 2560. This file adds the report's 2560x1440 second pass, the common
 * 1366x768 laptop size, and the ultrawide header/selector states beyond 2560.
 * These are real-browser DOM/geometry assertions against the isolated sandbox
 * server, not source-string or regex checks. Run:
 *   node tests/m54_visual_findings_second_pass_node_test.js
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
      text: (el.textContent || "").trim().slice(0, 300),
      title: el.getAttribute("title") || "",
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

async function openOtherProjectModal(page) {
  await page.evaluate(() => document.getElementById("btnV010ProjectMgr")?.click());
  await page.waitForFunction(() => {
    const m = document.getElementById("v010ProjectModal");
    return m && m.style.display === "flex"
      && (m.innerText || "").includes("Project Workspace Manager");
  }, null, { timeout: 15000 });
  await page.waitForFunction(() => !!document.querySelector(".btn-switch-proj"), null, { timeout: 15000 });
  const switchBtn = page.locator('.btn-switch-proj[data-pid="other_proj"]');
  if (await switchBtn.count()) {
    await switchBtn.click();
    await page.waitForFunction(() => /mod_studio_spawns_other_proj\.script/.test(
      document.getElementById("lblLuaScriptRelPath")?.textContent || "",
    ), null, { timeout: 15000 });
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

async function assertF1SecondPass(geom, label) {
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

async function measureHeader(page) {
  return page.evaluate(() => {
    const nav = document.querySelector(".nav-tabs");
    const btn = nav?.querySelector('.nav-btn[data-tab="howto"]');
    const brand = document.querySelector(".brand span:first-of-type");
    const sel = document.getElementById("addonSelector");
    const nr = nav?.getBoundingClientRect();
    const br = btn?.getBoundingClientRect();
    const brr = brand?.getBoundingClientRect();
    const sr = sel?.getBoundingClientRect();
    return {
      pageW: document.documentElement.clientWidth,
      navScroll: nav?.scrollWidth, navClient: nav?.clientWidth,
      navRight: nr?.right, btnRight: br?.right,
      btnScroll: btn?.scrollWidth, btnClient: btn?.clientWidth,
      btnText: btn?.textContent.trim(),
      brandText: brand?.textContent.trim(),
      brandScroll: brand?.scrollWidth, brandClient: brand?.clientWidth,
      selDisplay: sel ? getComputedStyle(sel).display : "none",
      selWidth: sr?.width,
      selText: sel?.selectedOptions?.[0]?.textContent || "",
    };
  });
}

async function assertHeaderSecondPass(header, label, minSelectorWidth) {
  assert.match(header.btnText, /6\. Handbook & Shortcuts/,
    `${label}: sixth nav tab text is "${header.btnText}"`);
  assert.ok(header.btnRight <= header.navRight + 1,
    `${label}: sixth nav tab is clipped: right=${Math.round(header.btnRight)} container right=${Math.round(header.navRight)}`);
  assert.ok(header.btnScroll <= header.btnClient + 1,
    `${label}: sixth nav tab ellipsizes: scrollWidth=${header.btnScroll} clientWidth=${header.btnClient}`);
  assert.ok(header.navScroll <= header.navClient + 1,
    `${label}: nav row overflows: scrollWidth=${header.navScroll} clientWidth=${header.navClient}`);
  assert.ok(header.brandScroll <= header.brandClient + 1,
    `${label}: brand ellipsizes: scrollWidth=${header.brandScroll} clientWidth=${header.brandClient}`);
  assert.match(header.brandText || "", /S\.T\.A\.L\.K\.E\.R\. ANOMALY 1\.5\.3 STUDIO/,
    `${label}: brand text is incomplete`);
  assert.notEqual(header.selDisplay, "none",
    `${label}: profile selector is hidden (pageW=${header.pageW}, selWidth=${header.selWidth}, selText=${JSON.stringify(header.selText)})`);
  assert.ok(header.selWidth >= minSelectorWidth,
    `${label}: profile selector is ${Math.round(header.selWidth)}px (expected >= ${minSelectorWidth})`);
  assert.match(header.selText, /S\.T\.A\.L\.K\.E\.R\./,
    `${label}: profile selector text is "${header.selText}"`);
}

async function main() {
  const sandbox = await import("../tools/vision_review/lib/sandbox.mjs");
  const bootstrap = await import("./lib/e2e_bootstrap.mjs");
  const tabs = await import("../tools/vision_review/lib/tabs.mjs");

  const outDir = fs.mkdtempSync(path.join(os.tmpdir(), "studio-m54-visual-"));
  server = await sandbox.startIsolatedServer({ repoDir: REPO, outDir });
  baseUrl = server.baseUrl;

  const pw = await bootstrap.resolvePlaywrightModule();
  const chromium = pw.chromium || pw.default?.chromium;
  browser = await chromium.launch({
    executablePath: bootstrap.resolveChromiumExecutable(),
    args: bootstrap.CHROMIUM_LAUNCH_ARGS,
    headless: true,
  });

  // ---- F1: modal at the report's 2560x1440 second pass ----------------------
  runner.check("F1: Project Manager modal fits at 2560x1440 (second pass)", async () => {
    const { page, pageErrors } = await openPage({ width: 2560, height: 1440 });
    try {
      await tabs.openStudio(page, baseUrl);
      await openOtherProjectModal(page);
      const geom = await measureF1(page);
      await assertF1SecondPass(geom, "2560x1440");
      await assertNoPageErrors(pageErrors);
    } finally {
      await page.close();
    }
  });

  // ---- F1: modal at the common 1366x768 laptop size --------------------------
  runner.check("F1: Project Manager modal fits at 1366x768", async () => {
    const { page, pageErrors } = await openPage({ width: 1366, height: 768 });
    try {
      await tabs.openStudio(page, baseUrl);
      await openOtherProjectModal(page);
      const geom = await measureF1(page);
      await assertF1SecondPass(geom, "1366x768");
      await assertNoPageErrors(pageErrors);
    } finally {
      await page.close();
    }
  });

  // ---- ND1 + F2: ultrawide header states beyond the 2560 m51 coverage --------
  runner.check("ND1/F2: header sixth tab and profile selector fit at 3440 and 3840 px", async () => {
    for (const width of [3440, 3840]) {
      const { page, pageErrors } = await openPage({ width, height: 1440 });
      try {
        await tabs.openStudio(page, baseUrl);
        const header = await measureHeader(page);
        await assertHeaderSecondPass(header, `${width}x1440`, 300);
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