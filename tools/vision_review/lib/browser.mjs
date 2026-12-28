/**
 * Playwright orchestration for deterministic vision-review captures.
 */
import fs from 'node:fs';
import path from 'node:path';

import {
  CHROMIUM_LAUNCH_ARGS,
  resolveChromiumExecutable,
  resolvePlaywrightModule,
} from '../../../tests/lib/e2e_bootstrap.mjs';
import {
  captureTabWithRetry,
  discoverTabs,
  openStudio,
} from './tabs.mjs';
import { writeReport } from './report.mjs';
import { captureExtraStates } from './states.mjs';

function safeId(id, fallbackIndex) {
  const base = String(id || `tab_${fallbackIndex}`)
    .toLowerCase()
    .replace(/[^a-z0-9_-]+/g, '_')
    .replace(/^_+|_+$/g, '')
    .slice(0, 48);
  return base || `tab_${fallbackIndex}`;
}

export const LAYOUT_HEAVY_TABS = new Set(['quests', 'map', 'ltx', 'pack']);

export async function runCapture({
  repoDir,
  outDir,
  viewport,
  secondViewport,
  extraStates,
  tabLimit,
  quick,
  baseUrl,
  isolated,
}) {
  fs.mkdirSync(outDir, { recursive: true });
  const run = `vision-review-${new Date().toISOString().replace(/[:.]/g, '-')}`;
  const generatedAt = new Date().toISOString();

  const playwright = await resolvePlaywrightModule();
  const { chromium } = playwright;
  const executablePath = resolveChromiumExecutable();
  const browser = await chromium.launch({
    headless: true,
    executablePath,
    args: CHROMIUM_LAUNCH_ARGS,
  });

  const tabs = [];
  try {
    // Discover top-level tabs once on a throwaway page.
    const discoveryContext = await browser.newContext({
      viewport: { width: viewport.width, height: viewport.height },
      bypassCSP: true,
    });
    const discoveryPage = await discoveryContext.newPage();
    let discovered = [];
    try {
      await openStudio(discoveryPage, baseUrl);
      discovered = await discoverTabs(discoveryPage);
    } finally {
      await discoveryContext.close().catch(() => {});
    }
    if (!discovered.length) throw new Error('No top-level tabs discovered in Studio header');
    const selected = tabLimit ? discovered.slice(0, tabLimit) : discovered;

    const usedIds = new Map();
    for (let i = 0; i < selected.length; i += 1) {
      const tab = selected[i];
      let fileId = safeId(tab.id, i);
      if (usedIds.has(fileId)) fileId = `${fileId}_${i}`;
      usedIds.set(fileId, true);

      const screenshotRel = path.posix.join('screenshots', `${String(i + 1).padStart(2, '0')}_${fileId}.jpg`);
      const domRel = path.posix.join('dom', `${String(i + 1).padStart(2, '0')}_${fileId}.txt`);

      const result = await captureTabWithRetry({
        browser,
        contextOptions: {
          viewport: { width: viewport.width, height: viewport.height },
          bypassCSP: true,
        },
        baseUrl,
        tab,
        outDir,
        screenshotRel,
        domRel,
      });
      tabs.push(result);
    }

    let secondPass = null;
    if (secondViewport) {
      const secondTabs = [];
      const secondSelected = selected.filter((tab) => LAYOUT_HEAVY_TABS.has(tab.id));
      for (let i = 0; i < secondSelected.length; i += 1) {
        const tab = secondSelected[i];
        let fileId = safeId(tab.id, i);
        const screenshotRel = path.posix.join(
          'screenshots',
          `second_${secondViewport.width}`,
          `${String(i + 1).padStart(2, '0')}_${fileId}.jpg`,
        );
        const domRel = path.posix.join(
          'dom',
          `second_${secondViewport.width}`,
          `${String(i + 1).padStart(2, '0')}_${fileId}.txt`,
        );
        const result = await captureTabWithRetry({
          browser,
          contextOptions: {
            viewport: { width: secondViewport.width, height: secondViewport.height },
            bypassCSP: true,
          },
          baseUrl,
          tab,
          outDir,
          screenshotRel,
          domRel,
        });
        secondTabs.push(result);
      }
      secondPass = { viewport: secondViewport, tabs: secondTabs };
    }

    let extras = null;
    if (extraStates) {
      extras = await captureExtraStates({
        browser,
        contextOptions: {
          viewport: { width: viewport.width, height: viewport.height },
          bypassCSP: true,
        },
        baseUrl,
        outDir,
      });
    }
    const { index } = writeReport({
      outDir,
      run,
      viewport,
      generatedAt,
      tabs,
      secondPass,
      extras,
      baseUrl,
      quick,
      isolated,
    });
    return index;
  } finally {
    await browser.close().catch(() => {});
  }
}

