"use strict";

/**
 * frontend/modules/pie_engine.js (M2.3: Play-in-Editor engine launch)
 *
 * Mode B: 1-click native X-Ray / Anomaly engine launch (POST
 * /api/play_in_engine) supporting MO2 USVFS and direct vanilla binary
 * launch, with honest teleport-hook / sync-failure reporting.
 * Extracted verbatim from frontend/studio_play_mode.js.
 *
 * Plain ES module: imports `tempDir` (pie_cform) and accesses
 * `window.studioPlayMode`, `mapCamera`, `currentLevel`, `document`,
 * `fetch`, `escapeHtml`, `window.studioStorageGet/Set`,
 * `window.showStudioToast`, `window.studioBackendError` at call time.
 * Runs headless under Node.
 */

import { tempDir } from "./pie_cform.js";

// Mode B: Trigger POST /api/play_in_engine (Supports MO2 USVFS & Direct Vanilla launch)
export async function triggerPlayInEngine(launchNow = false, explicitMode = null) {
  if (!mapCamera) return;
  const lvl = typeof currentLevel !== "undefined" ? currentLevel : "l01_escape";
  const addonSel = document.getElementById("addonSelector");
  const addon = addonSel ? addonSel.value : "anomaly153";

  // Convert Three.js camera/foot coordinates (Z inverted) back to X-Ray world coordinates (X, Y, -Z)
  const rawPos = window.studioPlayMode.active ? window.studioPlayMode.footPos : mapCamera.position;
  const pos = [
    Number(rawPos.x.toFixed(3)),
    Number(rawPos.y.toFixed(3)),
    Number((-rawPos.z).toFixed(3))
  ];

  mapCamera.getWorldDirection(tempDir);
  const dir = [Number(tempDir.x.toFixed(3)), Number(tempDir.y.toFixed(3)), Number((-tempDir.z).toFixed(3))];

  const modeEl = document.getElementById("pieLaunchModeSelect");
  const profEl = document.getElementById("pieMo2ProfileSelect");
  const pathEl = document.getElementById("pieMo2PathInput");
  const launchMode = explicitMode || (modeEl ? modeEl.value : (window.studioStorageGet("studio_pie_launch_mode", "mo2") || "mo2"));
  const mo2Profile = profEl ? profEl.value : (window.studioStorageGet("studio_pie_mo2_profile", "Default") || "Default");
  const mo2Path = pathEl ? pathEl.value : (window.studioStorageGet("studio_pie_mo2_path", "") || "");

  try {
    const res = await fetch("/api/play_in_engine", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        level: lvl,
        position: pos,
        direction: dir,
        addon: addon,
        launch_mode: launchMode,
        mo2_profile: mo2Profile,
        mo2_path: mo2Path,
        launch: !!launchNow
      })
    });
    const data = await res.json().catch(() => null);
    if (!res.ok || !data || data.ok === false) {
      const msg = window.studioBackendError ? window.studioBackendError(data, res.status) : ("HTTP " + res.status);
      window.showStudioToast?.("Play-in-Engine failed: " + msg, true);
      const metaErr = document.getElementById("pieModalMeta");
      if (metaErr) metaErr.textContent = "Launch failed: " + msg;
      const modalErr = document.getElementById("pieEngineModal");
      if (modalErr) modalErr.classList.add("open");
      return data;
    }

    const modal = document.getElementById("pieEngineModal");
    if (modal) {
      if (modeEl && data.launch_mode) modeEl.value = data.launch_mode;
      if (pathEl && data.mo2_dir && !pathEl.value) pathEl.value = data.mo2_dir;
      if (profEl && Array.isArray(data.mo2_profiles) && data.mo2_profiles.length) {
        const curP = data.mo2_profile || "Default";
        profEl.innerHTML = data.mo2_profiles.map(p => `<option value="${escapeHtml(p)}" ${p === curP ? "selected" : ""}>${escapeHtml(p)}</option>`).join("");
      }
      const badgeEl = document.getElementById("pieMo2StatusBadge");
      if (badgeEl) {
        badgeEl.textContent = data.mo2_available ? "MO2 detected " : "Check path";
        badgeEl.style.color = data.mo2_available ? "#a9b287" : "#c58a3a";
      }
      document.getElementById("pieModalCmdBox").textContent = data.command || "";
      document.getElementById("pieModalLtxBox").textContent = data.script_content || "";
      const metaEl = document.getElementById("pieModalMeta");
      if (metaEl) {
        const modeLabel = data.launch_mode === "mo2"
          ? `Mod Organizer 2 (Profile: ${data.mo2_profile || "Default"}, +ZZZ_Anomaly_Studio_Live_PIE)`
          : `Direct Launch (Vanilla gamedata/)`;
        // Paket AR: a failed MO2 live-mod sync must never read as
        // "synchronized" (the backend now reports mo2_sync_error and
        // refuses to launch into a stale teleport hook).
        const mo2SyncFailed = data.launch_mode === "mo2" && data.mo2_sync_error;
        metaEl.textContent = data.launched
          ? `Launched via ${modeLabel} (PID ${data.pid}) — Level: ${data.level} | Pos: [${pos.join(", ")}] | AI-Node: #${data.level_vertex_id ?? "—"}`
          : (launchNow && data.launch_error)
          ? `Launch failed: ${data.launch_error} — Level: ${data.level}`
          : mo2SyncFailed
          ? `MO2 live-mod sync failed: ${data.mo2_sync_error} — teleport hook NOT synchronized for ${modeLabel}, Level: ${data.level}`
          : ` Teleport hook synchronized for ${modeLabel} — Level: ${data.level} | Pos: [${pos.join(", ")}] | AI-Node: #${data.level_vertex_id ?? "—"}`;
        if (launchNow && data.launch_error && !data.launched) {
          window.showStudioToast?.("Engine launch failed: " + data.launch_error, true);
        } else if (mo2SyncFailed) {
          window.showStudioToast?.("MO2 live-mod sync failed: " + data.mo2_sync_error, true);
        }
      }
      modal.classList.add("open");
    }
    return data;
  } catch (err) {
    console.error("Error calling /api/play_in_engine:", err);
    window.showStudioToast?.("Play-in-Engine failed: " + (err.message || err), true);
    return null;
  }
}
