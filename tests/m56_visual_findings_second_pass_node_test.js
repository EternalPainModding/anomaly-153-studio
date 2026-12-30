/* Second-pass regression coverage for the 2026-12-28 visual-review findings.
 *
 * The original m51/m52/m54/m55 suites cover F1 and ND1 at the report's main
 * widths (1024-2560, plus 3440/3840) and F2 at 2560 on the quests tab.  This
 * file closes the remaining gaps without changing production behaviour:
 *
 *  - ND1: the header sixth tab at 2561-3439 px (between the m51 upper bound
 *    and the m54 ultrawide lower bound).
 *  - F2: the Target Game Profile selector on ALL six tabs at 2560x1440, not
 *    only the quests tab (the finding says "on every tab").
 *  - F3/F4/F5/F6: the already-fixed second viewport (2560x1440) states from
 *    the 2026-12-28 report, so a later regression cannot silently reintroduce
 *    them at the only other reviewed width.
 *
 * These are real-browser DOM/geometry assertions against the isolated sandbox
 * server, not source-string or regex checks. Run:
 *   node tests/m56_visual_findings_second_pass_node_test.js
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
      right: r.right, bottom: r.bottom,
      scrollWidth: el.scrollWidth, clientWidth: el.clientWidth,
      scrollHeight: el.scrollHeight, clientHeight: el.clientHeight,
      text: (el.textContent || "").trim().slice(0, 400),
      title: el.getAttribute("title") || "",
    };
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

async function assertHeaderClean(header, label, minSelectorWidth) {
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

  const outDir = fs.mkdtempSync(path.join(os.tmpdir(), "studio-m56-visual-"));
  server = await sandbox.startIsolatedServer({ repoDir: REPO, outDir });
  baseUrl = server.baseUrl;

  const pw = await bootstrap.resolvePlaywrightModule();
  const chromium = pw.chromium || pw.default?.chromium;
  browser = await chromium.launch({
    executablePath: bootstrap.resolveChromiumExecutable(),
    args: bootstrap.CHROMIUM_LAUNCH_ARGS,
    headless: true,
  });

  // ---- ND1: 2561-3439, the gap between m51 (<=2560) and m54 (>=3440) -------
  runner.check("ND1: header sixth nav tab fits from 2561 to 3439 px", async () => {
    for (const width of [2561, 2600, 2800, 3000, 3200, 3400]) {
      const { page, pageErrors } = await openPage({ width, height: 1440 });
      try {
        await tabs.openStudio(page, baseUrl);
        const header = await measureHeader(page);
        await assertHeaderClean(header, `${width}x1440`, 300);
        await assertNoPageErrors(pageErrors);
      } finally {
        await page.close();
      }
    }
  });

  // ---- F2: every tab at 2560x1440 ------------------------------------------
  runner.check("F2: header Target Game Profile selector fits on every tab at 2560x1440", async () => {
    for (const tab of ["quests", "map", "ogf", "ltx", "pack", "howto"]) {
      const { page, pageErrors } = await openPage({ width: 2560, height: 1440 });
      try {
        await tabs.openStudio(page, baseUrl);
        if (tab !== "quests") {
          await tabs.clickTabForSwitch(page, tab);
          await tabs.waitForActiveTab(page, tab);
        }
        const layout = await optionLayout(page, "#addonSelector");
        assert.ok(layout.contentWidth > 0, `${tab}: addon selector has content width`);
        assert.ok(layout.options.length > 0, `${tab}: addon selector has options`);
        const header = await measureHeader(page);
        const selected = layout.options.find((o) => o.text === header.selText) || layout.options[0];
        assert.ok(selected.width <= layout.contentWidth + 1,
          `${tab}: profile label "${selected.text}" needs ${Math.round(selected.width)}px, content is ${Math.round(layout.contentWidth)}px`);
        await assertHeaderClean(header, `${tab} 2560x1440`, 300);
        await assertNoPageErrors(pageErrors);
      } finally {
        await page.close();
      }
    }
  });

  // ---- F3: backend error at the report's 2560x1440 second pass ---------------
  runner.check("F3: quests backend error state at 2560x1440", async () => {
    const { page, pageErrors } = await openPage({ width: 2560, height: 1440 });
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
      const needed = await optionLayout(page, "#qCampaignSelect");
      const selectedLabel = needed.options.find((o) => o.text === select.text);
      assert.ok(selectedLabel, "selected campaign option is missing");
      assert.ok(selectedLabel.width <= select.width + 1,
        `error campaign label needs ${Math.round(selectedLabel.width)}px, select is ${Math.round(select.width)}px`);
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

  // ---- F4/F5/F6: the report's 2560x1440 second pass -------------------------
  runner.check("F4: header brand shows the full title at 2560x1440", async () => {
    const { page, pageErrors } = await openPage({ width: 2560, height: 1440 });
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

  runner.check("F5: LTX Project Overrides header is not ellipsized at 2560x1440", async () => {
    const { page, pageErrors } = await openPage({ width: 2560, height: 1440 });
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

  runner.check("F6: World placement preset labels fit at 2560x1440", async () => {
    const { page, pageErrors } = await openPage({ width: 2560, height: 1440 });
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