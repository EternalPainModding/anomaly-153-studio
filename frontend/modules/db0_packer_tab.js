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
if (typeof window !== "undefined") {
  window.buildDbArchive = buildDbArchive;
}

