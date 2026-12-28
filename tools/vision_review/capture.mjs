#!/usr/bin/env node
/**
 * Anomaly Studio deterministic screenshot + DOM capture harness.
 *
 * Usage:
 *   node tools/vision_review/capture.mjs --out <dir> [--quick] [--tabs all|<n>]
 *        [--viewport <WxH>] [--base-url <url>]
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import { helpText, parseArgs } from './lib/args.mjs';
import { startIsolatedServer } from './lib/sandbox.mjs';
import { runCapture } from './lib/browser.mjs';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_DIR = path.resolve(__dirname, '..', '..');

async function main() {
  let opts;
  try {
    opts = parseArgs(process.argv.slice(2));
  } catch (err) {
    console.error(`[vision-review] ${err.message}`);
    console.error(helpText());
    process.exitCode = 2;
    return;
  }
  if (opts.help) {
    console.log(helpText());
    return;
  }

  const outDir = path.resolve(process.cwd(), opts.outDir);
  fs.mkdirSync(outDir, { recursive: true });

  let server = null;
  let baseUrl = opts.baseUrl;
  let isolated = false;
  try {
    if (!baseUrl) {
      server = await startIsolatedServer({ repoDir: REPO_DIR, outDir });
      baseUrl = server.baseUrl;
      isolated = true;
    }
    const index = await runCapture({
      repoDir: REPO_DIR,
      outDir,
      viewport: opts.viewport,
      secondViewport: opts.secondViewport || null,
      extraStates: opts.extraStates || false,
      tabLimit: opts.tabLimit || null,
      quick: opts.quick,
      baseUrl,
      isolated,
    });
    const failed = index.tabs.filter((t) => t.status !== 'pass');
    console.log(
      `[vision-review] captured ${index.tabs.length} tab(s), ${failed.length} failed -> ${path.join(outDir, 'index.json')}`,
    );
    for (const tab of failed) {
      console.log(`[vision-review] FAILED ${tab.id}: ${tab.errors[0] || 'unknown error'}`);
    }
  } finally {
    if (server) server.stop();
  }
}

main().catch((err) => {
  console.error(`[vision-review] fatal: ${err.message || err}`);
  if (err.stack) console.error(err.stack);
  process.exitCode = 1;
});
