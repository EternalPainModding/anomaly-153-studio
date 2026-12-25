/**
 * Pure screenshot-harness logic (CLI parsing, layout gates, manifest/report, baseline diff).
 * Safe to import from Node unit tests without Playwright.
 */
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';

import { DEFAULT_M51_RESOLUTIONS } from './e2e_bootstrap.mjs';

export { DEFAULT_M51_RESOLUTIONS };

export const DEFAULT_OUT_DIR = 'tmp/screenshot-harness';

export const TAB_SELECTORS =
  '.nav-tabs button, .nav-btn, [data-tab], .nav-tab, .tab-btn, [role="tab"]';

export const PRIMARY_CONTROL_SELECTORS = [
  '#btnV010Undo',
  '#btnRedo',
  '#btnCloseSettingsModal',
  '#addonSelector',
  'header .nav-btn',
  'header button',
  'header select',
].join(', ');

export const TOOLBAR_OVERLAP_CONTAINERS = 'header .nav-tabs, header .header-right, header .brand';

/** Deterministic CSS injected before each screenshot. */
export const DETERMINISM_CSS = `
*, *::before, *::after {
  animation-duration: 0s !important;
  animation-delay: 0s !important;
  transition-duration: 0s !important;
  transition-delay: 0s !important;
  caret-color: transparent !important;
}
#v010SettingsModal { display: none !important; }
`;

export function slugifyTabLabel(label, index = 0) {
  const base = String(label || `tab_${index}`)
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_|_$/g, '')
    .slice(0, 48);
  return base || `tab_${index}`;
}

export function parseViewportsSpec(spec) {
  if (!spec || spec === 'all') {
    return DEFAULT_M51_RESOLUTIONS.map(([w, h, label]) => ({ width: w, height: h, label }));
  }
  const parts = spec.split(',').map((s) => s.trim()).filter(Boolean);
  const parsed = [];
  for (const part of parts) {
    const m = /^(\d+)x(\d+)(?::(.+))?$/i.exec(part);
    if (!m) throw new Error(`Invalid viewport "${part}" (expected WIDTHxHEIGHT[:label])`);
    parsed.push({
      width: Number(m[1]),
      height: Number(m[2]),
      label: m[3] || `${m[1]}x${m[2]}`,
    });
  }
  return parsed;
}

/**
 * @param {string[]} argv  process.argv slice from index 2
 */
export function parseHarnessCliArgs(argv) {
  const opts = {
    viewports: 'all',
    tabs: 'all',
    outDir: DEFAULT_OUT_DIR,
    baselineDir: null,
    failOnOverflow: false,
    repoDir: null,
    smoke: false,
    help: false,
    json: false,
  };
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === '--help' || arg === '-h') {
      opts.help = true;
      continue;
    }
    if (arg === '--fail-on-overflow') {
      opts.failOnOverflow = true;
      continue;
    }
    if (arg === '--smoke') {
      opts.smoke = true;
      continue;
    }
    if (arg === '--json') {
      opts.json = true;
      continue;
    }
    if (arg === '--viewports' && argv[i + 1]) {
      opts.viewports = argv[++i];
      continue;
    }
    if (arg === '--tabs' && argv[i + 1]) {
      opts.tabs = argv[++i];
      continue;
    }
    if (arg === '--out-dir' && argv[i + 1]) {
      opts.outDir = argv[++i];
      continue;
    }
    if (arg === '--baseline-dir' && argv[i + 1]) {
      opts.baselineDir = argv[++i];
      continue;
    }
    if (arg === '--repo-dir' && argv[i + 1]) {
      opts.repoDir = argv[++i];
      continue;
    }
    throw new Error(`Unknown argument: ${arg}`);
  }
  if (opts.smoke) {
    opts.viewports = '1280x720:smoke';
  }
  return opts;
}

