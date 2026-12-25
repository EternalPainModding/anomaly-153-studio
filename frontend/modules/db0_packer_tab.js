/**
 * frontend/modules/db0_packer_tab.js  (M2.3 slice 28)
 * Tab 4: pack-tab .db0 builder UI
 */
"use strict";

function formatPreflightReportLines(data) {
  const s = (data && data.summary) || {};
  const lines = [
    `Unified pre-flight check: ${data && data.ok ? 'ALL CHECKS PASSED' : 'BLOCKER(S) FOUND'}`,
    `Checks: ${s.checks_passed || 0}/${s.checks_run || 0} passed`,
    `Errors: ${s.error_count || 0}  Warnings: ${s.warn_count || 0}`,
    '',
  ];
  for (const c of ((data && data.checks) || [])) {
    lines.push(`[${c.domain}] ${c.ok ? 'OK' : 'FAILED'} (${c.error_count || 0} errors, ${c.warn_count || 0} warnings)`);
    for (const e of (c.errors || []).slice(0, 8)) {
      lines.push(`  ! ${e.code || 'error'}: ${e.message_en || e.message || ''}`);
    }
    for (const w of (c.warnings || []).slice(0, 5)) {
      lines.push(`  - ${w.code || 'warn'}: ${w.message_en || w.message || ''}`);
    }
  }
  if (data && Array.isArray(data.errors) && data.errors.length) {
    lines.push('', 'Summary errors:');
    for (const e of data.errors.slice(0, 12)) {
      lines.push(`  ! ${e.code || 'error'}: ${e.message_en || e.message || ''}`);
    }
  }
  return lines;
}

function renderPreflightReport(data) {
  const log = document.getElementById('packResultLog');
  const summary = document.getElementById('preflightSummaryPanel');
  const lines = formatPreflightReportLines(data);
  if (log) log.textContent = lines.join('\n');
  if (summary) {
    const s = (data && data.summary) || {};
    summary.textContent = `${data && data.ok ? 'PASS' : 'BLOCKED'} — ${s.checks_passed || 0}/${s.checks_run || 0} checks, ${s.error_count || 0} error(s)`;
  }
}

function renderExportDb0Failure(data, status) {
  const log = document.getElementById('packResultLog');
  if (status === 400 && data && (data.checks || data.summary)) {
    renderPreflightReport(data);
    return;
  }
  const msg = (data && (data.error || data.message_en)) || `HTTP ${status}`;
  const deployOnly = data && data.code === 'DEPLOY_COPY_FAILED';
  if (log) {
    log.textContent = deployOnly
      ? `WARNING: .db0 archive built and verified; deploy copy failed.\n${msg}`
      : `ERROR: .db0 export failed.\n${msg}`;
  }
}

// === TAB 4: DB0 PACKER ===
async function buildDbArchive() {
  const modName = document.getElementById('packModNameInput')?.value || 'Anomaly_Studio_Custom_Mod';
  const out = document.getElementById('packOutputName')?.value || 'zzz_anomaly_studio_custom_mod.db0';
  const deployTarget = document.getElementById('packDeployTarget')?.value || 'exports';
  const log = document.getElementById('packResultLog');
  if (log) log.textContent = `Compiling & packing ${out} (Direct .db0 VFS)...`;
  let data;
  try {
    const res = await fetch('/api/export_db0', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ project: window.activeStudioProjectId || 'default', mod_name: modName, archive_name: out, deploy_target: deployTarget })
    });
    data = await res.json().catch(() => null);
    if (!data) throw new Error(`HTTP ${res.status} (no JSON response)`);
    if (!res.ok || data.ok === false) {
      if (typeof renderExportDb0Failure === "function") {
        renderExportDb0Failure(data, res.status);
      } else if (log) {
        const msg = (data && (data.error || data.message_en)) || `HTTP ${res.status}`;
        log.textContent = `ERROR: .db0 export failed.\n${msg}`;
      }
      const deployOnly = data && data.code === 'DEPLOY_COPY_FAILED';
      const fallback = deployOnly
        ? `.db0 built but deploy copy failed (HTTP ${res.status})`
        : `.db0 export failed (HTTP ${res.status})`;
      window.showStudioToast?.(data.error || data.message_en || fallback, true);
      return;
    }
  } catch (err) {
    // Paket AM: was an unhandled rejection leaving "Compiling &
    // packing..." standing forever -- reads as still working.
    if (log) log.textContent = `ERROR: .db0 export failed (${(err && err.message) || err}). Nothing was packed.`;
    window.showStudioToast?.(`.db0 export failed: ${(err && err.message) || err}`, true);
    return;
  }
  if (log && data.ok) {
    log.textContent = `SUCCESS!\nArchive: ${data.output_db0} (${data.size_bytes.toLocaleString('en-US')} Bytes)\nVerified TOC Entries (${data.verified_toc_count}):\n  - ${(data.verified_files || []).join('\n  - ')}`;
  }
}
export function createStub() { return {}; }

/**
 * M3.5: unified pre-flight check across Quests, Dialogs, Spawns,
 * LTX/DLTX overrides, and Assets. POSTs /api/preflight (dry run, no
 * writes, no pack) and renders a combined pass/fail report.
 */
