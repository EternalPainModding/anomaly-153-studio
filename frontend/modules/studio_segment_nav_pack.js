/**
 * Anomaly 1.5.3 Studio — Segment Nav Pack Tab MO2 Card
 *
 * Extracted from `frontend/studio_segment_nav.js` (whole-file M2.3 split).
 *
 * Owns `ensurePackTabMo2Card()` which mounts the "Mod Organizer 2 (.zip)
 * Export & Pre-Flight Validator" card into `#tab-pack`, wiring the
 * Pre-Flight Check button to `triggerXrayPreFlightTypecheck` and the Export
 * MO2 Mod Package button to the existing export button click.
 *
 * English (EN) only. Loads headless under Node (no DOM access at import time).
 */

import { triggerXrayPreFlightTypecheck } from "./studio_segment_nav_typecheck.js";
import { triggerQuestItemCloner } from "./studio_segment_nav_cloner.js";

export function ensurePackTabMo2Card() {
  const packTab = document.getElementById('tab-pack');
  if (!packTab || document.getElementById('mo2ExportTypecheckCard')) return;
  const body = packTab.querySelector('.inspector-body') || packTab;
  const card = document.createElement('div');
  card.id = 'mo2ExportTypecheckCard';
  card.className = 'stat-card';
  card.style.cssText = 'padding:18px; border:1px solid rgba(16,185,129,0.45); background:rgba(15,23,42,0.92); margin-bottom:16px;';
  card.innerHTML = `
    <h2 style="color:#a9b287; margin-bottom:8px;">Mod Organizer 2 (.zip) Export & Pre-Flight Validator</h2>
    <p style="color:var(--text-muted); margin-bottom:12px; font-size:13px;">
      Validates your mod package prior to export against Anomaly 1.5.3 (64-bit Monolith Engine) rules (encoding, LVID/GVID graph consistency, XML includes, OGF paths, and Lua syntax) and packages a ready-to-install archive for <b>Mod Organizer 2 (MO2)</b> or standalone Anomaly 1.5.3.
    </p>
    <div style="display:flex; flex-wrap:wrap; gap:10px; align-items:center;">
      <button type="button" class="btn btn-primary" id="btnPackTabRunTypecheck" style="background:#51583b; border-color:#7d8a5f; padding:8px 14px; font-weight:700;">
        Run Pre-Flight Check
      </button>
      <button type="button" class="btn btn-primary" id="btnPackTabExportMo2Zip" style="background:#174b50; border-color:#8ab8b8; padding:8px 14px; font-weight:700;">
        Export MO2 Mod Package (.zip)
      </button>

    </div>
  `;
  body.insertBefore(card, body.firstChild);
  document.getElementById('btnPackTabRunTypecheck')?.addEventListener('click', triggerXrayPreFlightTypecheck);
  document.getElementById('btnPackTabItemCloner')?.addEventListener('click', triggerQuestItemCloner);
  document.getElementById('btnPackTabExportMo2Zip')?.addEventListener('click', () => {
    const exportBtn = document.getElementById('btnExportModZip');
    if (exportBtn) exportBtn.click();
  });
}
