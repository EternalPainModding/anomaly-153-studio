/**
 * Anomaly Studio v0.1.1-alpha — Must-Ship Core Extension (Strictly EN + RU, 0% DE)
 * =================================================================================
 * Author / Credits: EternalPain
 *
 * Implements:
 * 1. Tab Order: Tab #1 = Story, Dialog & Quest Builder (`quests`), Tab #2 = 3D World & Eden Placement (`map`)
 * 2. Resizable Quest/Dialog Right Inspector (`280px..780px` drag splitter + resizable textareas)
 * 3. Client-side & Server-side Hierarchical DAG Auto-Layout (`window.applyStudioHierarchicalDagLayout`)
 * 4. Persistent Collapsible/Resizable Bottom Console / Log Panel (`All`, `Info`, `Warn`, `Error`, `Spawn & Load`)
 * 5. Spawn & Load Check (`Query -> Console`) button & live log streaming
 * 6. Anomaly & MO2 Path Settings Modal (`/api/settings`) + `.db0` Export Modal (`/api/export_db0`)
 * 7. Undo / Redo (`Ctrl+Z` / `Ctrl+Y`) + Autosave (`/api/autosave` every 15s + localStorage backup)
 * 8. Basic 3D Placement (`Place`, `Select`, `Move`, `Rotate/Scale`, `Delete`, `Grid/Terrain Snap`) wired to `/api/placement/action`
 * 9. Full EN + RU Localization (removes all remaining German strings from DOM)
 */
