#!/usr/bin/env node
/**
 * M5.1 reusable screenshot test harness — deterministic PNG captures + layout telemetry.
 *
 * Usage: node tests/screenshot_harness.mjs [--smoke] [--viewports all|WxH,...] ...
 */
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import { DEFAULT_REPO_DIR } from './lib/e2e_bootstrap.mjs';
import { runScreenshotHarness } from './lib/screenshot_harness_browser.mjs';
import { harnessCliHelp, parseHarnessCliArgs } from './lib/screenshot_harness_core.mjs';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_FROM_FILE = path.resolve(__dirname, '..');

export async function main() {
  let opts;
  try {
    opts = parseHarnessCliArgs(process.argv.slice(2));
  } catch (err) {
    console.error(String(err.message || err));
    console.error(harnessCliHelp());
    process.exitCode = 2;
    return;
  }

  if (opts.help) {
    console.log(harnessCliHelp());
    return;
  }

  opts.repoDir = opts.repoDir || REPO_FROM_FILE || DEFAULT_REPO_DIR;

  try {
    const { manifest, manifestPath, reportPath } = await runScreenshotHarness(opts);
    if (opts.json) {
      console.log(JSON.stringify(manifest, null, 2));
    } else {
      console.log(
        JSON.stringify({
          ok: manifest.ok,
          manifestPath,
          reportPath,
          summary: manifest.summary,
          captureCount: manifest.captures.length,
        }),
      );
    }
    process.exitCode = manifest.ok ? 0 : 1;
  } catch (err) {
    console.error(JSON.stringify({ ok: false, error: String(err.message || err) }));
    process.exitCode = 1;
  }
}

const isDirectRun =
  process.argv[1] &&
  path.resolve(process.argv[1]) === path.resolve(fileURLToPath(import.meta.url));
if (isDirectRun) {
  main();
}