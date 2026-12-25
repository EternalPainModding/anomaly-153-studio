/**
 * frontend/modules/db0_packer_tab.js  (M2.3 slice 28)
 * Tab 4: pack-tab .db0 builder UI
 */
"use strict";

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
  } catch (err) {
    // Paket AM: was an unhandled rejection leaving "Compiling &
    // packing..." standing forever -- reads as still working.
    if (log) log.textContent = `ERROR: .db0 export failed (${(err && err.message) || err}). Nothing was packed.`;
    window.showStudioToast?.(`.db0 export failed: ${(err && err.message) || err}`, true);
    return;
  }
  if (log) {
    log.textContent = data.ok
      ? `SUCCESS!\nArchive: ${data.output_db0} (${data.size_bytes.toLocaleString('en-US')} Bytes)\nVerified TOC Entries (${data.verified_toc_count}):\n  - ${(data.verified_files || []).join('\n  - ')}`
      : `ERROR: ${data.error || data.message_en || 'Failed to build .db0'}`;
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
  const s = data.summary || {};
  const lines = [
    `Unified pre-flight check: ${data.ok ? 'ALL CHECKS PASSED' : 'BLOCKER(S) FOUND'}`,
    `Checks: ${s.checks_passed || 0}/${s.checks_run || 0} passed`,
    `Errors: ${s.error_count || 0}  Warnings: ${s.warn_count || 0}`,
    '',
  ];
  for (const c of (data.checks || [])) {
    lines.push(`[${c.domain}] ${c.ok ? 'OK' : 'FAILED'} (${c.error_count || 0} errors, ${c.warn_count || 0} warnings)`);
    for (const e of (c.errors || []).slice(0, 5)) {
      lines.push(`  ! ${e.code || 'error'}: ${e.message_en || e.message || ''}`);
    }
    for (const w of (c.warnings || []).slice(0, 5)) {
      lines.push(`  - ${w.code || 'warn'}: ${w.message_en || w.message || ''}`);
    }
  }
  if (log) log.textContent = lines.join('\n');
  window.showStudioToast?.(
    `Pre-flight check ${data.ok ? 'passed' : 'found blocker(s)'} (${s.checks_passed || 0}/${s.checks_run || 0} checks)`, !data.ok);
}

/**
 * M3.5: Build a Mod Organizer 2 / ModDB ready .zip export for the current
 * project. Gated by the unified pre-flight check so no unverified archive
 * is ever produced. POSTs /api/quests/export_mod (build_moddb_addon_zip)
 * which writes a real gamedata/ hierarchy zip under exports/ and returns a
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
    const s = pre.summary || {};
    if (log) log.textContent = `MO2 .zip export BLOCKED by pre-flight: ${s.error_count || 0} error(s), ${s.warn_count || 0} warning(s). Fix blockers first.`;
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
}