export async function runUnifiedPreFlight() {
  const log = document.getElementById('packResultLog');
  const project = window.activeStudioProjectId || 'default';
  if (log) log.textContent = `Running unified pre-flight check for project "${project}"...`;
  let data;
  try {
    const res = await fetch('/api/preflight', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ project, level: window.currentLevel || 'l01_escape' }),
    });
    data = await res.json().catch(() => null);
    if (!data) throw new Error(`HTTP ${res.status} (no JSON response)`);
  } catch (err) {
    if (log) log.textContent = `ERROR: pre-flight check failed (${(err && err.message) || err}). Nothing was checked.`;
    window.showStudioToast?.(`Pre-flight check failed: ${(err && err.message) || err}`, true);
    return;
  }
  renderPreflightReport(data);
  const s = data.summary || {};
  window.showStudioToast?.(
    `Pre-flight check ${data.ok ? 'passed' : 'found blocker(s)'} (${s.checks_passed || 0}/${s.checks_run || 0} checks)`, !data.ok);
}

/**
 * M3.5: Build a Mod Organizer 2 / ModDB ready .zip export for the current
 * project. Gated by the unified pre-flight check so no unverified archive
 * is ever produced. POSTs /api/quests/export_mod (build_moddb_addon_zip)
 * which writes a real gamedata/ hierarchy zip (Settings → mods output path, or exports/) and returns a
 * download URL, then triggers a browser download of that file.
 */
async function buildMo2Zip() {
  const log = document.getElementById('packResultLog');
  const modName = document.getElementById('packModNameInput')?.value || 'Anomaly_Studio_Custom_Mod';
  const version = document.getElementById('packMo2Version')?.value || '1.0.0';
  const author = document.getElementById('packMo2Author')?.value || 'EternalPain / Anomaly Studio 1.5.3';
  const project = window.activeStudioProjectId || 'default';
  const level = window.currentLevel || 'l01_escape';

  // --- 1. Unified pre-flight gate (dry run, no writes, no pack) -------
  if (log) log.textContent = `Running unified pre-flight before MO2 .zip export for "${project}"...`;
  let pre;
  try {
    const res = await fetch('/api/preflight', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ project, level }),
    });
    pre = await res.json().catch(() => null);
    if (!pre) throw new Error(`HTTP ${res.status} (no JSON response)`);
  } catch (err) {
    if (log) log.textContent = `ERROR: MO2 .zip pre-flight failed (${(err && err.message) || err}). Nothing was exported.`;
    window.showStudioToast?.(`MO2 .zip pre-flight failed: ${(err && err.message) || err}`, true);
    return;
  }
  if (!pre.ok) {
    renderPreflightReport(pre);
    const s = pre.summary || {};
    window.showStudioToast?.(`MO2 .zip blocked: ${s.error_count || 0} pre-flight error(s)`, true);
    return;
  }

  // --- 2. Build the real MO2-ready .zip via /api/quests/export_mod -----
  if (log) log.textContent = `Building MO2-ready .zip "${modName}_v${version}.zip"...`;
  const payload = {
    mod_name: modName,
    version,
    author,
    description: 'Created with S.T.A.L.K.E.R. Anomaly 1.5.3 Studio',
    include_loadscreen: true,
    level,
  };
  let data;
  let res;
  try {
    res = await fetch('/api/quests/export_mod', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    data = await res.json().catch(() => null);
    if (!data) throw new Error(`HTTP ${res.status} (no JSON response)`);
  } catch (err) {
    if (log) log.textContent = `ERROR: MO2 .zip export failed (${(err && err.message) || err}). Nothing was exported.`;
    window.showStudioToast?.(`MO2 .zip export failed: ${(err && err.message) || err}`, true);
    return;
  }
  if (!res.ok || !data.ok || !data.download_url) {
    if (log) log.textContent = `ERROR: ${data.error || data.message_en || 'MO2 .zip export failed'}`;
    window.showStudioToast?.(`MO2 .zip export failed: ${data.error || data.message_en || 'unknown error'}`, true);
    return;
  }

  // --- 3. Trigger browser download of the produced archive ------------
  const a = document.createElement('a');
  a.href = data.download_url;
  a.download = data.zip_filename || 'export.zip';
  document.body.appendChild(a);
  a.click();
  a.remove();
  if (log) log.textContent = `SUCCESS!\nMO2 .zip: ${data.zip_filename} (${data.size_bytes.toLocaleString('en-US')} bytes)\n${data.download_url}\nIncluded: ${(data.included_files || []).length} file(s)`;
  window.showStudioToast?.(`MO2 .zip exported: ${data.zip_filename} (${data.size_bytes} bytes)`, false);
}
if (typeof window !== "undefined") {
  window.buildDbArchive = buildDbArchive;
  window.runUnifiedPreFlight = runUnifiedPreFlight;
  window.buildMo2Zip = buildMo2Zip;
  window.renderPreflightReport = renderPreflightReport;
  window.renderExportDb0Failure = renderExportDb0Failure;
}

