/**
 * Anomaly Studio v0.2.0-alpha — Must-Ship Core Extension (English only)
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
 * 9. English-only UI (removes all remaining German strings from DOM)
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

  window.currentLang = "en";
  window.studioStorageSet?.("anomaly_studio_lang", "en"); // Paket AQ: EN-only product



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
    if (!window.studioSettingsModal) {
      window.showStudioToast?.(
        "Paths & Settings is not available (settings module failed to load). Reload the page.",
        true
      );
      return;
    }
    await window.studioSettingsModal.open(isFirstRunPrompt);
  };

  window.activeStudioProjectId = "default";
  window.activeStudioProjectGeneration = null;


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
    if (arguments.length === 0) {
      return pa.openExportDb0Modal();
    }
    return pa.openExportDb0Modal(customProjId, customArchiveName);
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
      t: (key) => (window.studioV010Tr || ((k) => k))(key),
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


  // INITIALIZE ON DOM READY
  // -------------------------------------------------------------------------
  function initV010Alpha() {
    window.setupTopControlsAndTabOrder?.();
    setupResizableQuestInspector();
    window.injectConsolePanel?.();
    window.inject3DPlacementBar?.();
    ensureStudioAutosaveUIBound();

    // Open Tab #1 (Story, Dialog & Quest Builder) by default on startup
    setTimeout(() => {
      window.setupTopControlsAndTabOrder?.();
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
