/**
 * Unit tests for screenshot harness core logic (no Playwright).
 * Run: node tests/screenshot_harness_node_test.mjs
 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

import {
  buildManifest,
  buildReportMarkdown,
  compareCapturesToBaseline,
  evaluateCaptureTelemetry,
  parseHarnessCliArgs,
  parseViewportsSpec,
  rectsIntersect,
  rectOverlapArea,
  slugifyTabLabel,
  writeManifestArtifacts,
} from './lib/screenshot_harness_core.mjs';

let passed = 0;
let failed = 0;

function check(name, fn) {
  try {
    fn();
    passed += 1;
    console.log(`ok - ${name}`);
  } catch (err) {
    failed += 1;
    console.error(`FAIL - ${name}:`, err.stack || err);
  }
}

check('parseHarnessCliArgs defaults', () => {
  const o = parseHarnessCliArgs([]);
  assert.equal(o.viewports, 'all');
  assert.equal(o.tabs, 'all');
  assert.equal(o.failOnOverflow, false);
  assert.equal(o.outDir, 'tmp/screenshot-harness');
});

check('parseHarnessCliArgs smoke and flags', () => {
  const o = parseHarnessCliArgs([
    '--smoke',
    '--fail-on-overflow',
    '--out-dir',
    '/tmp/out',
    '--baseline-dir',
    'baseline',
    '--tabs',
    'LTX,Quest',
  ]);
  assert.equal(o.smoke, true);
  assert.equal(o.viewports, '1280x720:smoke');
  assert.equal(o.failOnOverflow, true);
  assert.equal(o.outDir, '/tmp/out');
  assert.equal(o.baselineDir, 'baseline');
  assert.equal(o.tabs, 'LTX,Quest');
});

check('parseViewportsSpec single and all', () => {
  const one = parseViewportsSpec('800x600:lite');
  assert.deepEqual(one, [{ width: 800, height: 600, label: 'lite' }]);
  const all = parseViewportsSpec('all');
  assert.equal(all.length, 7);
});

check('slugifyTabLabel', () => {
  assert.equal(slugifyTabLabel('2. 3D World & Eden'), '2_3d_world_eden');
});

check('rectsIntersect and overlap area', () => {
  const a = { left: 0, top: 0, right: 10, bottom: 10 };
  const b = { left: 5, top: 5, right: 15, bottom: 15 };
  assert.ok(rectsIntersect(a, b));
  assert.equal(rectOverlapArea(a, b), 25);
});

check('evaluateCaptureTelemetry pass/warn/fail', () => {
  const pass = evaluateCaptureTelemetry({ horizontalOverflow: false, toolbarOverlaps: [] }, {
    pageErrors: [],
    consoleErrors: [],
    httpErrors: [],
  });
  assert.equal(pass.status, 'pass');

  const warn = evaluateCaptureTelemetry(
    { horizontalOverflow: true, scrollWidth: 2000, clientWidth: 1920, toolbarOverlaps: [{ a: 1 }] },
    { failOnOverflow: false },
  );
  assert.equal(warn.status, 'warn');

  const fail = evaluateCaptureTelemetry(
    { horizontalOverflow: true, scrollWidth: 2000, clientWidth: 1920 },
    { failOnOverflow: true },
  );
  assert.equal(fail.status, 'fail');
});

check('baseline compare changed/missing/new', () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ss-harness-'));
  const outDir = path.join(tmp, 'out');
  const baseDir = path.join(tmp, 'base');
  fs.mkdirSync(path.join(outDir, 'screenshots'), { recursive: true });
  fs.mkdirSync(path.join(baseDir, 'screenshots'), { recursive: true });

  const mini1x1 = Buffer.from(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==',
    'base64',
  );
  const mini2x2 = Buffer.from(
    'iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAYAAABytg0kAAAADklEQVQI12NgYGD4DwABBAEAIFFq1AAAAABJRU5ErkJggg==',
    'base64',
  );

  fs.writeFileSync(path.join(outDir, 'screenshots', 'a.png'), mini2x2);
  fs.writeFileSync(path.join(baseDir, 'screenshots', 'a.png'), mini1x1);
  fs.writeFileSync(path.join(baseDir, 'screenshots', 'old.png'), mini1x1);

  const manifest = {
    outDir,
    captures: [
      {
        relativePath: 'screenshots/a.png',
        absolutePath: path.join(outDir, 'screenshots', 'a.png'),
      },
    ],
  };
  const cmp = compareCapturesToBaseline(manifest, baseDir);
  assert.ok(cmp.enabled);
  assert.deepEqual(cmp.changed, ['screenshots/a.png']);
  assert.deepEqual(cmp.missing, ['screenshots/old.png']);
  assert.deepEqual(cmp.newFiles, []);
  assert.equal(cmp.dimensionMismatches.length, 1);
});

check('manifest + report writers', () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ss-report-'));
  const manifest = buildManifest({
    startedAt: 't0',
    finishedAt: 't1',
    outDir: tmp,
    baseUrl: 'http://127.0.0.1:9',
    viewports: [{ width: 1, height: 1, label: 'x' }],
    options: {},
    captures: [
      {
        viewport: { width: 1, height: 1, label: 'x' },
        tab: { label: 'Tab', slug: 'tab' },
        status: 'pass',
        telemetry: { horizontalOverflow: false, toolbarOverlaps: [] },
        pageErrors: [],
        consoleErrors: [],
        httpErrors: [],
        relativePath: 'screenshots/x.png',
      },
    ],
    baselineComparison: { enabled: false },
  });
  const { manifestPath, reportPath } = writeManifestArtifacts(tmp, manifest);
  assert.ok(fs.existsSync(manifestPath));
  assert.ok(fs.existsSync(reportPath));
  const md = buildReportMarkdown(manifest);
  assert.ok(md.includes('| Viewport |'));
});

if (failed > 0) {
  console.error(`SCREENSHOT_HARNESS_NODE_TESTS_FAIL passed=${passed} failed=${failed}`);
  process.exit(1);
}
console.log(`SCREENSHOT_HARNESS_NODE_TESTS_PASS ${passed}`);