export function harnessCliHelp() {
  return `Screenshot Test Harness (Anomaly Studio M5.1)

Usage:
  node tests/screenshot_harness.mjs [options]

Options:
  --viewports SPEC   "all" (default) or comma-separated WIDTHxHEIGHT[:label]
  --tabs SPEC        "all" (default) or comma-separated substring filters
  --out-dir PATH     Output directory (default: ${DEFAULT_OUT_DIR})
  --baseline-dir PATH  Compare PNG hashes/dimensions against this directory
  --fail-on-overflow   Exit non-zero when horizontal overflow is detected
  --smoke              Single 1280x720 capture (quick smoke)
  --repo-dir PATH      Repository root (auto-detected by default)
  --json               Print manifest JSON to stdout after run
  --help               Show this help
`;
}

export function rectsIntersect(a, b) {
  return a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top;
}

/** Intersection area of two axis-aligned rects (DOMRect-like). */
export function rectOverlapArea(a, b) {
  const x = Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left));
  const y = Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top));
  return x * y;
}

/**
 * Evaluate layout telemetry collected in the browser (plain objects).
 * @param {object} telemetry
 * @param {{ failOnOverflow?: boolean, pageErrors?: string[], consoleErrors?: string[], httpErrors?: string[] }} ctx
 */
export function evaluateCaptureTelemetry(telemetry, ctx = {}) {
  const issues = [];
  const warnings = [];

  const pageErrors = ctx.pageErrors || [];
  const consoleErrors = ctx.consoleErrors || [];
  const httpErrors = ctx.httpErrors || [];

  if (pageErrors.length) issues.push({ kind: 'page_error', count: pageErrors.length });
  if (consoleErrors.length) issues.push({ kind: 'console_error', count: consoleErrors.length });
  if (httpErrors.length) issues.push({ kind: 'http_error', count: httpErrors.length });

  if (telemetry.horizontalOverflow) {
    const msg = {
      kind: 'horizontal_overflow',
      scrollWidth: telemetry.scrollWidth,
      clientWidth: telemetry.clientWidth,
    };
    if (ctx.failOnOverflow) issues.push(msg);
    else warnings.push(msg);
  }

  const clipped = telemetry.clippedControls || [];
  const zeroSize = telemetry.zeroSizeControls || [];
  const overlaps = telemetry.toolbarOverlaps || [];

  if (zeroSize.length) {
    warnings.push({ kind: 'zero_size_control', count: zeroSize.length, samples: zeroSize.slice(0, 5) });
  }
  if (clipped.length) {
    const msg = { kind: 'clipped_control', count: clipped.length, samples: clipped.slice(0, 5) };
    if (ctx.failOnOverflow) issues.push(msg);
    else warnings.push(msg);
  }
  if (overlaps.length) {
    warnings.push({ kind: 'toolbar_overlap', count: overlaps.length, samples: overlaps.slice(0, 5) });
  }

  let status = 'pass';
  if (issues.length) status = 'fail';
  else if (warnings.length) status = 'warn';

  return { status, issues, warnings };
}

/**
 * Layout probe executed inside the browser via page.evaluate.
 * Keep serializable — no closures from Node.
 */
