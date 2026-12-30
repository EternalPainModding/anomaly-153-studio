/**
 * frontend/modules/export_workflow.js
 *
 * Tab 5 (.db0 Export & Spawn Check) workflow — owns the three export
 * actions and their result UI:
 *   runUnifiedPreFlight() -> POST /api/preflight (dry run, no writes)
 *   buildDbArchive()      -> POST /api/export_db0 (backend runs the same
 *                           pre-flight gate and refuses to pack a failing tree)
 *   buildMo2Zip()         -> POST /api/preflight, then
 *                           POST /api/quests/export_mod + browser download
 *
 * Every terminal state rewrites both the log and the summary panel, so a
 * previous PASS can never stay on screen after a failed/blocked action.
 * Inputs are trimmed and an empty mod name is rejected before any network
 * call; the backend would otherwise substitute its default mod identity
 * silently. English (EN) only. No DOM/fetch access at import time.
 */

export function formatPreflightReportLines(data) {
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

export function renderPreflightReport(data) {
  const log = document.getElementById('packResultLog');
  const summary = document.getElementById('preflightSummaryPanel');
  const lines = formatPreflightReportLines(data);
  if (log) log.textContent = lines.join('\n');
  if (summary) {
    const s = (data && data.summary) || {};
    summary.textContent = `${data && data.ok ? 'PASS' : 'BLOCKED'} — ${s.checks_passed || 0}/${s.checks_run || 0} checks, ${s.error_count || 0} error(s)`;
  }
}

export function setPackSummary(text) {
  const summary = document.getElementById('preflightSummaryPanel');
  if (summary) summary.textContent = text;
  return summary;
}

export function setPackLog(text) {
  const log = document.getElementById('packResultLog');
  if (log) log.textContent = text;
  return log;
}

export function renderExportDb0Failure(data, status) {
  const reason = (data && (data.error || data.message_en)) || `HTTP ${status}`;
  const deployOnly = Boolean(data && data.code === 'DEPLOY_COPY_FAILED');
  if (status === 400 && data && (data.checks || data.summary)) {
    renderPreflightReport(data);
    return;
  }
  if (deployOnly) {
    setPackLog(`WARNING: .db0 archive built and verified; deploy copy failed.\n${reason}`);
    setPackSummary('PARTIAL — .db0 built; deploy copy failed');
    return;
  }
  setPackLog(`ERROR: .db0 export failed.\n${reason}`);
  setPackSummary(`BLOCKED — ${reason}`);
}

function readTrim(id, fallback = "") {
  const el = document.getElementById(id);
  if (!el || typeof el.value !== "string") return fallback;
  return el.value.trim();
}

function rejectEmptyModName(modName) {
  if (modName) return null;
  const message = "Enter a mod name before exporting.";
  setPackLog(`ERROR: export aborted.\n${message}`);
  setPackSummary(`BLOCKED — ${message}`);
  window.showStudioToast?.(message, true);
  return message;
}

function rejectEmptyExport(modName, archiveName) {
  if (modName && archiveName) return null;
  const missing = [];
  if (!modName) missing.push("mod name");
  if (!archiveName) missing.push("archive name");
  const message = `Enter a ${missing.join(" and ")} before exporting.`;
  setPackLog(`ERROR: export aborted.\n${message}`);
  setPackSummary(`BLOCKED — ${message}`);
  window.showStudioToast?.(message, true);
  return message;
}

// === TAB 4/5: DB0 PACKER =================================================
export async function buildDbArchive() {
  const modName = readTrim('packModNameInput', 'Anomaly_Studio_Custom_Mod');
  const out = readTrim('packOutputName', 'zzz_anomaly_studio_custom_mod.db0');
  const deployTarget = readTrim('packDeployTarget', 'exports') || 'exports';
  if (rejectEmptyExport(modName, out)) return;

  const log = document.getElementById('packResultLog');
  setPackSummary(`Building .db0 "${out}"...`);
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
      renderExportDb0Failure(data, res.status);
      const fallback = data && data.code === 'DEPLOY_COPY_FAILED'
        ? `.db0 built but deploy copy failed (HTTP ${res.status})`
        : `.db0 export failed (HTTP ${res.status})`;
      window.showStudioToast?.(data.error || data.message_en || fallback, true);
      return;
    }
  } catch (err) {
    const message = (err && err.message) || err;
    setPackLog(`ERROR: .db0 export failed (${message}). Nothing was packed.`);
    setPackSummary(`ERROR — .db0 export could not run: ${message}`);
    window.showStudioToast?.(`.db0 export failed: ${message}`, true);
    return;
  }
  if (log && data.ok) {
    log.textContent = `SUCCESS!\nArchive: ${data.output_db0} (${data.size_bytes.toLocaleString('en-US')} Bytes)\nVerified TOC Entries (${data.verified_toc_count}):\n  - ${(data.verified_files || []).join('\n  - ')}`;
    setPackSummary(`BUILD OK — ${data.output_db0} (${data.size_bytes.toLocaleString('en-US')} B, ${data.verified_toc_count} TOC entries)`);
    window.showStudioToast?.(`.db0 exported and verified: ${data.output_db0} (${data.size_bytes} B)`, false);
  }
}
export function createStub() { return {}; }

