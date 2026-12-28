/**
 * Extra UI state captures (loaded level/project, empty search, backend error).
 * Every state runs on a fresh page against the isolated sandbox server.
 */
import fs from 'node:fs';
import path from 'node:path';

import {
  attachCollectors,
  DETERMINISM_CSS,
  openStudio,
  clickTabForSwitch,
  waitForActiveTab,
  waitForTabContent,
  writeTabArtifacts,
} from './tabs.mjs';

async function writeBodySnapshot(page, outDir, domRel, title, selector = 'body') {
  const text = await page.evaluate((sel) => {
    const root = document.querySelector(sel);
    return root ? (root.innerText || '').trim() : '';
  }, selector);
  const domAbs = path.join(outDir, domRel);
  fs.mkdirSync(path.dirname(domAbs), { recursive: true });
  fs.writeFileSync(domAbs, `# State: ${title}\n# Root: ${selector}\n\n${text}\n`, 'utf8');
}

async function waitForText(page, selector, needle, timeoutMs = 8000) {
  const started = Date.now();
  while (Date.now() - started < timeoutMs) {
    const ok = await page.evaluate(({ sel, text }) => {
      const el = document.querySelector(sel);
      return Boolean(el && (el.innerText || el.textContent || '').includes(text));
    }, { sel: selector, text: needle }).catch(() => false);
    if (ok) return true;
    await page.waitForTimeout(200);
  }
  return false;
}

export const EXTRA_STATES = [
  {
    id: 'level_loaded',
    label: 'World — level loaded with a spawn selected',
    tab: 'map',
    description: 'World tab after l01_escape finishes loading; first spawn group expanded and spawn selected.',
    async run(page) {
      await clickTabForSwitch(page, 'map');
      await waitForActiveTab(page, 'map');
      await waitForTabContent(page, 'map', 10000);
      await page.evaluate(() => {
        const head = document.querySelector('#spawnList .spawn-group-head');
        if (head) head.click();
      });
      await page.waitForTimeout(400);
      const hasItem = await page.evaluate(() => Boolean(document.querySelector('#spawnList .spawn-item')));
      if (hasItem) {
        await page.evaluate(() => {
          const item = document.querySelector('#spawnList .spawn-item');
          if (item) item.click();
        });
        await page.waitForTimeout(900);
      }
    },
    async artifacts(page, { outDir, screenshotRel, domRel }) {
      await writeTabArtifacts(page, {
        outDir,
        screenshotRel,
        domRel,
        tabId: 'map',
        label: 'World — level loaded with a spawn selected',
      });
    },
  },
  {
    id: 'project_loaded',
    label: 'Project Manager — other_proj active',
    tab: 'header',
    description: 'Project Workspace Manager modal opened and switched from default to other_proj.',
    async run(page) {
      await page.evaluate(() => document.getElementById('btnV010ProjectMgr')?.click());
      await waitForText(page, '#v010ProjectModal', 'Project Workspace Manager', 8000);
      await page.waitForTimeout(400);
      await page.evaluate(() => {
        const btn = document.querySelector('.btn-switch-proj[data-pid="other_proj"]');
        if (btn) btn.click();
      });
      await waitForText(page, '#v010ProjectModal', 'other_proj', 8000);
      await page.waitForTimeout(1200);
    },
    async artifacts(page, { outDir, screenshotRel, domRel }) {
      await writeBodySnapshot(page, outDir, domRel, 'Project Manager — other_proj active', '#v010ProjectModal');
      await page.screenshot({
        path: path.join(outDir, screenshotRel),
        type: 'jpeg',
        quality: 80,
        animations: 'disabled',
        timeout: 120000,
      });
    },
    // Restore default project so later states see a known workspace.
    async cleanup(page) {
      await page.evaluate(() => {
        const btn = document.querySelector('.btn-switch-proj[data-pid="default"]');
        if (btn) btn.click();
      }).catch(() => {});
      await page.waitForTimeout(1000);
    },
  },
  {
    id: 'empty_ltx_search',
    label: 'Config — empty LTX search state',
    tab: 'ltx',
    description: 'Config tab with a query that matches no LTX file in the mounted data.',
    async run(page) {
      await clickTabForSwitch(page, 'ltx');
      await waitForActiveTab(page, 'ltx');
      await waitForTabContent(page, 'ltx');
      await page.evaluate(() => {
        const input = document.getElementById('ltxSearch');
        if (!input) return;
        input.value = 'zzzz_no_such_ltx';
        input.dispatchEvent(new Event('input', { bubbles: true }));
      });
      await waitForText(page, '#ltxList', 'No LTX files', 6000);
      await page.waitForTimeout(700);
    },
    async artifacts(page, { outDir, screenshotRel, domRel }) {
      await writeTabArtifacts(page, {
        outDir,
        screenshotRel,
        domRel,
        tabId: 'ltx',
        label: 'Config — empty LTX search state',
      });
    },
  },
  {
    id: 'backend_error_quests',
    label: 'Quests — backend error state',
    tab: 'quests',
    description: 'Quests tab when /api/quests/overview returns HTTP 500 (simulated backend failure).',
    async setup(page) {
      await page.route('**/api/quests/overview*', (route) => route.fulfill({
        status: 500,
        contentType: 'application/json',
        body: JSON.stringify({ ok: false, error: 'simulated backend failure' }),
      }));
    },
    async run(page) {
      await clickTabForSwitch(page, 'quests');
      await waitForActiveTab(page, 'quests');
      await waitForText(page, '#qGraphBadge', 'Quest data unavailable', 6000);
      await page.waitForTimeout(700);
    },
    async artifacts(page, { outDir, screenshotRel, domRel }) {
      await writeTabArtifacts(page, {
        outDir,
        screenshotRel,
        domRel,
        tabId: 'quests',
        label: 'Quests — backend error state',
      });
    },
  },
];