export function collectLayoutTelemetryInBrowser() {
  const doc = document.documentElement;
  const horizontalOverflow = doc.scrollWidth > doc.clientWidth;

  function isVisible(el) {
    const st = getComputedStyle(el);
    if (st.display === 'none' || st.visibility === 'hidden' || st.opacity === '0') return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  }

  function controlMeta(el) {
    return {
      id: el.id || null,
      tag: el.tagName,
      text: (el.innerText || el.getAttribute('aria-label') || '').trim().slice(0, 40),
    };
  }

  const primarySel =
    '#btnV010Undo,#btnV010Redo,#btnCloseSettingsModal,#addonSelector,header .nav-btn,header button,header select';
  const clippedControls = [];
  const zeroSizeControls = [];
  const vw = window.innerWidth;
  const vh = window.innerHeight;

  for (const el of document.querySelectorAll(primarySel)) {
    if (!isVisible(el)) continue;
    const r = el.getBoundingClientRect();
    const meta = controlMeta(el);
    if (r.width <= 0.5 || r.height <= 0.5) {
      zeroSizeControls.push(meta);
      continue;
    }
    const outside = r.right < 0 || r.bottom < 0 || r.left > vw || r.top > vh;
    const clipped =
      outside || r.left < -1 || r.top < -1 || r.right > vw + 1 || r.bottom > vh + 1;
    if (clipped) {
      clippedControls.push({
        ...meta,
        rect: { left: r.left, top: r.top, right: r.right, bottom: r.bottom },
      });
    }
  }

  const toolbarOverlaps = [];
  const containers = 'header .nav-tabs, header .header-right, header .brand';
  for (const container of document.querySelectorAll(containers)) {
    const kids = Array.from(container.children).filter(isVisible);
    for (let i = 0; i < kids.length; i += 1) {
      for (let j = i + 1; j < kids.length; j += 1) {
        const a = kids[i].getBoundingClientRect();
        const b = kids[j].getBoundingClientRect();
        const overlapW = Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left));
        const overlapH = Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top));
        const area = overlapW * overlapH;
        if (area >= 4) {
          toolbarOverlaps.push({
            container: container.className || container.tagName,
            a: controlMeta(kids[i]),
            b: controlMeta(kids[j]),
            overlapArea: Math.round(area),
          });
        }
      }
    }
  }

  return {
    horizontalOverflow,
    scrollWidth: doc.scrollWidth,
    clientWidth: doc.clientWidth,
    clippedControls,
    zeroSizeControls,
    toolbarOverlaps,
  };
}

export function sha256File(filePath) {
  const hash = crypto.createHash('sha256');
  hash.update(fs.readFileSync(filePath));
  return hash.digest('hex');
}

export function pngDimensions(filePath) {
  const buf = fs.readFileSync(filePath);
  if (buf.length < 24 || buf.readUInt32BE(0) !== 0x89504e47) {
    throw new Error(`Not a PNG: ${filePath}`);
  }
  return { width: buf.readUInt32BE(16), height: buf.readUInt32BE(20) };
}

/**
 * @param {{ captures: object[] }} manifest
 * @param {string|null} baselineDir
 */
export function compareCapturesToBaseline(manifest, baselineDir) {
  if (!baselineDir) return { enabled: false, changed: [], missing: [], newFiles: [], dimensionMismatches: [] };
  const changed = [];
  const missing = [];
  const newFiles = [];
  const dimensionMismatches = [];

  for (const cap of manifest.captures) {
    const rel = cap.relativePath;
    const currentPath = cap.absolutePath || path.join(manifest.outDir, rel);
    const basePath = path.join(baselineDir, rel);
    if (!fs.existsSync(basePath)) {
      newFiles.push(rel);
      continue;
    }
    const baseDim = pngDimensions(basePath);
    const curDim = pngDimensions(currentPath);
    if (baseDim.width !== curDim.width || baseDim.height !== curDim.height) {
      dimensionMismatches.push({ relativePath: rel, baseline: baseDim, current: curDim });
    }
    const baseHash = sha256File(basePath);
    const curHash =
      typeof cap.sha256 === 'string' && /^[a-f0-9]{64}$/i.test(cap.sha256)
        ? cap.sha256
        : sha256File(currentPath);
    if (baseHash !== curHash) changed.push(rel);
  }

  const baselinePngs = [];
  function walk(dir, prefix = '') {
    if (!fs.existsSync(dir)) return;
    for (const name of fs.readdirSync(dir)) {
      const full = path.join(dir, name);
      const rel = prefix ? `${prefix}/${name}` : name;
      if (fs.statSync(full).isDirectory()) walk(full, rel);
      else if (name.endsWith('.png')) baselinePngs.push(rel);
    }
  }
  walk(baselineDir);
  const currentSet = new Set(manifest.captures.map((c) => c.relativePath));
  for (const rel of baselinePngs) {
    if (!currentSet.has(rel)) missing.push(rel);
  }

  return {
    enabled: true,
    baselineDir,
    changed,
    missing,
    newFiles,
    dimensionMismatches,
  };
}