(function () {
  "use strict";

  // MAX_OGF_UPLOAD_BYTES: frontend/modules/placement_3d_workspace.js

  // The console / log panel now lives in frontend/modules/console_panel.js
  // (a deferred ES module, loaded after this classic script). v010 keeps only
  // call-time delegates so internal call sites and regression tests that
  // extract v010 function bodies keep working -- zero dead inline copies,
  // single implementation in console_panel.js. window.* is read at call
  // time (not at IIFE load time) precisely because the module loads later.
  const pollConsoleLogs = async () => window.pollConsoleLogs?.();

  window.currentLang = window.studioStorageGet("anomaly_studio_lang", "en") || "en"; // Paket AQ
  if (window.currentLang !== "en" && window.currentLang !== "ru") {
    window.currentLang = "en";
  }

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
  // 1. HIERARCHICAL DAG AUTO-LAYOUT (Client-side for Auto-Layout button)
  // -------------------------------------------------------------------------
  window.applyStudioHierarchicalDagLayout = function (nodes, edges) {
    if (!Array.isArray(nodes) || !nodes.length) return nodes;
    // graph_layout.js is always loaded before this module, so
    // computeHierarchicalGraphLayout is guaranteed present; the old inline
    // fallback (a smaller duplicate tree layout) is removed -- zero dead
    // sidecar copies, single source of truth in frontend/modules/graph_layout.js.
    window.computeHierarchicalGraphLayout(nodes, edges, "tree");
    return nodes;
  };

  // -------------------------------------------------------------------------
  // 2. RESIZABLE QUEST/DIALOG RIGHT INSPECTOR (280px..780px drag handle)
  // -------------------------------------------------------------------------
  function setupResizableQuestInspector() {
    // Delegated to frontend/modules/quest_inspector.js (M2.3 slice 20):
    // the module owns the splitter DOM, drag geometry and the persisted
    // inspector width; this file only triggers init at call time — zero
    // dead inline copy, single implementation in the module.
    window.studioQuestInspector?.init();
  }

  // -------------------------------------------------------------------------
  // 3. TAB ORDER: MAKE QUEST BUILDER TAB #1 & 3D WORLD TAB #2 + HEADER BAR
  // -------------------------------------------------------------------------
  function setupTopControlsAndTabOrder() {
    // Reorder Core Tabs so Story/Dialog/Quest Builder is #1 and 3D Map is #2
    const tabsBar = document.querySelector(".nav-tabs");
    const btnQuests = document.getElementById("tabBtnQuests") || document.querySelector('.nav-btn[data-tab="quests"]');
    const btnMap = document.querySelector('.nav-btn[onclick*="map"], .nav-btn[data-tab="map"]');
    const btnOgf = document.querySelector('.nav-btn[onclick*="ogf"], .nav-btn[data-tab="ogf"]');
    const btnPack = document.querySelector('.nav-btn[onclick*="pack"], .nav-btn[data-tab="pack"]');
    const btnHowto = document.getElementById("tabBtnHowto") || document.querySelector('.nav-btn[data-tab="howto"]');

    if (tabsBar && btnQuests && btnMap) {
      btnQuests.textContent = tr("tab_quests");
      btnMap.textContent = tr("tab_map");
      if (btnOgf) {
        btnOgf.textContent = tr("tab_ogf");
        btnOgf.dataset.segment = "core";
        btnOgf.style.display = "inline-flex";
      }
      if (btnPack) btnPack.textContent = tr("tab_pack");
      if (btnHowto) btnHowto.textContent = tr("tab_howto");
      tabsBar.insertBefore(btnQuests, btnMap);
      if (btnOgf && btnPack) tabsBar.insertBefore(btnOgf, btnPack);
    }

    // Hide experimental segment switch buttons in v0.1.1-alpha release view to keep focus 100% on Must-Ship
    document.querySelectorAll('.segment-switch-btn[data-segment="lab"], .segment-switch-btn[data-segment="all"]').forEach((b) => {
      b.style.display = "none";
    });
    document.querySelectorAll('.nav-btn[data-segment="lab"]').forEach((b) => {
      if (b.dataset.tab !== "ogf") b.style.display = "none";
    });

    // Inject v0.1.1-alpha action cluster into header-right
    const hdrRight = document.querySelector(".header-right");
    if (hdrRight && !document.getElementById("v010TopBarCluster")) {
      const cluster = document.createElement("div");
      cluster.id = "v010TopBarCluster";
      cluster.style.cssText = "display:flex;align-items:center;gap:6px;flex-wrap:wrap;";
      cluster.innerHTML = `
        <span id="v010TechDemoBadge" title="Early Alpha / Technical Preview (v0.1.1-alpha) — For testing and evaluation. Always back up your gamedata/MO2 profile." style="font-size:10.5px;color:#d6a055;background:#4a3a20;padding:3px 7px;border-radius:4px;border:1px solid #d6a055;font-weight:700;letter-spacing:0.3px;">ALPHA TECH DEMO v0.1.1</span>
        <button type="button" id="v010AutosaveBadge" title="Meta-Autosave: saves only active level + campaign metadata every 15s (not spawns/quests). Click to toggle." style="cursor:pointer;font-size:11px;color:#a9b287;background:#3e4630;padding:4px 8px;border-radius:4px;border:1px solid #51583b;font-weight:600;">${tr("autosave_ready")}</button>
        <button class="btn" id="btnV010Undo" title="Undo (Ctrl+Z)" style="padding:4px 8px;font-size:11px;">${tr("btn_undo")}</button>
        <button class="btn" id="btnV010Redo" title="Redo (Ctrl+Y)" style="padding:4px 8px;font-size:11px;">${tr("btn_redo")}</button>
        <button class="btn primary" id="btnV010SpawnCheck" style="background:#174b50;border-color:#8ab8b8;color:#f0eee6;padding:4px 10px;font-size:11px;font-weight:700;">${tr("btn_spawn_check")}</button>
        <button class="btn" id="btnV010ProjectMgr" title="Godot-Style Project Manager (project.anomaly) & In-Game Lua Spawn Script Generator" style="background:#174b50;border-color:#8ab8b8;color:#a9c8c4;padding:4px 10px;font-size:11px;font-weight:700;">${tr("btn_project")}</button>
        <button class="btn primary" id="btnV010ExportDb0" style="background:#7d8a5f;border-color:#51583b;color:#2e3527;padding:4px 10px;font-size:11px;font-weight:700;">${tr("btn_export_db0")}</button>
        <button class="btn" id="btnV010Settings" style="padding:4px 10px;font-size:11px;border-color:#c58a3a;color:#d6a055;">${tr("btn_settings")}</button>
      `;
      hdrRight.insertBefore(cluster, hdrRight.firstChild);

      document.getElementById("v010AutosaveBadge")?.addEventListener("click", () => window.toggleStudioAutosave());
      window.syncAutosaveBadgeUI?.();
      document.getElementById("btnV010Undo")?.addEventListener("click", () => window.triggerStudioUndo());
      document.getElementById("btnV010Redo")?.addEventListener("click", () => window.triggerStudioRedo());
      document.getElementById("btnV010SpawnCheck")?.addEventListener("click", () => window.runStudioSpawnLoadCheck());
      document.getElementById("btnV010ProjectMgr")?.addEventListener("click", () => window.openProjectManagerModal());
      document.getElementById("btnV010ExportDb0")?.addEventListener("click", () => window.openExportDb0Modal());
      window.refreshActiveProjectBadge?.();
      document.getElementById("btnV010Settings")?.addEventListener("click", () => window.openStudioSettingsModal());
    }

    // Ensure #langSelect has strictly EN and RU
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
          body: JSON.stringify({ language: newLang }),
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
      btnV010SpawnCheck: "btn_spawn_check",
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

  // -------------------------------------------------------------------------
  // 4. PERSISTENT COLLAPSIBLE / RESIZABLE BOTTOM CONSOLE & LOG PANEL
  //    Delegated to frontend/modules/console_panel.js (single implementation,
  //    zero dead inline copy). window.* names are set by that module.
  // -------------------------------------------------------------------------

  // postPlacementAction: frontend/modules/placement_3d_workspace.js (slice 27).

  window.computePlacementSnapPoint = function (point) {
    const pt = point && point.clone ? point.clone() : {
      x: Number(point.x) || 0,
      y: Number(point.y) || 0,
      z: Number(point.z) || 0,
    };
    const snapChecked = document.getElementById("chkGridSnap3D")?.checked;
    const snapSelectVal = parseFloat(document.getElementById("gridSnapSelect")?.value || "0");
    const snapStep = snapSelectVal > 0 ? snapSelectVal : (snapChecked ? 0.5 : 0);
    let x = snapStep > 0 ? Math.round(pt.x / snapStep) * snapStep : pt.x;
    let z = snapStep > 0 ? Math.round(pt.z / snapStep) * snapStep : pt.z;
    let y = pt.y;
    const cformSnap = document.getElementById("chkCformSnap3D")?.checked !== false;
    if (cformSnap && typeof window.raycastGroundAt === "function") {
      const gHit = window.raycastGroundAt(x, y, z);
      if (gHit && gHit.point) y = gHit.point.y;
    }
    return {
      x: Number(x.toFixed(3)),
      y: Number(y.toFixed(3)),
      z: Number(z.toFixed(3)),
    };
  };

  // -------------------------------------------------------------------------
  // 4. PERSISTENT COLLAPSIBLE / RESIZABLE BOTTOM CONSOLE & LOG PANEL
  //    (continued) -- injectConsolePanel, renderConsoleLogs, pollConsoleLogs,
  //    appendConsoleLog and the log-polling loop all live in
  //    frontend/modules/console_panel.js now; this file keeps only the
  //    placement helpers below and calls the module's window.* names.
  // -------------------------------------------------------------------------

  // -------------------------------------------------------------------------
  // 5. SPAWN & LOAD CHECK (Query -> Console)
  //    Delegated to frontend/modules/spawn_load_check.js (M2.3 slice 21):
  //    the module owns the /api/spawn_load_check fetch, the PASS/WARN/FAIL
  //    toast, the console-panel reveal, and the pack-tab result log; v010
  //    keeps only the thin call-time delegate -- zero dead inline copy,
  //    single implementation in the module.
  // -------------------------------------------------------------------------
  window.runStudioSpawnLoadCheck = async function () {
    await window.studioSpawnLoadCheck?.run();
  };

  // -------------------------------------------------------------------------
  // 6. ANOMALY & MO2 PATH SETTINGS MODAL + .DB0 EXPORT MODAL
  // -------------------------------------------------------------------------
  // The cross-platform folder picker now lives entirely in
  // frontend/modules/dir_picker.js; this is a thin call-time delegate
  // (the deferred module loads after this classic script).
  window.openCrossPlatformDirPicker = async function (targetInputId, titleText) {
    const p = window.studioDirPicker;
    if (!p) return;
    await p.open(targetInputId, titleText);
  };

  // -------------------------------------------------------------------------
  // 6. ANOMALY & MO2 PATH SETTINGS MODAL + .DB0 EXPORT MODAL
  // -------------------------------------------------------------------------
  // The settings modal now lives entirely in frontend/modules/settings_modal.js
  // (a deferred ES module, loaded before this classic script). v010 builds the
  // configured instance lazily on first open and keeps window.openStudioSettingsModal
  // as a thin call-time delegate -- zero dead inline copy, single source of
  // truth in settings_modal.js.
  window.openStudioSettingsModal = async function (isFirstRunPrompt = false) {
    if (!window.studioSettingsModal && typeof window.createStudioSettingsModal === "function") {
      window.studioSettingsModal = window.createStudioSettingsModal({
        document,
        fetch: window.fetch,
        studioBackendError: window.studioBackendError,
        showToast: window.showStudioToast,
        pollConsoleLogs: () => window.pollConsoleLogs?.(),
        refreshActiveProjectBadge: () => window.refreshActiveProjectBadge?.(),
        openCrossPlatformDirPicker: (targetId, title) =>
          window.openCrossPlatformDirPicker?.(targetId, title),
        setShowExperimentalLabs: (checked) =>
          window.setShowExperimentalLabs?.(Boolean(checked)),
        getStorage: (key, def) => window.studioStorageGet?.(key, def),
        getLang: () => window.currentLang,
        escapeHtml: window.escapeHtml,
      });
    }
    await window.studioSettingsModal?.open(isFirstRunPrompt);
  };

  window.activeStudioProjectId = "default";
  window.activeStudioProjectGeneration = null;

  window.refreshActiveProjectBadge = async function () {
    try {
      const r = await fetch("/api/projects");
      const data = await r.json().catch(() => null);
      if (!r.ok || !data || !data.ok) {
        // Paket AM: was silent -- the badge kept naming the
        // previous project as if it were confirmed current.
        const btn = document.getElementById("btnV010ProjectMgr");
        if (btn) {
          btn.textContent = "Project: ?"
            + " (backend error)";
          btn.title = "Active project could not be loaded ("
            + window.studioBackendError(data, r.status)
            + "). The previous project name is not shown because it may be stale.";
        }
        return;
      }
      if (data && data.ok) {
        if (typeof window.applyActiveProjectSnapshot === "function") {
          window.applyActiveProjectSnapshot(data);
        } else {
          window.activeStudioProjectId = data.active_project || "default";
          if (Number.isInteger(data.project_generation)) {
            window.activeStudioProjectGeneration = data.project_generation;
          }
        }
        const btn = document.getElementById("btnV010ProjectMgr");
        const count = data.active_summary?.stats?.placed_objects_count ?? 0;
        if (btn) {
          btn.textContent = "Project: " + window.activeStudioProjectId + ` (${count})`;
          btn.title = "";
        }
      }
    } catch (e) {
      const btn = document.getElementById("btnV010ProjectMgr");
      if (btn) {
        btn.textContent = "Project: ?"
          + " (backend error)";
        btn.title = "Active project could not be loaded ("
          + String((e && e.message) || e)
          + "). The previous project name is not shown because it may be stale.";
      }
    }
  };

  // M2.3 slice 18: window.runLuaPlacerSimulation now lives in
  // frontend/modules/project_actions.js. window.studioProjectActions is the
  // singleton built by that deferred module (loaded before this classic
  // script). This file keeps only a thin call-time delegate so the existing
  // click handler (btnLuaPlacerSim3D) and project_manager.js's callback
  // keep working. Zero dead inline copy -- fetch payload, badge write and
  // toast have a single implementation in project_actions.js.
  window.runLuaPlacerSimulation = async function (projectId) {
    const pa = window.studioProjectActions;
    if (!pa) {
      window.showStudioToast?.("Lua Placer module not loaded", true);
      return { ok: false, error: "project_actions module not loaded" };
    }
    return pa.runLuaPlacerSimulation(projectId);
  };

  window.openProjectManagerModal = async function () {
    // M2.3 slice 15: the Project Workspace Manager modal now lives in
    // frontend/modules/project_manager.js. This monolith keeps only a thin
    // call-time delegate that builds the configured instance and opens it;
    // window.createStudioProjectManager is provided by the deferred module
    // (loaded before this classic script finishes, before any user click).
    // Zero dead inline copy -- the modal DOM, fetch payloads and handlers
    // are a single implementation in project_manager.js. Callbacks are read
    // at call time (arrow closures) so they resolve even for v010 functions
    // defined textually after this delegate (e.g. openExportDb0Modal).
    const mgr = window.createStudioProjectManager({
      doc: document,
      fetchJson: window.studioFetchJson,
      showToast: window.showStudioToast,
      pollConsoleLogs: window.pollConsoleLogs,
      refreshActiveProjectBadge: () => window.refreshActiveProjectBadge(),
      runLuaPlacerSimulation: (pid) => window.runLuaPlacerSimulation(pid),
      openExportDb0Modal: (pid, arch) => window.openExportDb0Modal(pid, arch),
      flushQuestGraphPersistence: () => window.flushQuestGraphPersistence?.(),
      resetQuestGraphForProjectSwitch: () => window.resetQuestGraphForProjectSwitch?.(),
      refreshPlacedObjectsForLevel: (lvl) => window.refreshPlacedObjectsForLevel?.(lvl),
      getCurrentLevel: () => window.currentLevel,
      escapeHtml: window.escapeHtml,
      copyText: window.studioCopyText,
      getLang: () => window.currentLang,
    });
    await mgr.open();
  };

  // M2.3 slice 18: window.openExportDb0Modal now lives in
  // frontend/modules/project_actions.js. window.studioProjectActions is the
  // singleton built by that deferred module (loaded before this classic
  // script). This file keeps only a thin call-time delegate so the export
  // button handler (btnV010ExportDb0) and project_manager.js's callback
  // keep working. Zero dead inline copy -- fetch payload, toast and result
  // handling have a single implementation in project_actions.js.
  window.openExportDb0Modal = async function (customProjId, customArchiveName) {
    const pa = window.studioProjectActions;
    if (!pa) {
      window.showStudioToast?.(".db0 export module not loaded", true);
      return { ok: false, error: "project_actions module not loaded" };
    }
    return pa.openExportDb0Modal(customProjId, customArchiveName);
  };

  // -------------------------------------------------------------------------
  // 7. ONE UNDO / REDO HISTORY (Ctrl+Z / Ctrl+Y) + AUTOSAVE
  // Spawns, quest/dialog graph, static visuals and placed objects all
  // record into window.studioHistory (studio_history.js) in action order.
  // Placed objects keep their state on the backend stack; the history
  // entry below only pops it when its turn comes, exactly once - no
  // tab-based guessing, no double-undo fallback chain.
  // -------------------------------------------------------------------------
  async function backendHistorySteps(direction, entry) {
    const switchEpoch = window.captureProjectSwitchEpoch?.();
    const wanted = Math.max(1, Math.floor(entry.steps || 1));
    let done = 0;
    let last = null;
    for (let i = 0; i < wanted; i += 1) {
      let res;
      try {
        res = await window.studioFetchJson(
          direction === "undo" ? "/api/undo" : "/api/redo",
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({}),
          },
        );
      } catch (err) {
        res = { ok: false, message_en: String(err.message || err) };
      }
      const stale = window.rejectIfStaleProjectResponse?.(switchEpoch, `${direction} step`);
      if (stale) {
        last = stale;
        break;
      }
      if (!res.ok) {
        last = res;
        break;
      }
      done += 1;
      last = res;
      if (res.state) {
        window.placedStudioObjects = (res.state.placed_objects || []).filter(
          (o) => !o.level || o.level === (window.currentLevel || o.level)
        );
        if (res.state.placed_group_state
            && typeof res.state.placed_group_state === "object") {
          window.placedGroupState = res.state.placed_group_state;
        }
        window.selectedStudioObjectIds =
          (window.selectedStudioObjectIds || []).filter((id) =>
            window.placedStudioObjects.some((o) => o.id === id));
      }
    }
    await pollConsoleLogs();
    if (done > 0 && typeof window.renderPlaced3DObjectsOnMap === "function") {
      // B-09/B-10: list + inspector follow undo/redo immediately; a
      // selection that no longer exists must not keep stale values.
      const sel = (window.placedStudioObjects || []).find(
        (o) => o.id === window.selectedStudioObjectId
      );
      if (sel) window.syncInspectorToStudioObject?.(sel);
      else window.selectedStudioObjectId = null;
      window.renderPlaced3DObjectsOnMap();
    }
    if (done === 0) {
      return { ok: false, message: (last && last.message_en) || `Nothing to ${direction}` };
    }
    // Redo/undo of this entry must replay exactly the steps that were
    // actually applied, even if the backend stack ran dry mid-burst.
    entry.steps = done;
    return {
      ok: true,
      partial: done < wanted,
      message: done < wanted ? `Only ${done}/${wanted} placed-object steps could be ${direction === "undo" ? "undone" : "redone"}` : null,
    };
  }

  // Record one already-applied placed-object action. Callers pass the
  // backend step count (1 per placement op) and, for inspector typing, a
  // coalesceKey so a burst becomes a single undo step.
  window.recordPlacedObjectHistory = function (label, opts) {
    if (!window.studioHistory) return false;
    const o = opts || {};
    return window.studioHistory.recordCommand({
      kind: "placed",
      label: label || "Placed object edit",
      steps: o.steps || 1,
      coalesceKey: o.coalesceKey || null,
      coalesceWindowMs: o.coalesceWindowMs,
      undo: (entry) => backendHistorySteps("undo", entry),
      redo: (entry) => backendHistorySteps("redo", entry),
    });
  };

  // After a page reload the backend still holds placed-object undo state.
  // Seed it into the unified history (labels included) instead of keeping
  // a shadow fallback that Ctrl+Z would hit unpredictably. Seeding only
  // happens into an empty history, so it can never reorder fresh edits.
  window.seedPlacedObjectHistory = async function () {
    if (!window.studioHistory || window.studioHistory.state().undoCount > 0) return false;
    try {
      const res = await fetch("/api/undo_state");
      const data = await res.json().catch(() => null);
      if (!res.ok || !data || !data.ok) {
        throw new Error(window.studioBackendError(data, res.status));
      }
      const mk = (cmd) => ({
        kind: "placed",
        label: cmd.action_en || "Placed object edit",
        steps: 1,
        undo: (entry) => backendHistorySteps("undo", entry),
        redo: (entry) => backendHistorySteps("redo", entry),
      });
      return window.studioHistory.seed({
        undo: (data.undo_commands || []).map(mk),
        redo: (data.redo_commands || []).map(mk),
      });
    } catch (e) {
      // Paket AN: was silent -- Ctrl+Z then covered only new edits
      // with no hint that the backend history never seeded.
      window.showStudioToast?.(
        `Undo history could not be loaded (${(e && e.message) || e}) -- `
        + "Ctrl+Z covers new edits only until reload.", true);
      return false;
    }
  };

  async function triggerHistoryDirection(direction) {
    if (!window.studioHistory) return { ok: false, message_en: "History unavailable" };
    const res = direction === "undo" ? await window.studioHistory.undo() : await window.studioHistory.redo();
    if (res.ok) {
      window.showStudioToast?.(
        `${direction === "undo" ? "Undo" : "Redo"}: ${res.label}${res.partial ? ` (${res.message})` : ""}`,
        Boolean(res.partial)
      );
    } else if (res.reason === "busy") {
      // Rapid Ctrl+Z during an async placed-object undo: ignored on
      // purpose, that is what prevents double-undo.
      return { ok: false, message_en: "Undo already in progress" };
    } else if (res.reason === "empty") {
      window.showStudioToast?.(direction === "undo" ? "Nothing to undo" : "Nothing to redo", true);
    } else {
      window.showStudioToast?.(res.message || `Could not ${direction}: ${res.label || ""}`, true);
    }
    return { ok: res.ok, label: res.label, kind: res.kind, message_en: res.message || undefined };
  }

  window.triggerStudioUndo = () => triggerHistoryDirection("undo");
  window.triggerStudioRedo = () => triggerHistoryDirection("redo");

  // Paket AF: history-panel jump. Applies the requested steps through
  // the one history (same path as Ctrl+Z/Y) and reports honestly when
  // a step in between refuses: applied/requested, never fake success.
  window.jumpStudioHistory = async function (direction, steps) {
    if (!window.studioHistory) return { ok: false, message_en: "History unavailable" };
    const res = await window.studioHistory.jump(direction, steps);
    const verb = direction === "undo" ? "Undo" : "Redo";
    if (res.ok) {
      window.showStudioToast?.(
        `${verb}: ${res.applied} step${res.applied === 1 ? "" : "s"} (${res.label || ""})`
      );
    } else if (res.applied > 0) {
      window.showStudioToast?.(
        `${verb} stopped after ${res.applied}/${res.requested} steps` +
          (res.label ? ` at: ${res.label}` : "") +
          (res.message ? ` — ${res.message}` : ""),
        true
      );
    } else if (res.reason === "busy") {
      return { ok: false, message_en: "Undo already in progress" };
    } else {
      window.showStudioToast?.(
        res.message || `Could not ${direction}: ${res.label || "nothing to " + direction}`,
        true
      );
    }
    return res;
  };

  // No local Ctrl+Z/Y handler here: the central handler in index.html calls
  // triggerStudioUndo/Redo tab-independently on the single history.

  // --- Studio autosave UI: frontend/modules/autosave_ui.js (M2.3).
  // Deferred ES modules load after this classic script, so binding must
  // run on DOMContentLoaded (and lazily on first use), not at parse time.
  function ensureStudioAutosaveUIBound() {
    if (window.studioAutosaveUI) {
      return true;
    }
    if (typeof window.createStudioAutosaveUI !== "function") {
      return false;
    }
    window.studioAutosaveUI = window.createStudioAutosaveUI({
      storage: localStorage,
      getBadgeEl: () => document.getElementById("v010AutosaveBadge"),
      getCampaignSelect: () => document.getElementById("qCampaignSelect"),
      getCurrentLevel: () => window.currentLevel,
      isLevelLoading: () => !!window.__levelLoading,
      fetchJson: (url, init) => window.studioFetchJson(url, init)
        .then((data) => ({ ok: true, ...data }))
        .catch((err) => ({ ok: false, error: String(err.message || err) })),
      showToast: (msg, isError) => window.showStudioToast?.(msg, isError),
      t: (key) => tr(key),
      lang: () => window.currentLang,
      intervalMs: 15000,
    });
    window.studioAutosaveEnabled = window.studioAutosaveUI.isEnabled();
    window.studioAutosaveUI.startPeriodic();
    return true;
  }
  function _syncAutosaveEnabled() {
    if (window.studioAutosaveUI) {
      window.studioAutosaveEnabled = window.studioAutosaveUI.isEnabled();
    }
  }
  window.ensureStudioAutosaveUIBound = ensureStudioAutosaveUIBound;
  window.syncAutosaveBadgeUI = function (lastTimeStr, isError) {
    if (!ensureStudioAutosaveUIBound() || !window.studioAutosaveUI) return;
    window.studioAutosaveUI.syncBadgeUI(lastTimeStr, isError);
  };
  window.runStudioAutosaveNow = async function () {
    if (!ensureStudioAutosaveUIBound() || !window.studioAutosaveUI) return false;
    const ok = await window.studioAutosaveUI.runAutosaveNow();
    _syncAutosaveEnabled();
    return ok;
  };
  window.toggleStudioAutosave = function (forceState) {
    if (!ensureStudioAutosaveUIBound() || !window.studioAutosaveUI) return false;
    const next = window.studioAutosaveUI.toggleAutosave(forceState);
    _syncAutosaveEnabled();
    return next;
  };

  // -------------------------------------------------------------------------
  // 8. X-RAY SDK 0.7 3D PLACEMENT PIPELINE (Live 3D OGF Ghost, Real OGF Meshes, Gizmo & Terrain Raycast)
  // -------------------------------------------------------------------------
  // 3D placement: frontend/modules/placement_3d_workspace.js (M2.3 slice 27).
  // window.* hooks are registered by the deferred ES module at load time.

  window.runFullMultiTabBrowserQA = async function runFullMultiTabBrowserQA() {
    const params = new URLSearchParams(window.location.search);
    if (params.get("qa_auto") !== "v010") return;
    const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
    await sleep(250);
    const rep = { ok: true, tabs: {} };
    try {
      window.switchTab("quests");
      await sleep(500);
      const qNodes = document.querySelectorAll("#bpNodesContainer .bp-node").length;
      const inspEl = document.getElementById("qInspector");
      const splitterEl = document.getElementById("questInspResizer");
      const tab1Text = document.getElementById("tab-quests")?.innerText || "";
      rep.tabs.tab1_quests = {
        node_count: qNodes,
        has_resizable_splitter: Boolean(splitterEl),
        inspector_width: inspEl ? Math.round(inspEl.getBoundingClientRect().width) : 0,
        has_german_remnants: /Phrasen|Suche Quest|Klicke/i.test(tab1Text),
      };

      window.switchTab("map");
      await sleep(500);
      if (typeof window.setGizmoMode === "function") window.setGizmoMode("place");
      const placeModeActive = window.editorMode === "place";
      if (typeof window.setGizmoMode === "function") window.setGizmoMode("translate");
      const pRes = await window.placeStudio3DObject({
        x: -146.5,
        y: -19.8,
        z: -145.2,
        section: "quest_case_01",
        mesh: "dynamics\\equipments\\quest\\box_black.ogf",
        category: "item"
      });
      await sleep(450);
      const placed3DCount = window.studioPlacementGroup3D ? window.studioPlacementGroup3D.children.length : 0;
      const gizmoAttached = Boolean(window.transformControl && window.transformControl.object);
      if (pRes && pRes.ok) {
        await window.deleteSelectedStudio3DObject();
      }
      const mapCanvasEl = document.querySelector("#mapCanvas canvas");
      const mapRect = mapCanvasEl ? mapCanvasEl.getBoundingClientRect() : { width: 0, height: 0 };
      const mapParentRect = document.getElementById("mapCanvas")?.getBoundingClientRect() || { width: 0, height: 0 };
      const tab2Text = document.getElementById("tab-map")?.innerText || "";
      rep.tabs.tab2_map = {
        canvas_w: Math.round(mapRect.width),
        canvas_h: Math.round(mapRect.height),
        parent_w: Math.round(mapParentRect.width),
        parent_h: Math.round(mapParentRect.height),
        fills_viewport:
          mapRect.width >= mapParentRect.width - 4 &&
          mapRect.height >= mapParentRect.height - 4 &&
          mapRect.width > 700,
        sdk_place_mode_ok: placeModeActive,
        sdk_placed_3d_ogf_ok: placed3DCount >= 1 && gizmoAttached,
        has_german_remnants: /Spawns im Level|Pfeiltasten|Klick-Auswahl|Achsen:/i.test(tab2Text),
      };

      window.switchTab("ogf");
      if (typeof window.loadOgfModel === "function") {
        await window.loadOgfModel("dynamics/weapons/wpn_ak74/wpn_ak74.ogf");
      }
      await sleep(500);
      const ogfCanvasEl = document.querySelector("#ogfCanvas canvas");
      const ogfRect = ogfCanvasEl ? ogfCanvasEl.getBoundingClientRect() : { width: 0, height: 0 };
      const ogfParentRect = document.getElementById("ogfCanvas")?.getBoundingClientRect() || { width: 0, height: 0 };
      const ogfVerts = document.querySelector("#ogfInspector .val")?.textContent || "0";
      const ogfListCount = document.querySelectorAll("#ogfList .list-item").length;
      const tab3Text = document.getElementById("tab-ogf")?.innerText || "";
      rep.tabs.tab3_ogf = {
        canvas_w: Math.round(ogfRect.width),
        canvas_h: Math.round(ogfRect.height),
        parent_w: Math.round(ogfParentRect.width),
        parent_h: Math.round(ogfParentRect.height),
        fills_viewport:
          ogfRect.width >= ogfParentRect.width - 4 &&
          ogfRect.height >= ogfParentRect.height - 4 &&
          ogfRect.width > 700,
        ogf_verts: ogfVerts,
        ogf_list_items: ogfListCount,
        has_custom_file_btn: Boolean(document.getElementById("lblCustomOgfFileName")),
        has_german_remnants: /Modelle|Echte|suchen|Durchsuchen/i.test(tab3Text),
      };

      window.switchTab("pack");
      await sleep(250);
      const tab4Text = document.getElementById("tab-pack")?.innerText || "";
      rep.tabs.tab4_pack = {
        has_direct_db0_builder: tab4Text.includes("Direct .db0 Mod Archive Builder"),
        has_german_remnants: /Quell-Ordner|Modulare|Jetzt/i.test(tab4Text),
      };

      window.switchTab("howto");
      await sleep(250);
      const tab5Text = document.getElementById("tab-howto")?.innerText || "";
      rep.tabs.tab5_howto = {
        has_shortcuts: tab5Text.includes("Keyboard & Mouse Shortcuts"),
        has_german_remnants: /Komplettes|Klicke|Danksagungen/i.test(tab5Text),
      };

      const finalTab = params.get("tab") || "quests";
      window.switchTab(finalTab);
      await sleep(300);
    } catch (err) {
      rep.ok = false;
      rep.error = String(err);
    }
    await fetch("/api/qa_browser_report", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(rep),
    });
  }

  // INITIALIZE ON DOM READY
  // -------------------------------------------------------------------------
  function initV010Alpha() {
    setupTopControlsAndTabOrder();
    setupResizableQuestInspector();
    window.injectConsolePanel?.();
    window.inject3DPlacementBar?.();
    ensureStudioAutosaveUIBound();

    // Open Tab #1 (Story, Dialog & Quest Builder) by default on startup
    setTimeout(() => {
      setupTopControlsAndTabOrder();
      setupResizableQuestInspector();
      window.inject3DPlacementBar?.();
      ensureStudioAutosaveUIBound();
      
      if (typeof window.switchTab === "function") {
        const reqTab = new URLSearchParams(window.location.search).get("tab") || "quests";
        window.switchTab(reqTab);
      }
      pollConsoleLogs();
      window.seedPlacedObjectHistory?.();
      window.syncStudioHistoryButtons?.();
      // First-Launch Path Setup Wizard check (skipped during automated headless QA runs)
      if (!new URLSearchParams(window.location.search).get("qa_auto")) {
        fetch("/api/settings")
          .then(async (r) => {
            const d = await r.json().catch(() => null);
            if (!r.ok || !d || !d.settings) {
              throw new Error(window.studioBackendError(d, r.status));
            }
            return d;
          })
          .then((d) => {
            if (!d.settings.first_run_completed || !d.validation?.anomaly_valid) {
              window.openStudioSettingsModal(true);
            }
          })
          .catch((e) => {
            // Paket AN: an ok:false body used to open the first-run
            // wizard as if nothing was configured, and a network
            // failure was silent.
            window.showStudioToast?.(
              `Settings could not be loaded (${(e && e.message) || e}) -- `
              + "setup state unknown, wizard not opened.", true);
          });
      }
      // N-01: same refresh path as level loads (with stale guard);
      // the level load itself refreshes again for the real level.
      window.refreshPlacedObjectsForLevel?.(window.currentLevel || "l01_escape");
    }, 350);

    setInterval(pollConsoleLogs, 2500);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initV010Alpha);
  } else {
    initV010Alpha();
  }
})();