// === TAB 5: unified pre-flight check across Quests, Dialogs, Spawns,
// LTX/DLTX overrides, and Assets. POSTs /api/preflight (dry run, no
// writes, no pack) and renders a combined pass/fail report. ===========
export async function runUnifiedPreFlight() {
  const log = document.getElementById('packResultLog');
  const project = window.activeStudioProjectId || 'default';
  const level = window.currentLevel || 'l01_escape';
  setPackSummary(`Checking project "${project}"...`);
  if (log) log.textContent = `Running unified pre-flight check for project "${project}"...`;
  let data;
  try {
    const res = await fetch('/api/preflight', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ project, level }),
    });
    data = await res.json().catch(() => null);
    if (!data) throw new Error(`HTTP ${res.status} (no JSON response)`);
  } catch (err) {
    const message = (err && err.message) || err;
    setPackLog(`ERROR: pre-flight check failed (${message}). Nothing was checked.`);
    setPackSummary(`ERROR — pre-flight check could not run: ${message}`);
    window.showStudioToast?.(`Pre-flight check failed: ${message}`, true);
    return;
  }
  renderPreflightReport(data);
  const s = data.summary || {};
  window.showStudioToast?.(
    `Pre-flight check ${data.ok ? 'passed' : 'found blocker(s)'} (${s.checks_passed || 0}/${s.checks_run || 0} checks)`, !data.ok);
}

/**
 * Build a Mod Organizer 2 / ModDB ready .zip export for the current
 * project. Gated by the unified pre-flight check so no unverified archive
 * is ever produced. POSTs /api/quests/export_mod (build_moddb_addon_zip)
 * which writes a real gamedata/ hierarchy zip (Settings -> mods output
 * path, or exports/) and returns a download URL, then triggers a browser
 * download of that file.
 */
export async function buildMo2Zip() {
  const log = document.getElementById('packResultLog');
  const modName = readTrim('packModNameInput', 'Anomaly_Studio_Custom_Mod');
  const version = readTrim('packMo2Version') || '1.0.0';
  const author = readTrim('packMo2Author') || 'EternalPain / Anomaly Studio 1.5.3';
  const project = window.activeStudioProjectId || 'default';
  const level = window.currentLevel || 'l01_escape';
  if (rejectEmptyModName(modName)) return;

  // --- 1. Unified pre-flight gate (dry run, no writes, no pack) -------
  setPackSummary(`MO2 .zip: running pre-flight for "${project}"...`);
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
    const message = (err && err.message) || err;
    setPackLog(`ERROR: MO2 .zip pre-flight failed (${message}). Nothing was exported.`);
    setPackSummary(`ERROR — MO2 .zip pre-flight could not run: ${message}`);
    window.showStudioToast?.(`MO2 .zip pre-flight failed: ${message}`, true);
    return;
  }
  if (!pre.ok) {
    renderPreflightReport(pre);
    const s = pre.summary || {};
    window.showStudioToast?.(`MO2 .zip blocked: ${s.error_count || 0} pre-flight error(s)`, true);
    return;
  }

  // --- 2. Build the real MO2-ready .zip via /api/quests/export_mod -----
  const zipName = `${modName}_v${version || '1.0.0'}.zip`;
  setPackSummary(`Building MO2 .zip "${zipName}"...`);
  if (log) log.textContent = `Building MO2-ready .zip "${zipName}"...`;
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
    const message = (err && err.message) || err;
    setPackLog(`ERROR: MO2 .zip export failed (${message}). Nothing was exported.`);
    setPackSummary(`ERROR — MO2 .zip export could not run: ${message}`);
    window.showStudioToast?.(`MO2 .zip export failed: ${message}`, true);
    return;
  }
  if (!res.ok || !data.ok || !data.download_url) {
    const reason = (data && (data.error || data.message_en)) || 'MO2 .zip export failed';
    setPackLog(`ERROR: ${reason}`);
    setPackSummary(`BLOCKED — MO2 .zip export failed: ${reason}`);
    window.showStudioToast?.(`MO2 .zip export failed: ${reason}`, true);
    return;
  }

  // --- 3. Trigger browser download of the produced archive --------------
  const a = document.createElement('a');
  a.href = data.download_url;
  a.download = data.zip_filename || 'export.zip';
  document.body.appendChild(a);
  a.click();
  a.remove();
  if (log) log.textContent = `SUCCESS!\nMO2 .zip: ${data.zip_filename} (${data.size_bytes.toLocaleString('en-US')} bytes)\n${data.download_url}\nIncluded: ${(data.included_files || []).length} file(s)`;
  setPackSummary(`BUILD OK — ${data.zip_filename} (${data.size_bytes.toLocaleString('en-US')} B, ${(data.included_files || []).length} files)`);
  window.showStudioToast?.(`MO2 .zip exported: ${data.zip_filename} (${data.size_bytes} bytes)`, false);
}

if (typeof window !== "undefined") {
  window.buildDbArchive = buildDbArchive;
  window.runUnifiedPreFlight = runUnifiedPreFlight;
  window.buildMo2Zip = buildMo2Zip;
  window.renderPreflightReport = renderPreflightReport;
  window.renderExportDb0Failure = renderExportDb0Failure;
}