export function buildManifest({
  harnessVersion = '0.2.0-m5.1',
  startedAt,
  finishedAt,
  outDir,
  baseUrl,
  viewports,
  options,
  captures,
  baselineComparison,
}) {
  const summary = { pass: 0, warn: 0, fail: 0 };
  for (const c of captures) summary[c.status] = (summary[c.status] || 0) + 1;

  return {
    harnessVersion,
    startedAt,
    finishedAt,
    outDir,
    baseUrl,
    viewports,
    options,
    summary,
    captures,
    baselineComparison: baselineComparison || { enabled: false },
    ok: summary.fail === 0 && (!baselineComparison?.enabled || (
      (baselineComparison.changed?.length || 0) === 0 &&
      (baselineComparison.dimensionMismatches?.length || 0) === 0
    )),
  };
}

export function buildReportMarkdown(manifest) {
  const lines = [];
  lines.push('# Screenshot Harness Report');
  lines.push('');
  lines.push(`- **Started:** ${manifest.startedAt}`);
  lines.push(`- **Finished:** ${manifest.finishedAt}`);
  lines.push(`- **Base URL:** ${manifest.baseUrl}`);
  lines.push(`- **Output:** \`${manifest.outDir}\``);
  lines.push(
    `- **Summary:** pass=${manifest.summary.pass || 0}, warn=${manifest.summary.warn || 0}, fail=${manifest.summary.fail || 0}`,
  );
  lines.push(`- **Overall ok:** ${manifest.ok}`);
  lines.push('');

  if (manifest.baselineComparison?.enabled) {
    const b = manifest.baselineComparison;
    lines.push('## Baseline comparison');
    lines.push('');
    lines.push(`- Baseline: \`${b.baselineDir}\``);
    lines.push(`- Changed: ${(b.changed || []).length}`);
    lines.push(`- New: ${(b.newFiles || []).length}`);
    lines.push(`- Missing: ${(b.missing || []).length}`);
    lines.push(`- Dimension mismatches: ${(b.dimensionMismatches || []).length}`);
    lines.push('');
  }

  lines.push('## Captures');
  lines.push('');
  lines.push('| Viewport | Tab | Status | Overflow | Overlaps | Errors | PNG |');
  lines.push('| --- | --- | --- | --- | --- | --- | --- |');
  for (const c of manifest.captures) {
    const overflow = c.telemetry?.horizontalOverflow ? 'yes' : 'no';
    const overlaps = (c.telemetry?.toolbarOverlaps || []).length;
    const errCount =
      (c.pageErrors?.length || 0) + (c.consoleErrors?.length || 0) + (c.httpErrors?.length || 0);
    lines.push(
      `| ${c.viewport.label} (${c.viewport.width}x${c.viewport.height}) | ${c.tab.label} | ${c.status} | ${overflow} | ${overlaps} | ${errCount} | \`${c.relativePath}\` |`,
    );
  }
  lines.push('');
  return `${lines.join('\n')}\n`;
}

export function writeManifestArtifacts(outDir, manifest) {
  fs.mkdirSync(outDir, { recursive: true });
  const manifestPath = path.join(outDir, 'manifest.json');
  const reportPath = path.join(outDir, 'report.md');
  fs.writeFileSync(manifestPath, `${JSON.stringify(manifest, null, 2)}\n`);
  fs.writeFileSync(reportPath, buildReportMarkdown(manifest));
  return { manifestPath, reportPath };
}