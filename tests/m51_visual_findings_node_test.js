/* Regression geometry tests for the 2026-12-28 visual review findings
 * F1 (Project Manager modal), F2 (header profile selector), F3 (quests
 * backend error), F4 (header brand) and F5 (LTX overrides header).
 *
 * These are real-browser DOM/geometry assertions against the isolated
 * sandbox server, not source-string/regex checks. Run:
 *   node tests/m51_visual_findings_node_test.js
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

function optionTextWidth(page, selector) {
  return page.evaluate((sel) => {
    const el = document.querySelector(sel);
    if (!el) return -1;
    const opt = el.selectedOptions && el.selectedOptions[0];
    if (!opt) return -1;
    const cs = getComputedStyle(el);
    const canvas = document.createElement("canvas");
    const ctx = canvas.getContext("2d");
    ctx.font = `${cs.fontStyle} ${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;
    return ctx.measureText(opt.textContent).width;
  }, selector);
}

// Measure the text area inside a select: clientWidth minus padding and
// border.  Comparing an option's text width to the select's OUTER width
// (the old F2/F3 check) lets a clipped option pass, because the arrow and
// padding sit outside the text area.  This is the measurement the DOM
// geometry needs: text must fit the content box.
function optionLayout(page, selector) {
  return page.evaluate((sel) => {
    const el = document.querySelector(sel);
    if (!el) return { contentWidth: -1, options: [] };
    const cs = getComputedStyle(el);
    const border = parseFloat(cs.borderLeftWidth) + parseFloat(cs.borderRightWidth);
    const pad = parseFloat(cs.paddingLeft) + parseFloat(cs.paddingRight);
    const canvas = document.createElement("canvas");
    const ctx = canvas.getContext("2d");
    ctx.font = `${cs.fontStyle} ${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;
    return {
      contentWidth: el.clientWidth - border - pad,
      options: [...el.options].map((o) => ({
        text: o.textContent,
        title: o.title || "",
        width: ctx.measureText(o.textContent).width,
      })),
    };
  }, selector);
}

function rectInfo(page, selector) {
  return page.evaluate((sel) => {
    const el = document.querySelector(sel);
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return {
      x: r.x, y: r.y, width: r.width, height: r.height,
      scrollWidth: el.scrollWidth, clientWidth: el.clientWidth,
      scrollHeight: el.scrollHeight, clientHeight: el.clientHeight,
      text: (el.textContent || "").trim().slice(0, 200),
      title: el.getAttribute("title") || "",
    };
  }, selector);
}

// Count line boxes by their vertical position. <wbr> segments on one line
// produce several client rects with the same top, so grouping by top (not
// left/top+left) is required to avoid counting a single line twice.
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

async function main() {
  const sandbox = await import("../tools/vision_review/lib/sandbox.mjs");
  const bootstrap = await import("./lib/e2e_bootstrap.mjs");
  const tabs = await import("../tools/vision_review/lib/tabs.mjs");

  const outDir = fs.mkdtempSync(path.join(os.tmpdir(), "studio-f1-test-"));
  server = await sandbox.startIsolatedServer({ repoDir: REPO, outDir });
  baseUrl = server.baseUrl;

  const pw = await bootstrap.resolvePlaywrightModule();
  const chromium = pw.chromium || pw.default?.chromium;
  browser = await chromium.launch({
    executablePath: bootstrap.resolveChromiumExecutable(),
    args: bootstrap.CHROMIUM_LAUNCH_ARGS,
    headless: true,
  });

  // ---- F1: Project Workspace Manager modal at 1600x900 --------------------
  runner.check("F1: Project Manager modal keeps both panes and the Lua preview usable", async () => {
    const { page, pageErrors } = await openPage({ width: 1600, height: 900 });
    try {
      await tabs.openStudio(page, baseUrl);
      await page.evaluate(() => document.getElementById("btnV010ProjectMgr")?.click());
      await page.waitForFunction(() => {
        const m = document.getElementById("v010ProjectModal");
        return m && m.style.display === "flex"
          && (m.innerText || "").includes("Project Workspace Manager");
      }, null, { timeout: 15000 });
      await page.waitForTimeout(300);
      await page.evaluate(() => {
        const btn = document.querySelector('.btn-switch-proj[data-pid="other_proj"]');
        if (!btn) throw new Error("other_proj Switch button not found");
        btn.click();
      });
      await page.waitForFunction(() => {
        const el = document.getElementById("lblLuaScriptRelPath");
        return el && /mod_studio_spawns_other_proj\.script/.test(el.textContent || "");
      }, null, { timeout: 15000 });
      await page.waitForTimeout(600);

      const geom = await page.evaluate(() => {
        const modal = document.getElementById("v010ProjectModal");
        const dialog = modal.firstElementChild;
        const grid = dialog.querySelector("div[style*='grid-template-columns']");
        const right = grid ? grid.children[1] : null;
        const left = grid ? grid.children[0] : null;
        const preview = document.getElementById("txtLuaSpawnPreview");
        const idCode = left ? left.querySelector("code") : null;
        const path = document.getElementById("lblLuaScriptRelPath");
        const dr = dialog.getBoundingClientRect();
        const pr = preview ? preview.getBoundingClientRect() : null;
        const rr = right ? right.getBoundingClientRect() : null;
        const lr = left ? left.getBoundingClientRect() : null;
        const pathRect = path ? path.getBoundingClientRect() : null;
        return {
          dialogWidth: dr.width, dialogTop: dr.top, dialogBottom: dr.bottom,
          rightWidth: rr ? rr.width : 0, rightLeft: rr ? rr.left : 0, rightRight: rr ? rr.right : 0, rightBottom: rr ? rr.bottom : 0,
          leftWidth: lr ? lr.width : 0,
          previewTop: pr ? pr.top : null, previewBottom: pr ? pr.bottom : null, previewLeft: pr ? pr.left : 0, previewRight: pr ? pr.right : 0,
          previewText: preview ? (preview.value || "").length : 0,
          pathWidth: pathRect ? pathRect.width : 0, pathLeft: pathRect ? pathRect.left : 0, pathRight: pathRect ? pathRect.right : 0,
          projectId: idCode ? idCode.textContent : "",
        };
      });

      assert.ok(geom.dialogWidth >= 1000,
        `modal dialog is ${Math.round(geom.dialogWidth)}px wide (expected >= 1000)`);
      assert.ok(geom.rightWidth >= 400,
        `right pane is ${Math.round(geom.rightWidth)}px wide (expected >= 400)`);
      assert.ok(geom.leftWidth >= 400,
        `left pane is ${Math.round(geom.leftWidth)}px wide (expected >= 400)`);
      assert.ok(geom.pathWidth >= 240, `script path is squeezed to ${Math.round(geom.pathWidth)}px (expected >= 240)`);
      assert.ok(await lineCount(page, "#lblLuaScriptRelPath") <= 2, "script path wraps into more than two lines");
      assert.equal(await lineCount(page, "#v010ProjectModal code"), 1, "Project ID wraps mid-word");
      assert.ok(await lineCount(page, "#lblLuaSpawnTitle") <= 2, "Lua spawn heading wraps into more than two lines");
      assert.ok(geom.pathLeft >= geom.rightLeft - 1 && geom.pathRight <= geom.rightRight + 1, "script path overflows its right pane");
      assert.ok(geom.previewLeft >= geom.rightLeft - 1 && geom.previewRight <= geom.rightRight + 1 && geom.previewBottom <= geom.rightBottom + 1, "Lua preview overflows its right pane");
      assert.ok(geom.previewTop !== null && geom.previewTop >= geom.dialogTop - 1,
        "Lua preview starts above the modal dialog");
      assert.ok(geom.previewBottom !== null && geom.previewBottom <= geom.dialogBottom + 1,
        "Lua preview ends below the modal dialog");
      assert.ok(geom.previewText > 100, "Lua preview is unexpectedly empty");
      assert.match(geom.projectId, /projects\/other_proj\/project\.anomaly/);
      await assertNoPageErrors(pageErrors);
    } finally {
      await page.close();
    }
  });

  // ---- F2: Target Game Profile selector at 2560x1440 -----------------------
  runner.check("F2: header Target Game Profile selector fits the profile label at 2560x1440", async () => {
    const { page, pageErrors } = await openPage({ width: 2560, height: 1440 });
    try {
      await tabs.openStudio(page, baseUrl);
      const needed = await optionTextWidth(page, "#addonSelector");
      const layout = await optionLayout(page, "#addonSelector");
      assert.ok(layout.contentWidth > 0, "addon selector has content width");
      assert.ok(needed <= layout.contentWidth + 1,
        `profile label needs ${Math.round(needed)}px, selector content is ${Math.round(layout.contentWidth)}px`);
      assert.match(await page.evaluate(() => document.getElementById("addonSelector").selectedOptions[0].textContent), /S\.T\.A\.L\.K\.E\.R\./);
      await assertNoPageErrors(pageErrors);
    } finally {
      await page.close();
    }
  });

  // ---- F3: Quests backend error at 1600x900 --------------------------------
  runner.check("F3: quests backend error shows an available error state in badge/select/sidebar", async () => {
    const { page, pageErrors } = await openPage({ width: 1600, height: 900 });
    try {
      await page.route("**/api/quests/overview*", (route) => route.fulfill({
        status: 500,
        contentType: "application/json",
        body: JSON.stringify({ ok: false, error: "simulated backend failure" }),
      }));
      await tabs.openStudio(page, baseUrl);
      await tabs.clickTabForSwitch(page, "quests");
      await tabs.waitForActiveTab(page, "quests");
      await page.waitForFunction(() => {
        const badge = document.getElementById("qGraphBadge");
        return badge && /Quest data unavailable/.test(badge.textContent || "");
      }, null, { timeout: 15000 });

      const badge = await rectInfo(page, "#qValidationBadge");
      assert.ok(badge, "validation badge exists");
      assert.ok(!/Validation: \.\.\./.test(badge.text),
        `validation badge still shows the loading ellipsis: "${badge.text}"`);
      assert.match(badge.text, /unavailable|error/i);

      const select = await rectInfo(page, "#qCampaignSelect");
      assert.ok(select && select.width > 0, "campaign select has width");
      const needed = await optionTextWidth(page, "#qCampaignSelect");
      assert.ok(needed <= select.width + 1,
        `error campaign label needs ${Math.round(needed)}px, select is ${Math.round(select.width)}px`);
      assert.match(select.text, /Campaigns unavailable/i);

      const list = await rectInfo(page, "#qItemList");
      assert.ok(list, "quest list exists");
      assert.match(list.text, /unavailable|backend error/i,
        `sidebar does not show an error state: "${list.text.slice(0, 200)}"`);
      assert.ok(!/Custom graph is empty\./.test(list.text),
        "sidebar still shows the normal empty-graph state");

      const fullMessage = await page.evaluate(() => {
        const sel = document.getElementById("qCampaignSelect");
        const panel = document.getElementById("qValidationPanel");
        return {
          selectTitle: sel ? sel.getAttribute("title") || "" : "",
          panel: panel ? panel.textContent || "" : "",
        };
      });
      assert.match(fullMessage.selectTitle, /backend error, reopen tab to retry/i,
        "full backend-error message missing from the campaign select tooltip");
      assert.match(fullMessage.panel, /backend error, reopen tab to retry/i,
        "full backend-error message missing from the validation panel");
      await assertNoPageErrors(pageErrors);
    } finally {
      await page.close();
    }
  });

  // ---- F4: header brand at 1600x900 ----------------------------------------
  runner.check("F4: header brand shows the full title at 1600x900", async () => {
    const { page, pageErrors } = await openPage({ width: 1600, height: 900 });
    try {
      await tabs.openStudio(page, baseUrl);
      const brand = await rectInfo(page, ".brand span:first-of-type");
      assert.ok(brand && brand.width > 0, "brand element has width");
      assert.ok(brand.scrollWidth <= brand.clientWidth + 1,
        `brand ellipsized: scrollWidth=${brand.scrollWidth} clientWidth=${brand.clientWidth}`);
      assert.match(brand.text, /S\.T\.A\.L\.K\.E\.R\. ANOMALY 1\.5\.3 STUDIO/);
      await assertNoPageErrors(pageErrors);
    } finally {
      await page.close();
    }
  });

  // ---- F5: LTX Project Overrides header at 1600x900 -------------------------
  runner.check("F5: LTX Project Overrides header is not ellipsized at 1600x900", async () => {
    const { page, pageErrors } = await openPage({ width: 1600, height: 900 });
    try {
      await tabs.openStudio(page, baseUrl);
      await tabs.clickTabForSwitch(page, "ltx");
      await tabs.waitForActiveTab(page, "ltx");
      await page.waitForFunction(() => {
        const el = document.getElementById("ltxOverridesHeader");
        return el && /Project Overrides \(0\) — /.test(el.textContent || "");
      }, null, { timeout: 15000 });
      const header = await rectInfo(page, "#ltxOverridesHeader");
      assert.ok(header, "override header exists");
      assert.ok(header.scrollWidth <= header.clientWidth + 1,
        `override header ellipsized: scrollWidth=${header.scrollWidth} clientWidth=${header.clientWidth}`);
      assert.match(header.text, /Project Overrides/i);
      await assertNoPageErrors(pageErrors);
    } finally {
      await page.close();
    }
  });

  // ---- F6: World placement preset at 1600x900 ------------------------------
  runner.check("F6: World placement preset labels fit at 1600x900", async () => {
    const { page, pageErrors } = await openPage({ width: 1600, height: 900 });
    try {
      await tabs.openStudio(page, baseUrl);
      await tabs.clickTabForSwitch(page, "map");
      await tabs.waitForActiveTab(page, "map");
      await page.waitForFunction(() => {
        const el = document.getElementById("selPlacePreset");
        return el && el.offsetWidth > 0 && el.selectedOptions[0];
      }, null, { timeout: 15000 });
      const layout = await optionLayout(page, "#selPlacePreset");
      assert.ok(layout.contentWidth > 0, "placement select has content width");
      assert.ok(layout.options.length > 0, "placement presets are populated");
      for (const opt of layout.options) {
        assert.ok(opt.width <= layout.contentWidth + 1,
          `placement option "${opt.text}" needs ${Math.round(opt.width)}px, content is ${Math.round(layout.contentWidth)}px`);
        assert.ok(opt.title && opt.title !== opt.text,
          `placement option "${opt.text}" is missing its full tooltip title`);
      }
      const selected = await page.evaluate(() => {
        const el = document.getElementById("selPlacePreset");
        return {
          text: el.selectedOptions[0].textContent,
          title: el.selectedOptions[0].title,
          selectTitle: el.title,
        };
      });
      assert.match(selected.text, /Supply Case \(quest_case_01\)/);
      assert.match(selected.title, /Quest Box: Supply Case \(quest_case_01\)/);
      assert.match(selected.selectTitle, /Quest Box: Supply Case \(quest_case_01\)/);
      await assertNoPageErrors(pageErrors);
    } finally {
      await page.close();
    }
  });

  // ---- F7: Quests campaign custom label at 1600x900 / 2560x1440 -------------
  runner.check("F7: Quests campaign custom label fits at 1600x900 and 2560x1440", async () => {
    for (const viewport of [{ width: 1600, height: 900 }, { width: 2560, height: 1440 }]) {
      const { page, pageErrors } = await openPage(viewport);
      try {
        await tabs.openStudio(page, baseUrl);
        await page.waitForFunction(() => {
          const el = document.getElementById("qCampaignSelect");
          return el && el.value === "custom" && el.selectedOptions[0];
        }, null, { timeout: 15000 });
        const layout = await optionLayout(page, "#qCampaignSelect");
        assert.ok(layout.contentWidth > 0, "campaign select has content width");
        const custom = layout.options.find((o) => o.text === "Custom graph (no campaign)");
        assert.ok(custom, "short custom-graph option is missing");
        assert.ok(custom.width <= layout.contentWidth + 1,
          `custom label needs ${Math.round(custom.width)}px, content is ${Math.round(layout.contentWidth)}px`);
        assert.match(custom.title, /Custom graph \(your own nodes, no campaign\)/);
        const selected = await page.evaluate(() => {
          const el = document.getElementById("qCampaignSelect");
          return {
            text: el.selectedOptions[0].textContent,
            title: el.selectedOptions[0].title,
            selectTitle: el.title,
          };
        });
        assert.match(selected.text, /Custom graph \(no campaign\)/);
        assert.match(selected.title, /Custom graph \(your own nodes, no campaign\)/);
        assert.match(selected.selectTitle, /Custom graph \(your own nodes, no campaign\)/);
        await assertNoPageErrors(pageErrors);
      } finally {
        await page.close();
      }
    }
  });

  // ---- ND1: header sixth nav tab from 1401 to 2560 px ----------------------
  runner.check("ND1: header sixth nav tab fits from 1401 to 2560 px", async () => {
    for (const width of [1401, 1500, 1600, 1799, 1800, 1801, 1900, 2000, 2100, 2200, 2560]) {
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