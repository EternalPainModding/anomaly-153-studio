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
async function runUnifiedPreFlight() {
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
if (typeof window !== "undefined") {
  window.buildDbArchive = buildDbArchive;
  window.runUnifiedPreFlight = runUnifiedPreFlight;
}