export async function captureExtraStates({
  browser,
  contextOptions,
  baseUrl,
  outDir,
}) {
  const extras = [];
  for (let i = 0; i < EXTRA_STATES.length; i += 1) {
    const def = EXTRA_STATES[i];
    const prefix = `extra_${String(i + 1).padStart(2, '0')}_${def.id}`;
    const screenshotRel = path.posix.join('screenshots', `${prefix}.jpg`);
    const domRel = path.posix.join('dom', `${prefix}.txt`);
    const result = {
      id: def.id,
      label: def.label,
      tab: def.tab,
      description: def.description,
      status: 'failed',
      screenshot: null,
      dom: null,
      errors: [],
      failed_requests: [],
    };
    let context;
    let page;
    let collectors;
    try {
      context = await browser.newContext({ ...contextOptions });
      page = await context.newPage();
      collectors = attachCollectors(page);
      if (def.setup) await def.setup(page);
      await openStudio(page, baseUrl);
      await page.addStyleTag({ content: DETERMINISM_CSS }).catch(() => {});
      await def.run(page);
      await page.addStyleTag({ content: DETERMINISM_CSS }).catch(() => {});
      await def.artifacts(page, { outDir, screenshotRel, domRel });
      result.status = 'pass';
      result.screenshot = screenshotRel;
      result.dom = domRel;
      result.errors.push(...collectors.errors);
      result.failed_requests.push(...collectors.failedRequests);
      if (def.cleanup) await def.cleanup(page);
    } catch (err) {
      result.errors.push(`state capture failed: ${err.message || String(err)}`);
      if (collectors) {
        result.errors.push(...collectors.errors);
        result.failed_requests.push(...collectors.failedRequests);
      }
    } finally {
      if (page) await page.close().catch(() => {});
      if (context) await context.close().catch(() => {});
    }
    extras.push(result);
  }
  return extras;
}
