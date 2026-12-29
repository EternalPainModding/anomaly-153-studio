/**
 * Anomaly Studio v0.10 alpha UI wiring (extracted from
 * frontend/studio_v010_alpha.js in R1 -- endless-v02-014-refactor).
 *
 * Owns the shared EN lookup helper, the header/tab-order setup and the
 * label refresh.  The classic shell keeps only thin call-time delegates;
 * this ES module is loaded before the shell and publishes its functions on
 * window.* at load time.  Behaviour is unchanged.
 */

  // UI dictionary (tab labels, buttons, console, placement bar) is shared
  // with frontend/modules/i18n.js (I18N_V010, EN/RU) and read at runtime via
  // window.I18N_V010 -- this file no longer carries its own dictionary copy.
  function tr(key) {
    const v010 = window.I18N_V010 || {};
    const dict = v010[window.currentLang] || v010.en || {};
    if (Object.prototype.hasOwnProperty.call(dict, key)) {
      return String(dict[key]);
    }
    if (v010.en && Object.prototype.hasOwnProperty.call(v010.en, key)) {
      return String(v010.en[key]);
    }
    return key;
  }

  // -------------------------------------------------------------------------
  // 3. TAB ORDER: MAKE QUEST BUILDER TAB #1 & 3D WORLD TAB #2 + HEADER BAR
  // -------------------------------------------------------------------------
  function setupTopControlsAndTabOrder() {
    // Reorder Core Tabs so Story/Dialog/Quest Builder is #1 and 3D Map is #2
    const tabsBar = document.querySelector(".nav-tabs");
    window.studioSegmentNav?.applyV010NavTabLabels?.();
    window.studioSegmentNav?.syncCanonicalTabStrip?.(false);

    // Inject v0.2.0-alpha action cluster into header-right
    const hdrRight = document.querySelector(".header-right");
    if (hdrRight && !document.getElementById("v010TopBarCluster")) {
      const cluster = document.createElement("div");
      cluster.id = "v010TopBarCluster";
      cluster.style.cssText = "display:flex;align-items:center;gap:6px;flex-wrap:wrap;";
      cluster.innerHTML = `
        <span id="v010TechDemoBadge" title="v0.2.0-alpha — For testing and evaluation. Always back up your gamedata/MO2 profile." style="font-size:10.5px;color:#d6a055;background:#4a3a20;padding:3px 7px;border-radius:2px;border:1px solid #d6a055;font-weight:700;letter-spacing:0.3px;">STUDIO v0.2.0-alpha</span>
        <button type="button" id="v010AutosaveBadge" title="Meta-Autosave: saves only active level + campaign metadata every 15s (not spawns/quests). Click to toggle." style="cursor:pointer;font-size:11px;color:#a9b287;background:#3e4630;padding:4px 8px;border-radius:2px;border:1px solid #51583b;font-weight:600;">${tr("autosave_ready")}</button>
        <button class="btn" id="btnV010Undo" title="Undo (Ctrl+Z)" style="padding:4px 8px;font-size:11px;">${tr("btn_undo")}</button>
        <button class="btn" id="btnV010Redo" title="Redo (Ctrl+Y)" style="padding:4px 8px;font-size:11px;">${tr("btn_redo")}</button>
        <button class="btn" id="btnV010ProjectMgr" title="Godot-Style Project Manager (project.anomaly) & In-Game Lua Spawn Script Generator" style="background:#174b50;border-color:#8ab8b8;color:#a9c8c4;padding:4px 10px;font-size:11px;font-weight:700;">${tr("btn_project")}</button>
        <button class="btn primary" id="btnV010ExportDb0" style="background:#7d8a5f;border-color:#51583b;color:#2e3527;padding:4px 10px;font-size:11px;font-weight:700;">${tr("btn_export_db0")}</button>
        <button class="btn" id="btnV010Settings" style="padding:4px 10px;font-size:11px;border-color:#c58a3a;color:#d6a055;">${tr("btn_settings")}</button>
      `;
      hdrRight.insertBefore(cluster, hdrRight.firstChild);

      document.getElementById("v010AutosaveBadge")?.addEventListener("click", () => window.toggleStudioAutosave());
      window.syncAutosaveBadgeUI?.();
      document.getElementById("btnV010Undo")?.addEventListener("click", () => window.triggerStudioUndo());
      document.getElementById("btnV010Redo")?.addEventListener("click", () => window.triggerStudioRedo());
      document.getElementById("btnV010ProjectMgr")?.addEventListener("click", () => window.openProjectManagerModal());
      document.getElementById("btnV010ExportDb0")?.addEventListener("click", () => window.openExportDb0Modal());
      window.refreshActiveProjectBadge?.();
      document.getElementById("btnV010Settings")?.addEventListener("click", () => window.openStudioSettingsModal());
    }

    // Ensure #langSelect is English-only
    const langSel = document.getElementById("langSelect");
    if (langSel) {
      langSel.innerHTML = `
        <option value="en" selected>EN (English)</option>
      `;
      langSel.addEventListener("change", (e) => {
        window.currentLang = "en";
        window.studioStorageSet("anomaly_studio_lang", "en"); // Paket AQ
        // Paket AM: was silent -- the UI switched language but
        // the backend kept the old one, so the next start (or a
        // settings save) silently reverted it.
        window.studioFetchJson("/api/settings", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ language: "en" }),
        }).catch((err) => {
          window.showStudioToast?.(
            `Language switched in this tab, but saving it failed (${err.message || err}) -- it may revert on restart.`,
            true);
        });
        refreshV010Labels();
        
        window.renderConsoleLogs?.();
      });
    }
  }

  function refreshV010Labels() {
    const mapIds = {
      btnV010Undo: "btn_undo",
      btnV010Redo: "btn_redo",
      btnV010ExportDb0: "btn_export_db0",
      btnV010Settings: "btn_settings",
      studioConsoleTitleText: "console_title",
    };
    Object.entries(mapIds).forEach(([id, k]) => {
      const el = document.getElementById(id);
      if (el) el.textContent = tr(k);
    });
    const btnQuests = document.getElementById("tabBtnQuests") || document.querySelector('.nav-btn[data-tab="quests"]');
    const btnMap = document.querySelector('.nav-btn[onclick*="map"], .nav-btn[data-tab="map"]');
    const btnPack = document.querySelector('.nav-btn[onclick*="pack"], .nav-btn[data-tab="pack"]');
    const btnHowto = document.getElementById("tabBtnHowto") || document.querySelector('.nav-btn[data-tab="howto"]');
    if (btnQuests) btnQuests.textContent = tr("tab_quests");
    if (btnMap) btnMap.textContent = tr("tab_map");
    if (btnPack) btnPack.textContent = tr("tab_pack");
    if (btnHowto) btnHowto.textContent = tr("tab_howto");
  }

window.setupTopControlsAndTabOrder = setupTopControlsAndTabOrder;
window.refreshV010Labels = refreshV010Labels;
window.studioV010Tr = tr;
