/* =========================================================================
   ANOMALY STUDIO 1.5.3 — CORE & EXPERIMENTAL WORKSPACES
   ========================================================================= */
(function () {
  "use strict";

  // Quest/graph state + logic: frontend/modules/quest_graph_workspace.js (M2.3 slice 26)

  // Camera bookmarks now live entirely in
  // frontend/modules/camera_bookmarks.js (M2.3 slice 13): the module
  // owns the bookmark state, CRUD and localStorage persistence; this
  // file only builds the instance at call time inside inject3DProToolbar
  // and wires the buttons/dropdown to it.

  // Paket AI: mod-archive export panel instead of a window.prompt
  // with hardcoded version/author.  Preview shows the exact zip
  // filename the backend will write under exports/ (sanitizing
  // announced), empty/overlong names are refused before any
  // request, the export button is disabled while running (a
  // double-click used to race two exports onto the same file),
  // and network/JSON failures land in the status line instead of
  // an unhandled rejection with no feedback.
  // Paket AI / AJ: the mod-archive export panel (DOM, validation via
  // frontend/modules/input_validation.js, POST /api/quests/export_mod and
  // browser download) now lives entirely in frontend/modules/mod_archive_panel.js.
  // These are thin call-time delegates -- the deferred module owns the
  // single panel instance; window.* is read at call time because the
  // module loads after this classic script (deferred ES module).
  function openModArchivePanel() {
    const p = window.studioModArchivePanel;
    if (!p) return;
    p.open({
      title: "Export All Custom (.zip)",
      desc: "Packages all custom quests, dialogs, string tables and 3D "
        + "spawns into a Mod Organizer 2 / ModDB ready .zip under "
        + "exports/ (local only, then downloaded). An existing archive "
        + "with the same filename is replaced.",
      modName: "Anomaly_153_Custom_Quest_Mod",
      buildPayload: null,
      onExported: null,
    });
  }
  window.openModArchivePanel = openModArchivePanel;

  function get3DScene() { return window.mapScene || (typeof mapScene !== "undefined" ? mapScene : null); }
  function get3DCamera() { return window.mapCamera || (typeof mapCamera !== "undefined" ? mapCamera : null); }
  function get3DControls() { return window.mapControls || (typeof mapControls !== "undefined" ? mapControls : null); }
  function getCurrentLevel() { return window.currentLevelName || (typeof currentLevel !== "undefined" ? currentLevel : "l01_escape"); }

  function initProStudioExtensions() {
    injectStylesheet();
    injectHeaderTabs();
    // Tab 6 particle preview now lives in frontend/modules/particles_panel.js
    // (M2.3 slice 22): the deferred module owns the instance; this monolith
    // builds it at call time before the panels are wired.
    if (typeof window.createStudioParticlesPanel === "function") {
      window.studioParticlesPanel = window.createStudioParticlesPanel({
        document,
        fetchJson: (url, init) => (window.studioFetchJson
          ? window.studioFetchJson(url, init)
          : fetch(url, init)),
        showToast: (msg, isWarn) => window.showStudioToast?.(msg, isWarn),
        studioBackendError: window.studioBackendError,
        escapeHtml: window.escapeHtml,
      });
      window.loadParticlesCatalog = async function () {
        const p = window.studioParticlesPanel;
        if (p && typeof p.loadCatalog === "function") return p.loadCatalog();
      };
    }
    injectWorkspacePanels();
    inject3DProToolbar();
    injectArmaEdenToolbar();
    if (typeof window.createStudioBoxSelect === "function") {
      window.studioBoxSelect = window.createStudioBoxSelect({
        viewportId: "mapCanvas",
        overlayId: "boxSelectOverlay",
        getCamera: get3DCamera,
      });
      window.studioBoxSelect.attach();
    }
    handleUrlParamsAndQA();
  }

  function injectStylesheet() {
    if (!document.querySelector('link[href*="studio_responsive.css"]')) {
      const link = document.createElement("link");
      link.rel = "stylesheet";
      link.href = "/studio_responsive.css";
      document.head.appendChild(link);
    }
  }

  function injectHeaderTabs() {
    const tabsBar = document.querySelector(".nav-tabs");
    if (
      !tabsBar ||
      document.getElementById("tabBtnQuests") ||
      tabsBar.querySelector('.nav-btn[data-tab="quests"]')
    ) {
      return;
    }

    const newTabs = [
      { id: "quests", btnId: "tabBtnQuests", label: "5. Quests & Dialogs" },
      { id: "particles", btnId: "tabBtnParticles", label: "6. Particle Editor" },
      { id: "sdk07", btnId: "tabBtnSdk07", label: "7. Shaders, PPE & Engine Assets" },
      { id: "howto", btnId: "tabBtnHowto", label: "8. Handbook & Shortcuts" },
    ];

    newTabs.forEach((t) => {
      const btn = document.createElement("button");
      btn.className = "nav-btn";
      btn.id = t.btnId;
      btn.dataset.tab = t.id;
      btn.textContent = t.label;
      btn.addEventListener("click", () => {
        if (typeof window.switchTab === "function") window.switchTab(t.id);
        else activateProTab(t.id);
      });
      tabsBar.appendChild(btn);
    });

    // Extend global switchTab so clicking tabs 1..7 switches .workspace.active cleanly
    const origSwitch = window.switchTab;
    window.switchTab = function (tabId) {
      if (typeof origSwitch === "function") {
        try { origSwitch(tabId); } catch (_e) {
          // Paket AS: was an empty catch -- the tab still
          // switches via the fallback below, but a broken
          // handler must not fail invisibly.
          console.warn("[studio_pro_tabs] switchTab handler failed, fallback used:", _e);
          if (!window._tabSwitchFallbackToastShown) {
            window._tabSwitchFallbackToastShown = true;
            window.showStudioToast?.(
              "Tab switch handler failed -- fallback navigation used. See console.", true);
          }
        }
      }
      document.querySelectorAll(".workspace").forEach((el) => el.classList.remove("active"));
      document.querySelectorAll(".nav-btn").forEach((el) => el.classList.remove("active"));
      const target = document.getElementById("tab-" + tabId);
      if (target) target.classList.add("active");
      const allIds = ["map", "ogf", "ltx", "pack", "quests", "particles", "sdk07", "howto"];
      const activeBtn = document.querySelector(
        `.nav-btn[data-tab="${tabId}"]`);
      if (activeBtn) activeBtn.classList.add("active");
      if (tabId === "map" && window.mapRenderer && window.mapCamera) {
        const mc = document.getElementById("mapCanvas");
        if (mc) {
          const mw = mc.clientWidth || 960, mh = mc.clientHeight || 640;
          window.mapCamera.aspect = mw / mh;
          window.mapCamera.updateProjectionMatrix();
          window.mapRenderer.setSize(mw, mh, false);
          if (window.mapControls) window.mapControls.update();
          if (window.mapScene) window.mapRenderer.render(window.mapScene, window.mapCamera);
        }
      }
      if (tabId === "quests") window.loadQuestsAndTipsOverview?.();
      if (tabId === "particles") window.studioParticlesPanel?.loadCatalog();
      if (tabId === "sdk07" && typeof window.loadSdk07ParityTab === "function") window.loadSdk07ParityTab();
      window.dispatchEvent(new Event("resize"));
    };
  }

  function activateProTab(tabId) {
    if (typeof window.switchTab === "function") window.switchTab(tabId);
  }

  function injectWorkspacePanels() {
    const questWs = document.getElementById("tab-quests");
    if (
      questWs &&
      (questWs.querySelector(".toolbar") ||
        questWs.querySelector("[data-role='quest-toolbar']") ||
        questWs.querySelector("#btnAddQuestNode"))
    ) {
      return;
    }
    if (questWs && questWs.childElementCount > 0) {
      questWs.remove();
    }
    const bodyEl = document.body;
    // =====================================================================
    // TAB 5: QUEST, STORYLINE, DIALOG, STRING-TABLE & LOADSCREEN TIPS EDITOR
    // =====================================================================
    const pQuests = document.createElement("div");
    pQuests.id = "tab-quests";
    pQuests.className = "workspace";
    pQuests.innerHTML = `
      <div class="sidebar" style="width:320px;">
        <div class="search-box">
          <div style="display:flex;gap:4px;margin-bottom:8px;">
            <button class="btn primary" id="qSubTabStory" style="flex:1;padding:6px;font-size:11px;">Quests & Story</button>
            <button class="btn" id="qSubTabDialogs" style="flex:1;padding:6px;font-size:11px;">Dialogs</button>
            <button class="btn" id="btnNewDialog" style="padding:4px 9px;font-size:11px;border-color:#51583b;color:#a9b287;display:none;" title="Add a new custom dialog phrase on the dialog canvas">+ New Dialog</button>
            <button class="btn" id="qSubTabTips" style="flex:1;padding:6px;font-size:11px;">Loadscreen Tips</button>
          </div>
          <div id="qCampaignBox">
            <label style="font-size:11px;color:var(--muted);display:block;margin-bottom:4px;">Campaign / Storyline (Anomaly 1.5.3):</label>
            <select id="qCampaignSelect" class="search-box" style="margin-bottom:6px;"></select>
          </div>
          <input type="text" id="qSearchInput" class="search-box" placeholder="Search quest, title, dialog ID, or tip...">
        </div>
        <div class="list-scroll" id="qItemList"></div>
      </div>

      <div class="viewport-container" style="position:relative;overflow:hidden;background:#202326;">
        <div class="toolbar" style="justify-content:space-between;flex-wrap:wrap;gap:6px;padding:6px 12px;background:#1d2123;border-bottom:1px solid #303438;">
          <div id="qToolbarLeftCluster" style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
            <span class="badge" id="qGraphBadge" style="background:#202326;border:1px solid #174b50;color:#8ab8b8;padding:4px 8px;border-radius:5px;font-size:11px;font-weight:600;">Quests / Dialogs: loading…</span>
            <button class="btn" id="btnAddQuestNode" style="padding:4px 9px;font-size:11px;border-color:#3b4044;">+ New Node</button>
            <button class="btn" id="btnAddConditionNode" title="Add a Condition node: a condlist gate ({=functor(...)} / {+info}) that compiles into the wired quest cond_0 — not a task" style="padding:4px 9px;font-size:11px;border-color:#51583b;color:#a9b287;">+ Condition</button>
            <button class="btn" id="btnAddActionNode" title="Add an Action node: an effect list (%=functor(...)% / +info) that compiles into the wired quest on_complete/on_init — not a task" style="padding:4px 9px;font-size:11px;border-color:#51583b;color:#a9b287;">+ Action</button>
            <button class="btn" id="qValidationBadge" title="Live validation: softlocks, orphans, broken condlists, missing bound objects. Click to show/hide details + simulation order." style="padding:4px 9px;font-size:11px;border-color:#3b4044;color:#a3a49b;">Validation: …</button>
            <button class="btn" id="btnAutoLayoutGraph" title="Toggle between Compact S-Curve Flow and Left-to-Right Tree Layout (Undoable with Ctrl+Z)" style="padding:4px 9px;font-size:11px;border-color:#8ab8b8;color:#8ab8b8;background:rgba(138,184,184,0.1);">Auto-Layout (Tree / Flow)</button>
            <label title="Snap node bubbles to the 24px canvas grid while dragging" style="display:inline-flex;align-items:center;gap:4px;padding:4px 8px;border-radius:5px;background:#202326;border:1px solid #3b4044;color:#bdbcb2;font-size:11px;cursor:pointer;white-space:nowrap;">
              <input type="checkbox" id="chkSnapGraphGrid" checked style="margin:0;accent-color:#8ab8b8;" />
              <span>Grid Snap (24px)</span>
            </label>
            <button class="btn" id="btnSnapAllNodesToGrid" title="Align all current node bubbles to the 24px grid" style="padding:4px 8px;font-size:11px;border-color:#3b4044;color:#bdbcb2;">Align to Grid</button>
            <button class="btn" id="btnGraphUndo" title="Undo Graph / Layout Change (Ctrl+Z)" style="padding:4px 8px;font-size:11px;border-color:#3b4044;color:#bdbcb2;">Undo (0)</button>
            <button class="btn" id="btnGraphRedo" title="Redo Graph / Layout Change (Ctrl+Y)" style="padding:4px 8px;font-size:11px;border-color:#3b4044;color:#bdbcb2;">Redo (0)</button>
            <button class="btn" id="btnResetGraph" title="Reset the saved graph of this campaign/dialog/custom canvas back to the fresh config state (asks first, keeps a .bak backup, Ctrl+Z undoes)" style="padding:4px 8px;font-size:11px;border-color:#5b332a;color:#d29a86;">Reset Graph…</button>
          </div>
          <div id="qToolbarRightCluster" style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
            <button class="btn" id="btnOpenQuestLogicGuide" title="Open searchable X-Ray & Anomaly 1.5.3 Quest Logic, Section Fields & Condlist Command Reference" style="padding:4px 9px;font-size:11px;border-color:#51583b;color:#a9b287;background:rgba(168,85,247,0.12);font-weight:700;">? Quest Logic & Command Guide</button>
            <button class="btn primary" id="btnExportSingleQuestMo2Zip" title="Package ONLY the currently selected quest (+ strings + 3D spawns + MO2 meta.ini) into a ready-to-share Mod Organizer 2 / ModDB .zip file" style="background:#a9c8c4;border-color:#174b50;color:#174b50;font-weight:700;padding:4px 10px;font-size:11px;">Export Selected Quest (.zip)</button>
            <button class="btn primary" id="btnExportModZip" title="Package all custom quests, dialogs, strings, and 3D spawns into a Mod Organizer 2 / ModDB ready .zip file" style="background:#7d8a5f;border-color:#51583b;color:#2e3527;font-weight:700;padding:4px 10px;font-size:11px;">Export All Custom (.zip)</button>
          </div>
        </div>

        <div id="qValidationPanel" style="display:none;padding:7px 12px;background:#1d2123;border-bottom:1px solid #303438;font-size:11px;color:#bdbcb2;max-height:340px;overflow-y:auto;"></div>

        <!-- UE5-Style Node Canvas with SVG Arrows -->
        <div id="bpViewport" style="flex:1;position:relative;overflow:auto;background-image:radial-gradient(#303438 1px, transparent 1px);background-size:24px 24px;">
          <svg id="bpSvgEdges" style="position:absolute;top:0;left:0;width:3600px;height:2800px;pointer-events:none;z-index:2;"></svg>
          <div id="bpNodesContainer" style="position:relative;width:3600px;height:2800px;z-index:5;pointer-events:none;"></div>
        </div>

        <!-- Loadscreen Tips Full Table Overlay (shown when Loadscreen Tips subtab active) -->
        <div id="loadscreenTipsPanel" style="display:none;flex:1;overflow-y:auto;padding:18px;background:#1d2123;">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;">
            <div>
              <h3 style="font-size:16px;color:#8ab8b8;margin:0;">Loadscreen tips editor (ui_st_loadscreen.xml)</h3>
              <p style="font-size:12px;color:#a3a49b;margin:4px 0 0;">Search, edit, or add the loadscreen tips from the mounted configs (<code>ls_header</code>, <code>ls_tip_number</code>, <code>ls_tip_1</code> ..) directly; the badge above shows the real count.</p>
            </div>
            <button class="btn primary" id="btnNewLoadscreenTip">+ New Loadscreen Tip</button>
          </div>
          <div id="loadscreenTipsGrid" style="display:flex;flex-direction:column;gap:8px;"></div>
        </div>
      </div>

      <div class="sidebar-right" style="width:360px;">
        <div class="panel-header" id="qInspectorTitle">Quest, Logic & String Inspector</div>
        <div class="inspector-body" id="qInspectorBody" style="padding:12px;display:flex;flex-direction:column;gap:10px;">
          <div style="color:var(--muted);font-size:12px;">Select a storyline/quest, dialog, or loadscreen tip on the left to edit nodes, transitions, and localized strings.</div>
        </div>
      </div>

      <!-- Paket M: graph reset confirmation. Reset removes only the
           saved graph of the current identity; the text is filled in
           from the backend state (found / corrupt / none) so the
           author confirms what actually happens. -->
      <div id="qGraphResetModal" style="display:none;position:fixed;inset:0;background:rgba(5,8,15,0.82);z-index:9999;align-items:center;justify-content:center;padding:20px;">
        <div style="background:#202326;border:1.5px solid #d29a86;border-radius:10px;max-width:560px;width:100%;padding:20px 24px;color:#e9e7de;box-shadow:0 20px 50px rgba(0,0,0,0.85);">
          <h3 style="margin:0 0 10px 0;color:#d29a86;font-size:16px;">Reset saved graph?</h3>
          <div id="qGraphResetText" style="font-size:12.5px;line-height:1.6;color:#bdbcb2;"></div>
          <div style="display:flex;gap:8px;justify-content:flex-end;margin-top:18px;">
            <button class="btn" id="btnGraphResetCancel" style="padding:6px 14px;font-size:12px;">Cancel</button>
            <button class="btn" id="btnGraphResetConfirm" style="padding:6px 14px;font-size:12px;background:#5b332a;border-color:#b96a55;color:#d29a86;font-weight:700;">Reset to fresh config</button>
          </div>
        </div>
      </div>
    `;
    bodyEl.appendChild(pQuests);

    // =====================================================================
    // TAB 6: PARTICLE PREVIEW (2D approximation, no particles.xr editor)
    // =====================================================================
    const pParticles = document.createElement("div");
    pParticles.id = "tab-particles";
    pParticles.className = "workspace";
    pParticles.innerHTML = `
      <div class="sidebar" style="width:300px;">
        <div class="search-box">
          <label style="font-size:11px;color:var(--muted);display:block;margin-bottom:4px;">Particle Category (particles.xr):</label>
          <select id="ptCategorySelect" class="search-box" style="margin-bottom:6px;">
            <option value="">Particle catalog not loaded yet</option>
          </select>
          <input type="text" id="ptSearchInput" class="search-box" placeholder="Search particles (e.g. anomaly2, fire, electro)...">
        </div>
        <div class="list-scroll" id="ptItemList"></div>
      </div>
      <div class="viewport-container" style="position:relative;background:#202326;">
        <div class="toolbar" style="justify-content:space-between;">
          <span id="ptActiveTitle" style="font-weight:700;color:#8ab8b8;font-size:13px;">Particle Preview (2D approximation)</span>
          <div style="display:flex;gap:6px;">
            <button class="btn" id="btnPtBurst" title="Local preview only: bursts particles on this canvas, nothing in the game">Preview Burst (local)</button>
            <button class="btn primary" id="btnPtSave" title="Stores the preview parameters locally (index/particles_custom.json) and exports them as a JSON note. This does NOT edit particles.xr and has no in-game effect.">Save Preview Preset (local only)</button>
          </div>
        </div>
        <div id="ptCanvasWrap" style="flex:1;position:relative;display:flex;align-items:center;justify-content:center;">
          <canvas id="ptPreviewCanvas" width="760" height="520" style="width:100%;height:100%;display:block;background:radial-gradient(circle at center, #202326 0%, #202326 100%);"></canvas>
        </div>
      </div>
      <div class="sidebar-right" style="width:330px;">
        <div class="panel-header">Particle Emitter Parameters</div>
        <div class="inspector-body" style="padding:12px;display:flex;flex-direction:column;gap:10px;">
          <label style="font-size:12px;">Effect Path:<input type="text" id="ptNameField" class="search-box" readonly style="margin-top:4px;"></label>
          <div style="font-size:12px;">
            <div style="display:flex;justify-content:space-between;align-items:center;"><span>Max Particles:</span><input type="number" id="ptMaxInput" min="1" max="5000" step="1" value="220" style="width:72px;background:#1d2123;color:#8ab8b8;border:1px solid #3b4044;border-radius:4px;padding:2px 5px;font-size:11px;font-weight:700;text-align:right;"></div>
            <input type="range" id="ptMaxSlider" min="1" max="1000" value="220" style="width:100%;">
          </div>
          <div style="font-size:12px;">
            <div style="display:flex;justify-content:space-between;align-items:center;"><span>Emission Rate / sec:</span><input type="number" id="ptRateInput" min="1" max="2000" step="1" value="65" style="width:72px;background:#1d2123;color:#8ab8b8;border:1px solid #3b4044;border-radius:4px;padding:2px 5px;font-size:11px;font-weight:700;text-align:right;"></div>
            <input type="range" id="ptRateSlider" min="1" max="300" value="65" style="width:100%;">
          </div>
          <div style="font-size:12px;">
            <div style="display:flex;justify-content:space-between;align-items:center;"><span>Velocity (m/s):</span><input type="number" id="ptSpeedInput" min="0.1" max="100" step="0.1" value="2.4" style="width:72px;background:#1d2123;color:#8ab8b8;border:1px solid #3b4044;border-radius:4px;padding:2px 5px;font-size:11px;font-weight:700;text-align:right;"></div>
            <input type="range" id="ptSpeedSlider" min="0.1" max="20" step="0.1" value="2.4" style="width:100%;">
          </div>
          <div style="font-size:12px;">
            <div style="display:flex;justify-content:space-between;align-items:center;"><span>Particle Size:</span><input type="number" id="ptSizeInput" min="0.1" max="100" step="0.1" value="4.5" style="width:72px;background:#1d2123;color:#8ab8b8;border:1px solid #3b4044;border-radius:4px;padding:2px 5px;font-size:11px;font-weight:700;text-align:right;"></div>
            <input type="range" id="ptSizeSlider" min="0.5" max="25" step="0.5" value="4.5" style="width:100%;">
          </div>
          <label style="font-size:12px;">Color / Glow:<input type="color" id="ptColorPicker" value="#8ab8b8" style="width:100%;height:34px;margin-top:4px;border:none;background:none;"></label>
          <div id="ptSaveStatus" style="font-size:12px;color:#a9b287;"></div>
          <div id="ptPreviewNote" style="font-size:11px;color:#d6a055;background:#4a3a20;border:1px solid #d6a055;border-radius:6px;padding:7px;">Preview only: the emitter is a 2D canvas approximation and its parameters are guessed from the effect name, not read from particles.xr. Saving stores a local preset (exported as a JSON note) and does not change the game.</div>
        </div>
      </div>
    `;
    bodyEl.appendChild(pParticles);

    // =====================================================================
    // TAB 5: HANDBOOK & SHORTCUTS (M3.6). Every entry below is verified against
    // the actual key handlers: frontend/modules/map_viewport.js (map tab),
    // studio_play_mode.js (Play Mode), studio_pro_tabs.js (marquee, Esc, bookmarks).
    // Q (Zone Director) and L (Landscape) are reserved for v0.3 and are NOT bound.
    // Do not add shortcuts here that no handler implements.
    // =====================================================================
    const pHowto = document.createElement("div");
    pHowto.id = "tab-howto";
    pHowto.className = "workspace";
    pHowto.innerHTML = `
      <div style="flex:1;overflow-y:auto;padding:24px 36px;background:#1d2123;color:#e9e7de;line-height:1.65;">
        <style>
          .sc-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:16px;}
          .sc-card{background:#202326;border:1px solid #292d30;border-radius:8px;padding:16px;}
          .sc-card h3{font-size:15px;margin:0 0 10px 0;}
          .sc-row{display:flex;gap:12px;align-items:baseline;padding:3px 0;font-size:13px;}
          .sc-keys{flex:0 0 46%;font-family:monospace;font-size:12px;color:#e9e7de;background:#303438;border:1px solid #555b57;border-radius:4px;padding:2px 7px;text-align:center;}
        </style>
        <div style="max-width:1040px;margin:0 auto;">
          <h1 style="color:#8ab8b8;font-size:24px;margin-bottom:6px;">Studio Handbook &amp; Shortcuts</h1>
          <p style="color:#a3a49b;font-size:13px;margin-bottom:16px;">Workflow reference for S.T.A.L.K.E.R. Anomaly 1.5.3 Studio (EN-only, vanilla 1.5.3). Use this tab for onboarding, troubleshooting, and the verified shortcut list. Q (Zone Director) and L (Landscape) are reserved for v0.3.</p>
          <div class="sc-card" style="margin-bottom:20px;border-color:#51583b;">
            <h3 style="color:#a9b287;margin:0 0 8px 0;">Studio Handbook &amp; Logic Guide</h3>
            <p style="font-size:13px;color:#bdbcb2;margin:0 0 10px 0;line-height:1.55;">
              <b>Typical workflow:</b> set the Anomaly path in <b>Paths &amp; Settings</b> → edit quests/dialogs (Tab 1) or place objects on the 3D World (Tab 2) → tune LTX in Config (Tab 4) → run <b>Spawn &amp; Load Check</b> → export a verified <code>.db0</code> or MO2 <code>.zip</code> (Tab 5).
              Browse every model/config via the lazy folder trees in Assets and Config — lists are never capped at 250 entries.
            </p>
            <ul style="margin:0 0 10px 18px;font-size:13px;color:#bdbcb2;line-height:1.55;">
              <li><b>Quests &amp; condlists:</b> wire nodes on the graph, validate live, export a single quest or the full campaign.</li>
              <li><b>3D placement:</b> <kbd>R</kbd> place mode, <kbd>G</kbd> ground/AI snap, camera bookmarks on the World toolbar (<b>Bookmarks ▾</b>).</li>
              <li><b>Troubleshooting:</b> open the Studio Console for spawn/load/VFS errors; run <b>Pre-Flight Check</b> before packaging.</li>
            </ul>
            <button type="button" class="btn primary" id="btnHowtoOpenLogicGuide" style="padding:6px 12px;font-size:12px;font-weight:700;" title="Open the full X-Ray quest &amp; condlist reference (same as Tab 1 ? Logic Guide)">Open full Quest Logic Guide</button>
          </div>
          <h2 style="color:#8ab8b8;font-size:20px;margin:0 0 8px 0;">Keyboard & Mouse Shortcuts</h2>
          <p style="color:#a3a49b;font-size:13px;margin-bottom:20px;">Implemented shortcuts in this build (all work outside text fields). Press <kbd>?</kbd> or <kbd>H</kbd> anywhere for the in-place cheat sheet — you stay on the current tab.</p>
          <div class="sc-grid">
            <div class="sc-card">
              <h3 style="color:#c58a3a;">3D Camera & Navigation</h3>
              <div class="sc-row"><span class="sc-keys">Left-drag</span><span>Orbit camera</span></div>
              <div class="sc-row"><span class="sc-keys">Ctrl/Cmd + Left-drag</span><span>Pan camera</span></div>
              <div class="sc-row"><span class="sc-keys">Mouse wheel</span><span>Zoom</span></div>
              <div class="sc-row"><span class="sc-keys">Hold Right Mouse + W A S D</span><span>Fly (mouse looks around)</span></div>
              <div class="sc-row"><span class="sc-keys">Hold Right Mouse + Q / E</span><span>Sink / rise while flying</span></div>
              <div class="sc-row"><span class="sc-keys">Shift (while flying)</span><span>Fast fly</span></div>
              <div class="sc-row"><span class="sc-keys">Arrow Keys</span><span>Move camera forward / back / sideways</span></div>
              <div class="sc-row"><span class="sc-keys">PgUp / PgDn</span><span>Raise / lower camera</span></div>
              <div class="sc-row"><span class="sc-keys">Shift + Arrow Keys</span><span>Fast camera movement</span></div>
              <div class="sc-row"><span class="sc-keys">F</span><span>Focus camera on the selection</span></div>
              <div class="sc-row"><span class="sc-keys">Home</span><span>Reset camera to level overview</span></div>
            </div>
            <div class="sc-card">
              <h3 style="color:#a9b287;">Gizmo, Placement & Selection</h3>
              <div class="sc-row"><span class="sc-keys">W or 1</span><span>Move mode</span></div>
              <div class="sc-row"><span class="sc-keys">E or 2</span><span>Rotate mode</span></div>
              <div class="sc-row"><span class="sc-keys">R or 3</span><span>Place mode (click terrain to place)</span></div>
              <div class="sc-row"><span class="sc-keys">S or 4</span><span>Scale mode</span></div>
              <div class="sc-row"><span class="sc-keys">Q / E (place mode)</span><span>Rotate placement ghost by 15 degrees</span></div>
              <div class="sc-row"><span class="sc-keys">Shift + Click (place mode)</span><span>Place and stay in place mode</span></div>
              <div class="sc-row"><span class="sc-keys">Shift + Left-drag</span><span>Marquee multi-select</span></div>
              <div class="sc-row"><span class="sc-keys">Ctrl/Cmd+click or Shift+click (list)</span><span>Multi-select placed objects</span></div>
              <div class="sc-row"><span class="sc-keys">G</span><span>Snap selection to ground (AI node if AI-Node Snap is on)</span></div>
              <div class="sc-row"><span class="sc-keys">N</span><span>Toggle normal align and snap to ground</span></div>
              <div class="sc-row"><span class="sc-keys">Esc</span><span>Leave place mode / detach gizmo / close menus</span></div>
            </div>
            <div class="sc-card">
              <h3 style="color:#8ab8b8;">Editing</h3>
              <div class="sc-row"><span class="sc-keys">Ctrl/Cmd + Z</span><span>Undo</span></div>
              <div class="sc-row"><span class="sc-keys">Ctrl/Cmd + Y or Ctrl/Cmd + Shift + Z</span><span>Redo</span></div>
              <div class="sc-row"><span class="sc-keys">Ctrl/Cmd + D</span><span>Clone selected spawn</span></div>
              <div class="sc-row"><span class="sc-keys">Ctrl/Cmd + C</span><span>Copy selected placed objects</span></div>
              <div class="sc-row"><span class="sc-keys">Ctrl/Cmd + V</span><span>Paste placed objects</span></div>
              <div class="sc-row"><span class="sc-keys">Ctrl/Cmd + A</span><span>Select all placed objects (current filter)</span></div>
              <div class="sc-row"><span class="sc-keys">Ctrl/Cmd + S</span><span>Save spawns</span></div>
              <div class="sc-row"><span class="sc-keys">Del / Backspace</span><span>Delete selected spawn</span></div>
            </div>
            <div class="sc-card">
              <h3 style="color:#d6a055;">Tools & View</h3>
              <div class="sc-row"><span class="sc-keys">M</span><span>Toggle 3D ruler</span></div>
              <div class="sc-row"><span class="sc-keys">V</span><span>Toggle layer menu</span></div>
              <div class="sc-row"><span class="sc-keys">Z</span><span>Toggle AI-NavMesh layer</span></div>
              <div class="sc-row"><span class="sc-keys">Alt + W</span><span>Toggle wireframe</span></div>
              <div class="sc-row"><span class="sc-keys">H or ?</span><span>Open / close shortcut window</span></div>
            </div>
            <div class="sc-card">
              <h3 style="color:#a3a49b;">Quest Graph & Dialogs</h3>
              <div class="sc-row"><span class="sc-keys">Esc</span><span>Cancel wire drag / close panel or dialog</span></div>
              <div class="sc-row"><span class="sc-keys">Enter (camera bookmark name)</span><span>Save camera view</span></div>
              <div class="sc-row"><span class="sc-keys">Enter (group field)</span><span>Set group for the selection</span></div>
            </div>
          </div>
        </div>
      </div>
    `;
    bodyEl.appendChild(pHowto);

    // =====================================================================
    // TAB 7: X-RAY SDK 0.7 SHADERS, POSTPROCESS (.PPE), ACTOR MOTIONS & COMPILERS
    // =====================================================================
    const pSdk07 = document.createElement("div");
    pSdk07.id = "tab-sdk07";
    pSdk07.className = "workspace";
    pSdk07.innerHTML = `
      <div class="sidebar" style="width:350px;">
        <div class="panel-header" style="display:flex;justify-content:space-between;align-items:center;">
          <span>Shaders, PPE & Engine Assets</span>
          <span class="badge" style="background:#c58a3a;color:#202326;" title="Preview: read-only index if present; inspect/validate/compile backends are not in this build (HTTP 503)">Preview</span>
        </div>
        <div class="search-box" style="display:grid;grid-template-columns:1fr 1fr;gap:5px;border-bottom:1px solid var(--border);padding-bottom:10px;">
          <button class="btn primary" id="sdkSubShaders" onclick="window.switchSdk07Sub('shaders')" style="font-size:11px;padding:6px;">Shaders (read-only)</button>
          <button class="btn" id="sdkSubPpe" onclick="window.switchSdk07Sub('ppe')" style="font-size:11px;padding:6px;">Postprocess & Env</button>
          <button class="btn" id="sdkSubOmf" onclick="window.switchSdk07Sub('omf')" style="font-size:11px;padding:6px;">Actor Motions (.omf)</button>
          <button class="btn" id="sdkSubDiag" onclick="window.switchSdk07Sub('diag')" style="font-size:11px;padding:6px;">Validator (not in build)</button>
        </div>
        <div style="font-size:11px;color:#d6a055;background:#4a3a20;border-bottom:1px solid #d6a055;padding:7px 10px;">Preview only: this tab shows a prebuilt index file if one is present. Inspecting files, the Lua/LTX validator and all compilers are not in this build (HTTP 503) and nothing here edits engine assets.</div>
        <div class="search-box">
          <input type="text" id="sdk07SearchInput" placeholder="Search shader, .ppe, lanim, .omf, material..." oninput="window.renderSdk07List()" />
        </div>
        <div class="item-list" id="sdk07ItemList" style="flex:1;overflow-y:auto;"></div>
      </div>

      <div class="center-view" style="padding:18px;overflow-y:auto;background:#202326;flex:1;">
        <div id="sdk07MainContent" style="max-width:1180px;margin:0 auto;color:#e9e7de;">
          <div style="color:#a3a49b;">Loading Engine Asset Index (shaders.xr, shaders_xrlc.xr, gamemtl.xr, lanims.xr, senvironment.xr, .ppe, .omf)...</div>
        </div>
      </div>
    `;
    bodyEl.appendChild(pSdk07);

    // Global Keyboard Shortcuts Modal (Shortcut: H or ?)
    const sModal = document.createElement("div");
    sModal.id = "shortcutsModal";
    sModal.style.cssText = "display:none;position:fixed;inset:0;background:rgba(5,8,15,0.82);z-index:9999;align-items:center;justify-content:center;padding:20px;";
    sModal.innerHTML = `
      <div style="background:#202326;border:1.5px solid #8ab8b8;border-radius:10px;max-width:760px;width:100%;padding:20px 24px;color:#e9e7de;box-shadow:0 20px 50px rgba(0,0,0,0.85);">
        <div style="display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid #303438;padding-bottom:10px;margin-bottom:14px;">
          <h3 style="margin:0;color:#8ab8b8;font-size:16px;">Anomaly 1.5.3 Studio — Keyboard Shortcuts</h3>
          <button class="btn" onclick="window.toggleShortcutsModal()" style="padding:3px 9px;">Close (Esc)</button>
        </div>
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:12px 24px;font-size:12px;line-height:1.6;">
          <div>
            <h4 style="margin:0 0 6px 0;color:#c58a3a;">3D Camera & Navigation</h4>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">↑</kbd> <kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">↓</kbd> <kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">←</kbd> <kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">→</kbd> Move camera forward / backward / sideways</div>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">PgUp</kbd> / <kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">PgDn</kbd> Raise / lower camera vertically</div>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">Shift</kbd> + Arrow Keys — Fast camera movement (3x speed)</div>
            <div><b>Hold Right Mouse + WASD/QE:</b> Eden fly (mouse looks, Q/E sink/rise, Shift fast); Ctrl/Cmd+LMB drag pans</div>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">F</kbd> Focus camera on selected 3D object</div>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">Home</kbd> Reset camera to full level overview</div>
          </div>
          <div>
            <h4 style="margin:0 0 6px 0;color:#7d8a5f;">3D Object Editing & Direct Terrain Drag</h4>
            <div><b>Hold Left Mouse Button on object + drag:</b> Move directly across the terrain!</div>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">W</kbd> or <kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">1</kbd> Move Mode (3D Gizmo + Direct Terrain Drag)</div>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">E</kbd> or <kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">2</kbd> Rotate Mode (3D Rotation Gizmo)</div>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">R</kbd> or <kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">3</kbd> Click-Spawn (Q/E rotate ghost in place mode)</div>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">S</kbd> or <kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">4</kbd> Scale Mode</div>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">Shift</kbd> + Left-Drag — Marquee multi-select spawns</div>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">G</kbd> Snap selected object onto terrain ground</div>
          </div>
          <div>
            <h4 style="margin:0 0 6px 0;color:#51583b;">Editor Actions</h4>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">Ctrl + D</kbd> Clone selected spawn (+1.5m offset)</div>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">Del / Backspace</kbd> Delete selected spawn</div>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">Ctrl + Z</kbd> / <kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">Ctrl + Y</kbd> Undo / Redo (up to 200 steps)</div>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">Ctrl + S</kbd> Save spawns</div>
          </div>
          <div>
            <h4 style="margin:0 0 6px 0;color:#8ab8b8;">Tools & Viewport</h4>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">M</kbd> Toggle 3D ruler (distance & elevation measurement)</div>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">V</kbd> Toggle layer menu | <kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">Z</kbd> AI-NavMesh | <kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">Alt+W</kbd> Wireframe</div>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">H</kbd> or <kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">?</kbd> Open/close this shortcut window</div>
          </div>
        </div>
      </div>
    `;
    bodyEl.appendChild(sModal);

    window.toggleShortcutsModal = function () {
      const m = document.getElementById("shortcutsModal");
      if (m) m.style.display = m.style.display === "flex" ? "none" : "flex";
    };


    wireQuestTabEvents();
    document.getElementById("btnHowtoOpenLogicGuide")?.addEventListener("click", () => {
      window.toggleQuestLogicGuideModal?.();
    });
    window.studioParticlesPanel?.wireEvents();
  }

  // Quest logic delegated to frontend/modules/quest_graph_workspace.js (slice 26).
  function wireQuestTabEventsDelegated() {
    window.wireQuestTabEvents?.();
  }



  // =========================================================================
  // 3D VIEWPORT PRO TOOLS: 3D RULER, CAMERA BOOKMARKS & MULTI-SELECT
  // =========================================================================
  function inject3DProToolbar() {
    // Wave 3: map toolbar owns Ruler + Bookmarks popover (index.html).
    // Only mount the legacy pro-toolbar strip when those controls are absent.
    if (typeof window.ensureMapCameraBookmarks === "function") {
      window.ensureMapCameraBookmarks();
    }
    if (typeof window.createStudioPro3DToolbar !== "function") return;
    const container = document.querySelector("#tab-map .viewport-toolbar");
    if (!container || document.getElementById("btn3DRuler")) return;
    window.studioPro3DToolbar = window.createStudioPro3DToolbar({
      containerEl: container,
      viewportEl: () => document.getElementById("mapCanvas"),
      getCamera: get3DCamera,
      getScene: get3DScene,
      getControls: get3DControls,
      escapeHtml,
      toast: (msg, isWarn) => (window.showStudioToast || console.log)(msg, isWarn),
    });
    window.studioPro3DToolbar?.inject();
  }

  // =========================================================================
  // ARMA 3 EDEN-STYLE 3D MISSION & CAMPAIGN BUILDER (DIRECT IN 3D VIEWPORT)
  // =========================================================================
  let edenMode = ""; // "" | "waypoint" | "trigger" | "task" | "link"
  let edenCampaign = { level: "l01_escape", mission_name: "Operation_Escape", entities: [], links: [] };
  let edenGroup3D = null;
  let edenLinkStartId = null;
  let selectedEdenEntity = null;

  function injectArmaEdenToolbar() {
    const toolbar = document.querySelector("#tab-map .viewport-toolbar");
    if (!toolbar || document.getElementById("edenToolbarBar")) return;

    const toggleBtn = document.createElement("button");
    toggleBtn.className = "btn";
    toggleBtn.id = "btnToggleDirector";
    toggleBtn.style.cssText = "padding:4px 9px;font-size:11px;background:rgba(16,185,129,0.14);border:1px solid #51583b;color:#a9b287;font-weight:700;";
    toggleBtn.title = "World overlay: place waypoints, trigger zones, and quest targets on the terrain";
    toggleBtn.innerHTML = `Zone 3D Director <span id="edenCountBadge" style="background:#3e4630;padding:1px 5px;border-radius:4px;margin-left:3px;">0</span>`;
    toolbar.appendChild(toggleBtn);

    const vpEl = document.getElementById("mapCanvas");
    const bar = document.createElement("div");
    bar.id = "edenToolbarBar";
    bar.style.cssText = "display:none;position:absolute;top:12px;right:12px;width:310px;background:rgba(15,23,42,0.96);border:1.5px solid #51583b;border-radius:8px;padding:12px;z-index:40;color:#e9e7de;font-size:12px;box-shadow:0 12px 30px rgba(0,0,0,0.8);";
    bar.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;border-bottom:1px solid #303438;padding-bottom:6px;">
        <span style="font-size:12px;font-weight:700;color:#a9b287;">Zone 3D Director (Quest & AI)</span>
        <button class="btn" id="btnCloseDirector" style="padding:2px 7px;font-size:11px;">Close</button>
      </div>
      <div style="font-size:11px;color:#a3a49b;margin-bottom:8px;line-height:1.4;">
        Place waypoints, trigger zones, and quest targets directly on the 3D terrain or drag existing markers with the <b>left mouse button</b>.
      </div>
      <div style="display:grid;grid-template-columns:1fr 1fr;gap:6px;margin-bottom:8px;">
        <button class="btn" id="btnEdenWaypoint" title="Place a 3D AI waypoint (MOVE / PATROL / ASSAULT / GUARD) directly on the terrain" style="padding:5px 8px;font-size:11px;">+Waypoint</button>
        <button class="btn" id="btnEdenTrigger" title="Place a 3D spherical trigger zone (on_actor_inside) on the map" style="padding:5px 8px;font-size:11px;">+Trigger Zone</button>
        <button class="btn" id="btnEdenTask" title="Pin a 3D quest target marker directly to a location on the 3D map" style="padding:5px 8px;font-size:11px;">+Quest Target</button>
        <button class="btn" id="btnEdenLink" title="Connect two 3D objects (Waypoint -> Waypoint or Trigger -> Quest) with a 3D link" style="padding:5px 8px;font-size:11px;">Link Nodes</button>
      </div>
      <button class="btn primary" id="btnEdenSaveCompile" title="Compile all 3D waypoints, triggers, and quests into Anomaly 1.5.3 LTX + String-Table XML" style="width:100%;padding:6px 9px;font-size:11px;background:#51583b;border-color:#7d8a5f;">Compile & Save Campaign</button>
    `;
    vpEl?.appendChild(bar);
    toggleBtn.addEventListener("click", () => {
      const opening = bar.style.display === "none";
      bar.style.display = opening ? "block" : "none";
      if (edenGroup3D) edenGroup3D.visible = opening;
      toggleBtn.classList.toggle("primary", opening);
    });
    document.getElementById("btnCloseDirector")?.addEventListener("click", () => {
      bar.style.display = "none";
      edenMode = "";
      if (edenGroup3D) edenGroup3D.visible = false;
      toggleBtn.classList.remove("primary");
    });

    const modes = [
      { id: "btnEdenWaypoint", m: "waypoint" },
      { id: "btnEdenTrigger", m: "trigger" },
      { id: "btnEdenTask", m: "task" },
      { id: "btnEdenLink", m: "link" },
    ];
    modes.forEach(({ id, m }) => {
      document.getElementById(id)?.addEventListener("click", () => {
        edenMode = edenMode === m ? "" : m;
        edenLinkStartId = null;
        modes.forEach((x) => document.getElementById(x.id)?.classList.toggle("primary", edenMode === x.m));
      });
    });

    document.getElementById("btnEdenSaveCompile")?.addEventListener("click", async () => {
      const lvl = getCurrentLevel() || "l01_escape";
      edenCampaign.level = lvl;
      let out;
      try {
        out = await window.studioFetchJson("/api/eden/save", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(edenCampaign),
        });
      } catch (e) {
        // Paket AL: silent on ok:false/network; also the last
        // native alert() fallback in the frontend.
        (window.showStudioToast || console.error)(
          `Zone 3D Director campaign for '${lvl}' was NOT saved: ` +
          `${(e && e.message) || e}`, true);
        return;
      }
      (window.showStudioToast || console.log)(`Zone 3D Director campaign for '${lvl}' compiled & saved!\n\n• 3D Objects: ${out.entities_count}\n• Sync Links: ${out.links_count}\n\nYou can now export it with 1 click as a .db0 / .zip mod archive!`);
    });

    // Direct LMB Dragging for Zone 3D Director objects + Click handler for placing/linking
    const vp = document.getElementById("mapCanvas");
    let draggingEdenEnt = null;
    let draggingEdenMoved = false;
    let edenDownPt = { x: 0, y: 0 };

    vp?.addEventListener("pointerdown", (ev) => {
      if (ev.button !== 0 || edenMode || !edenGroup3D || !get3DCamera() || !window.THREE) return;
      edenDownPt = { x: ev.clientX, y: ev.clientY };
      const rect = vp.getBoundingClientRect();
      const mouse = new window.THREE.Vector2(
        ((ev.clientX - rect.left) / rect.width) * 2 - 1,
        -((ev.clientY - rect.top) / rect.height) * 2 + 1
      );
      const raycaster = new window.THREE.Raycaster();
      raycaster.setFromCamera(mouse, get3DCamera());
      const hits = raycaster.intersectObjects(edenGroup3D.children, true);
      const hitObj = hits.find((h) => h.object?.userData?.edenId || h.object?.parent?.userData?.edenId);
      const eid = hitObj?.object?.userData?.edenId || hitObj?.object?.parent?.userData?.edenId;
      if (eid) {
        const ent = (edenCampaign.entities || []).find((x) => x.id === eid);
        if (ent) {
          draggingEdenEnt = ent;
          draggingEdenMoved = false;
          selectedEdenEntity = ent;
          showEdenEntityInspector(ent);
          const ctrl = get3DControls();
          if (ctrl) ctrl.enabled = false;
        }
      }
    });

    window.addEventListener("pointermove", (ev) => {
      if (!draggingEdenEnt || !get3DScene() || !get3DCamera() || !window.THREE) return;
      if (Math.hypot(ev.clientX - edenDownPt.x, ev.clientY - edenDownPt.y) > 3) {
        draggingEdenMoved = true;
      }
      if (draggingEdenMoved) {
        const rect = vp.getBoundingClientRect();
        const mouse = new window.THREE.Vector2(
          ((ev.clientX - rect.left) / rect.width) * 2 - 1,
          -((ev.clientY - rect.top) / rect.height) * 2 + 1
        );
        const raycaster = new window.THREE.Raycaster();
        raycaster.setFromCamera(mouse, get3DCamera());
        const terrainMeshes = get3DScene().children.filter((c) => c !== edenGroup3D);
        const hits = raycaster.intersectObjects(terrainMeshes, true);
        if (hits.length > 0) {
          const pt = hits[0].point;
          draggingEdenEnt.pos = [Number(pt.x.toFixed(2)), Number(pt.y.toFixed(2)), Number(pt.z.toFixed(2))];
          rebuildEden3DObjects();
          showEdenEntityInspector(draggingEdenEnt);
        }
      }
    });

    window.addEventListener("pointerup", () => {
      if (draggingEdenEnt) {
        draggingEdenEnt = null;
        const ctrl = get3DControls();
        if (ctrl) ctrl.enabled = true;
      }
    });

    vp?.addEventListener("click", async (ev) => {
      if (draggingEdenMoved) { draggingEdenMoved = false; return; }
      if (!edenMode || !get3DCamera() || !get3DScene() || !window.THREE) return;
      const rect = vp.getBoundingClientRect();
      const mouse = new window.THREE.Vector2(
        ((ev.clientX - rect.left) / rect.width) * 2 - 1,
        -((ev.clientY - rect.top) / rect.height) * 2 + 1
      );
      const raycaster = new window.THREE.Raycaster();
      raycaster.setFromCamera(mouse, get3DCamera());

      if (edenMode === "link" && edenGroup3D) {
        const hits = raycaster.intersectObjects(edenGroup3D.children, true);
        const hitEnt = hits.find((h) => h.object?.userData?.edenId || h.object?.parent?.userData?.edenId);
        const eid = hitEnt?.object?.userData?.edenId || hitEnt?.object?.parent?.userData?.edenId;
        if (eid) {
          if (!edenLinkStartId) {
            edenLinkStartId = eid;
          } else if (edenLinkStartId !== eid) {
            edenCampaign.links.push({ from: edenLinkStartId, to: eid });
            edenLinkStartId = null;
            rebuildEden3DObjects();
          }
        }
        return;
      }

      const hits = raycaster.intersectObjects(get3DScene().children, true);
      if (!hits.length) return;
      const pt = hits[0].point;
      const lvl = getCurrentLevel() || "l01_escape";

      // Query nearest AI node (< 2 ms C accelerator).
      // Paket AL: failure used to invent LVID/GVID 1 -- a real
      // node somewhere else on the map.  0 = no AI ids (the
      // placement convention), and the toast says so.
      let lvid = 0, gvid = 0;
      try {
        const nd = await window.studioFetchJson(
          `/api/nearest_ai_node/${encodeURIComponent(lvl)}?x=${pt.x.toFixed(2)}&y=${pt.y.toFixed(2)}&z=${pt.z.toFixed(2)}`);
        if (typeof nd.level_vertex_id === "number") {
          lvid = nd.level_vertex_id;
          gvid = typeof nd.game_vertex_id === "number"
            ? nd.game_vertex_id : 0;
        }
      } catch (e) {
        (window.showStudioToast || console.error)(
          `No AI node for '${lvl}' (${(e && e.message) || e}) -- ` +
          "entity placed with LVID/GVID 0 (no AI ids).", true);
      }

      const idx = (edenCampaign.entities?.length || 0) + 1;
      const newEnt = {
        id: `${edenMode}_${idx}`,
        type: edenMode,
        name: edenMode === "waypoint" ? `WP #${idx} (PATROL)` : edenMode === "trigger" ? `Trigger Zone #${idx}` : `Mission Task #${idx}`,
        pos: [Number(pt.x.toFixed(2)), Number(pt.y.toFixed(2)), Number(pt.z.toFixed(2))],
        lvid,
        gvid,
        radius: edenMode === "trigger" ? 12.0 : 2.5,
        wp_behavior: "MOVE",
        move_state: "patrol",
        trigger_cond: "on_actor_inside",
        title_en: `Objective #${idx} on ${lvl}`,
        descr_en: `Reach sector (${pt.x.toFixed(0)}, ${pt.z.toFixed(0)}) and secure the area.`,
      };

      // Auto-chain consecutive waypoints like Zone 3D Director!
      if (edenMode === "waypoint") {
        const prevWps = edenCampaign.entities.filter((x) => x.type === "waypoint");
        if (prevWps.length > 0) {
          edenCampaign.links.push({ from: prevWps[prevWps.length - 1].id, to: newEnt.id });
        }
      }

      edenCampaign.entities.push(newEnt);
      selectedEdenEntity = newEnt;
      rebuildEden3DObjects();
      showEdenEntityInspector(newEnt);
    });

    // Load saved Eden campaign whenever level changes (event-driven, zero interval polling)
    let lastCheckedLevel = "";
    window.syncEdenCampaignForLevel = async function (lvlName) {
      const lvl = lvlName || getCurrentLevel() || "";
      if (lvl && lvl !== lastCheckedLevel) {
        lastCheckedLevel = lvl;
        try {
          const data = await window.studioFetchJson(
            `/api/eden/${encodeURIComponent(lvl)}`);
          if (!Array.isArray(data.entities)
              || !Array.isArray(data.links)) {
            throw new Error("Eden campaign response is malformed");
          }
          edenCampaign = data;
          rebuildEden3DObjects();
        } catch (e) {
          // Paket AL: silent -- the previous level's entities
          // stayed on screen as if they belonged to this level,
          // and lastCheckedLevel blocked any retry.
          lastCheckedLevel = "";
          (window.showStudioToast || console.error)(
            `Zone 3D Director campaign for '${lvl}' could not be ` +
            `loaded (${(e && e.message) || e}) -- showing the ` +
            "previous state; it will retry on the next level sync.",
            true);
        }
      }
    };
  }

  function rebuildEden3DObjects() {
    const badge = document.getElementById("edenCountBadge");
    if (badge) badge.textContent = String((edenCampaign.entities || []).length);
    if (!get3DScene() || !window.THREE) return;
    const THREE = window.THREE;
    if (edenGroup3D) get3DScene().remove(edenGroup3D);
    edenGroup3D = new THREE.Group();
    edenGroup3D.name = "ArmaEden3DGroup";

    const entMap = {};
    (edenCampaign.entities || []).forEach((e) => {
      entMap[e.id] = e;
      const [x, y, z] = e.pos || [0, 0, 0];

      if (e.type === "waypoint") {
        // Golden Arma-style diamond beacon + vertical pole
        const g = new THREE.Group();
        g.position.set(x, y, z);
        g.userData = { edenId: e.id };
        const pole = new THREE.Mesh(
          new THREE.CylinderGeometry(0.12, 0.12, 3.2, 8),
          new THREE.MeshBasicMaterial({ color: 0xd6a055 })
        );
        pole.position.y = 1.6;
        const diamond = new THREE.Mesh(
          new THREE.OctahedronGeometry(1.1, 0),
          new THREE.MeshBasicMaterial({ color: 0xc58a3a, wireframe: false })
        );
        diamond.position.y = 3.4;
        g.add(pole, diamond);
        edenGroup3D.add(g);
      } else if (e.type === "trigger") {
        // Translucent Cyan/Green Trigger Hemisphere + Ring
        const rad = Math.max(2, Number(e.radius || 12));
        const g = new THREE.Group();
        g.position.set(x, y, z);
        g.userData = { edenId: e.id };
        const dome = new THREE.Mesh(
          new THREE.SphereGeometry(rad, 24, 16, 0, Math.PI * 2, 0, Math.PI / 2),
          new THREE.MeshBasicMaterial({ color: 0x7d8a5f, transparent: true, opacity: 0.22, side: THREE.DoubleSide })
        );
        const wire = new THREE.Mesh(
          new THREE.CylinderGeometry(rad, rad, 0.4, 28, 1, true),
          new THREE.MeshBasicMaterial({ color: 0xa9b287, wireframe: true })
        );
        g.add(dome, wire);
        edenGroup3D.add(g);
      } else if (e.type === "task") {
        // Purple/Blue Task Objective Pillar
        const g = new THREE.Group();
        g.position.set(x, y, z);
        g.userData = { edenId: e.id };
        const box = new THREE.Mesh(
          new THREE.BoxGeometry(1.8, 1.8, 1.8),
          new THREE.MeshBasicMaterial({ color: 0x8ab8b8 })
        );
        box.position.y = 2.6;
        g.add(box);
        edenGroup3D.add(g);
      }
    });

    // Draw 3D Sync / Waypoint Lines
    (edenCampaign.links || []).forEach((lk) => {
      const a = entMap[lk.from];
      const b = entMap[lk.to];
      if (!a || !b) return;
      const p1 = new THREE.Vector3(a.pos[0], a.pos[1] + 2.5, a.pos[2]);
      const p2 = new THREE.Vector3(b.pos[0], b.pos[1] + 2.5, b.pos[2]);
      const geom = new THREE.BufferGeometry().setFromPoints([p1, p2]);
      const color = a.type === "waypoint" && b.type === "waypoint" ? 0xd6a055 : 0x8ab8b8;
      const line = new THREE.Line(geom, new THREE.LineBasicMaterial({ color, linewidth: 3 }));
      edenGroup3D.add(line);
    });

    const dirBar = document.getElementById("edenToolbarBar");
    edenGroup3D.visible = Boolean(dirBar && dirBar.style.display !== "none");
    window.edenGroup3D = edenGroup3D;
    get3DScene().add(edenGroup3D);
  }

  function showEdenEntityInspector(ent) {
    const insp = document.getElementById("spawnInspector");
    if (!insp) return;
    insp.innerHTML = `
      <div style="background:#3e4630;padding:8px 10px;border-radius:6px;margin-bottom:10px;color:#e9e7de;font-weight:700;font-size:12px;">
        Zone 3D Director Object: ${escapeHtml(String(ent.type || "").toUpperCase())} (${escapeHtml(ent.id)})
      </div>
      <div style="display:flex;flex-direction:column;gap:8px;font-size:12px;">
        <label>Label / Name:
          <input type="text" id="edName" class="search-box" value="${escapeHtml(ent.name || "")}">
        </label>
        <div style="font-size:11px;color:#a3a49b;">3D-Pos: (${(ent.pos || []).map((v) => Number(v) || 0).join(", ")}) · AI-Node LVID: <b>${Number(ent.lvid) || 0}</b> · GVID: <b>${Number(ent.gvid) || 0}</b></div>
        ${
          ent.type === "trigger"
            ? `<label>Trigger Radius (m):
                 <input type="number" id="edRadius" class="search-box" value="${Number(ent.radius) || 12}" step="1">
               </label>
               <label>Trigger Condition (sr_idle):
                 <select id="edTrigCond" class="search-box">
                   <option value="on_actor_inside" ${ent.trigger_cond === "on_actor_inside" ? "selected" : ""}>on_actor_inside (Player enters zone)</option>
                   <option value="on_actor_outside" ${ent.trigger_cond === "on_actor_outside" ? "selected" : ""}>on_actor_outside (Actor leaves zone)</option>
                   <option value="on_npc_in_zone" ${ent.trigger_cond === "on_npc_in_zone" ? "selected" : ""}>on_npc_in_zone (NPC enters zone)</option>
                 </select>
               </label>`
            : ""
        }
        ${
          ent.type === "waypoint"
            ? `<label>AI Waypoint Behavior (State):
                 <select id="edMoveState" class="search-box">
                   <option value="patrol" ${ent.move_state === "patrol" ? "selected" : ""}>PATROL (Standard patrol)</option>
                   <option value="assault" ${ent.move_state === "assault" ? "selected" : ""}>ASSAULT (Seek & destroy)</option>
                   <option value="sneak" ${ent.move_state === "sneak" ? "selected" : ""}>STEALTH (Sneak)</option>
                   <option value="guard" ${ent.move_state === "guard" ? "selected" : ""}>GUARD (Hold position)</option>
                 </select>
               </label>`
            : ""
        }
        ${
          ent.type === "task"
            ? `<label>Quest Title (EN):
                 <input type="text" id="edTitleEn" class="search-box" value="${escapeHtml(ent.title_en || "")}">
               </label>
               <label>Quest Description (EN):
                 <textarea id="edDescrEn" class="search-box" rows="3">${escapeHtml(ent.descr_en || "")}</textarea>
               </label>`
            : ""
        }
        <div style="display:flex;gap:6px;margin-top:6px;">
          <button class="btn primary" id="btnApplyEdenEnt" style="flex:1;">Apply</button>
          <button class="btn" id="btnDeleteEdenEnt" style="background:#5b332a;color:#d29a86;">Delete</button>
        </div>
      </div>
    `;

    document.getElementById("btnApplyEdenEnt")?.addEventListener("click", () => {
      ent.name = document.getElementById("edName")?.value || ent.name;
      if (document.getElementById("edRadius")) ent.radius = parseFloat(document.getElementById("edRadius").value) || 12;
      if (document.getElementById("edTrigCond")) ent.trigger_cond = document.getElementById("edTrigCond").value;
      if (document.getElementById("edMoveState")) ent.move_state = document.getElementById("edMoveState").value;
      if (document.getElementById("edTitleEn")) ent.title_en = document.getElementById("edTitleEn").value;
      if (document.getElementById("edDescrEn")) ent.descr_en = document.getElementById("edDescrEn").value;
      rebuildEden3DObjects();
    });

    document.getElementById("btnDeleteEdenEnt")?.addEventListener("click", () => {
      edenCampaign.entities = (edenCampaign.entities || []).filter((x) => x.id !== ent.id);
      edenCampaign.links = (edenCampaign.links || []).filter((l) => l.from !== ent.id && l.to !== ent.id);
      rebuildEden3DObjects();
      insp.innerHTML = `<div style="color:var(--muted);padding:12px;">3D object deleted.</div>`;
    });
  }


  // =========================================================================
  // 3D LANDSCAPE SCULPTING, OPENTOPOMAP DEM & HEIGHTMAP IMPORT/EXPORT
  // =========================================================================
  let lsOpen = false;
  let lsBrush = ""; // "" | "raise" | "lower" | "flatten" | "smooth"
  let lsBrushRadius = 22.0;
  let lsBrushStrength = 2.0;
  let lsGridRes = 96;
  let lsWorldSize = 400.0;
  let lsHeights = [];
  let lsMesh3D = null;
  let lsPainting = false;

  function injectLandscapeToolbarAndDrawer() {
    const toolbar = document.querySelector("#tab-map .viewport-toolbar");
    if (!toolbar || document.getElementById("btnToggleLandscape")) return;

    const btn = document.createElement("button");
    btn.className = "btn";
    btn.id = "btnToggleLandscape";
    btn.classList.add("studio-lab-stub");
    btn.style.cssText = "padding:5px 10px;font-size:11px;background:rgba(138,184,184,0.14);border-color:#174b50;color:#a9c8c4;font-weight:700;";
    btn.textContent = "Landscape (L) [not in this build]"; btn.title = "Shortcut: L — Landscape backend is not in this build (503)";
    toolbar.appendChild(btn);

    const vp = document.getElementById("mapCanvas");
    if (!vp) return;

    const drawer = document.createElement("div");
    drawer.id = "landscapeDrawer";
    drawer.classList.add("studio-lab-stub");
    drawer.style.cssText = "display:none;position:absolute;top:12px;left:12px;width:340px;max-height:calc(100% - 24px);overflow-y:auto;background:rgba(15,23,42,0.95);border:1.5px solid #174b50;border-radius:8px;padding:12px;z-index:35;color:#e9e7de;font-size:12px;box-shadow:0 12px 30px rgba(0,0,0,0.75);";
    drawer.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
        <span style="font-weight:700;color:#8ab8b8;font-size:13px;">3D Landscape & Heightmap Tools</span>
        <button class="btn" id="btnCloseLandscape" style="padding:2px 7px;font-size:11px;"></button>
      </div>

      <!-- 1. OpenTopoMap & Real-World DEM GPS Import -->
      <div style="background:#1d2123;border:1px solid #303438;border-radius:6px;padding:9px;margin-bottom:9px;">
        <div style="font-weight:700;color:#a9b287;font-size:11px;margin-bottom:5px;">1. Real-World OpenTopoMap + DEM Import</div>
        <select id="lsGpsPreset" class="search-box" style="margin-bottom:5px;font-size:11px;">
          <option value="pripyat_center">Pripyat City Center & Ferris Wheel (51.406°N, 30.057°E)</option>
          <option value="cnpp_reactor4">CNPP Reactor 4 & Sarcophagus (51.389°N, 30.099°E)</option>
          <option value="duga_radar">Duga-1 Radar / Brain Scorcher (51.305°N, 30.066°E)</option>
          <option value="red_forest">Red Forest (51.382°N, 30.045°E)</option>
          <option value="yanov_station">Yanov Station (51.392°N, 30.017°E)</option>
          <option value="cooling_pond">CNPP Cooling Pond (51.365°N, 30.145°E)</option>
          <option value="custom">Custom GPS Coordinates (Lat / Lon)...</option>
        </select>
        <div id="lsCustomGpsRow" style="display:none;gap:4px;margin-bottom:5px;">
          <input type="number" id="lsLat" class="search-box" placeholder="Lat (51.389)" value="51.3894" step="0.001" style="flex:1;font-size:11px;">
          <input type="number" id="lsLon" class="search-box" placeholder="Lon (30.099)" value="30.0991" step="0.001" style="flex:1;font-size:11px;">
        </div>
        <button class="btn primary" id="btnFetchOpenTopo" style="width:100%;padding:6px;font-size:11px;font-weight:700;">Load OpenTopoMap + Real DEM Elevation</button>
      </div>

      <!-- 2. File Heightmap Import (.png, 16-bit .raw/.r16, NASA SRTM .hgt, GeoTIFF .tif) -->
      <div style="background:#1d2123;border:1px solid #303438;border-radius:6px;padding:9px;margin-bottom:9px;">
        <div style="font-weight:700;color:#8ab8b8;font-size:11px;margin-bottom:5px;">2. Import Heightmap File</div>
        <div style="font-size:10px;color:#a3a49b;margin-bottom:5px;">Supported: <code>.png</code> (8/16-Bit), <code>.raw/.r16</code> (World Machine / Gaea / UE5), <code>.hgt</code> (NASA SRTM), <code>.tif/.tiff</code> (GeoTIFF)</div>
        <input type="file" id="lsHeightmapFile" accept=".png,.raw,.r16,.hgt,.tif,.tiff,.jpg,.webp" style="font-size:11px;width:100%;margin-bottom:5px;">
        <div style="display:flex;gap:4px;">
          <button class="btn" id="btnLsPresetValley" style="flex:1;font-size:10px;padding:4px;">Valley</button>
          <button class="btn" id="btnLsPresetCrater" style="flex:1;font-size:10px;padding:4px;">Crater</button>
          <button class="btn" id="btnLsPresetHills" style="flex:1;font-size:10px;padding:4px;">Hills</button>
        </div>
      </div>

      <!-- 3. 3D Sculpting Brushes -->
      <div style="background:#1d2123;border:1px solid #303438;border-radius:6px;padding:9px;margin-bottom:9px;">
        <div style="font-weight:700;color:#c58a3a;font-size:11px;margin-bottom:5px;">3. 3D Sculpting Brushes (Paint in Viewport)</div>
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:4px;margin-bottom:6px;">
          <button class="btn" id="btnBrushRaise" style="font-size:11px;padding:5px;">Raise</button>
          <button class="btn" id="btnBrushLower" style="font-size:11px;padding:5px;">Lower</button>
          <button class="btn" id="btnBrushFlatten" style="font-size:11px;padding:5px;">Flatten</button>
          <button class="btn" id="btnBrushSmooth" style="font-size:11px;padding:5px;">Smooth</button>
        </div>
        <div style="font-size:11px;margin-bottom:6px;">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:2px;">
            <span>Brush Radius (m):</span>
            <input type="number" id="lsRadInput" min="0.5" max="500" step="0.5" value="22" style="width:68px;background:#1d2123;color:#8ab8b8;border:1px solid #3b4044;border-radius:4px;padding:2px 5px;font-size:11px;font-weight:700;text-align:right;">
          </div>
          <input type="range" id="lsRadSlider" min="1" max="120" step="0.5" value="22" style="width:100%;">
        </div>
        <div style="font-size:11px;">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:2px;">
            <span>Strength (m):</span>
            <input type="number" id="lsStrInput" min="0.1" max="100" step="0.1" value="2.0" style="width:68px;background:#1d2123;color:#8ab8b8;border:1px solid #3b4044;border-radius:4px;padding:2px 5px;font-size:11px;font-weight:700;text-align:right;">
          </div>
          <input type="range" id="lsStrSlider" min="0.1" max="20.0" step="0.1" value="2.0" style="width:100%;">
        </div>
      </div>

      <!-- 4. Compile to X-Ray level.cform & Export 16-bit Heightmap -->
      <button class="btn primary" id="btnCompileLandscapeCform" style="width:100%;padding:7px;font-weight:700;background:#7d8a5f;border-color:#51583b;color:#2e3527;">Export level.cform + 16-bit Heightmap PNG</button>
      <div id="lsStatusMsg" style="font-size:11px;color:#a9b287;margin-top:6px;"></div>
    `;
    vp.appendChild(drawer);

    // Ehrlich deaktiviert: alle Landscape-Endpoints antworten in diesem
    // Build mit 503 FEATURE_UNAVAILABLE. Keine Fake-Erfolge/Zahlen.
    const lsNote = document.createElement("div");
    lsNote.style.cssText = "background:#5b332a;border:1px solid #8a4a3a;border-radius:6px;padding:8px 10px;font-size:11px;color:#d29a86;margin-bottom:9px;";
    lsNote.textContent = "Landscape tools are not in this build (backend module missing, HTTP 503). Controls are disabled.";
    drawer.insertBefore(lsNote, drawer.children[1] || null);
    drawer.querySelectorAll("button, input, select").forEach((el) => {
      if (el.id !== "btnCloseLandscape") {
        el.disabled = true;
        el.title = "Not in this build (backend 503)";
      }
    });

    btn.addEventListener("click", () => {
      lsOpen = !lsOpen;
      drawer.style.display = lsOpen ? "block" : "none";
      btn.classList.toggle("primary", lsOpen);
    });
    document.getElementById("btnCloseLandscape")?.addEventListener("click", () => {
      lsOpen = false;
      drawer.style.display = "none";
      btn.classList.remove("primary");
      lsBrush = "";
    });

    document.getElementById("lsGpsPreset")?.addEventListener("change", (e) => {
      const customRow = document.getElementById("lsCustomGpsRow");
      if (customRow) customRow.style.display = e.target.value === "custom" ? "flex" : "none";
    });

    // Fetch live OpenTopoMap + AWS Terrarium DEM
    document.getElementById("btnFetchOpenTopo")?.addEventListener("click", async () => {
      const st = document.getElementById("lsStatusMsg");
      if (st) st.textContent = "Loading DEM elevation data & OpenTopoMap...";
      const preset = document.getElementById("lsGpsPreset").value;
      const body = {
        gps_preset: preset === "custom" ? "" : preset,
        lat: parseFloat(document.getElementById("lsLat")?.value || "51.3894"),
        lon: parseFloat(document.getElementById("lsLon")?.value || "30.0991"),
        grid_res: 96,
        world_size: 400.0,
        exaggeration: 2.5,
      };
      try {
        const out = await window.studioFetchJson(
          "/api/landscape/fetch_opentopomap", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
          });
        lsGridRes = out.grid_res;
        lsWorldSize = out.world_size;
        lsHeights = out.heights;
        buildOrUpdateLandscapeMesh3D(out.opentopomap_texture_b64);
        if (st) st.textContent = `${out.label} loaded (${out.real_elevation_range_m[0]}m..${out.real_elevation_range_m[1]}m ASL)!`;
      } catch (e) {
        // Paket AL: network throw left "Loading..." forever.
        if (st) {
          st.style.color = "#d29a86";
          st.textContent =
            `Landscape unavailable: ${(e && e.message) || e}`;
        }
      }
    });

    // Upload local Heightmap file (.png, .raw, .r16, .hgt, .tif)
    document.getElementById("lsHeightmapFile")?.addEventListener("change", (e) => {
      const f = e.target.files?.[0];
      if (!f) return;
      const reader = new FileReader();
      reader.onload = async () => {
        const st = document.getElementById("lsStatusMsg");
        try {
          const out = await window.studioFetchJson(
            "/api/landscape/import_heightmap", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                filename: f.name,
                data_b64: reader.result,
                grid_res: 96,
                world_size: 400.0,
                min_height: 0.0,
                max_height: 45.0,
              }),
            });
          lsGridRes = out.grid_res;
          lsWorldSize = out.world_size;
          lsHeights = out.heights;
          buildOrUpdateLandscapeMesh3D("");
          if (st) st.textContent = `Heightmap '${f.name}' imported (${out.vertex_count} Vertices)!`;
        } catch (e) {
          if (st) {
            st.style.color = "#d29a86";
            st.textContent =
              `Heightmap import unavailable: ${(e && e.message) || e}`;
          }
        }
      };
      reader.onerror = () => {
        const st = document.getElementById("lsStatusMsg");
        if (st) {
          st.style.color = "#d29a86";
          st.textContent =
            `Heightmap '${f.name}' could not be read in the browser.`;
        }
      };
      reader.readAsDataURL(f);
    });

    // Procedural presets
    [
      { id: "btnLsPresetValley", p: "valley" },
      { id: "btnLsPresetCrater", p: "crater" },
      { id: "btnLsPresetHills", p: "hills" },
    ].forEach(({ id, p }) => {
      document.getElementById(id)?.addEventListener("click", async () => {
        try {
          const out = await window.studioFetchJson(
            "/api/landscape/preset", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ preset: p, grid_res: 96, world_size: 400.0 }),
            });
          lsGridRes = out.grid_res;
          lsWorldSize = out.world_size;
          lsHeights = out.heights;
          buildOrUpdateLandscapeMesh3D("");
        } catch (e) {
          const st = document.getElementById("lsStatusMsg");
          if (st) { st.style.color = "#d29a86"; st.textContent = `Landscape preset unavailable: ${(e && e.message) || e}`; }
        }
      });
    });

    // Brush selection
    const brushBtns = [
      { id: "btnBrushRaise", b: "raise" },
      { id: "btnBrushLower", b: "lower" },
      { id: "btnBrushFlatten", b: "flatten" },
      { id: "btnBrushSmooth", b: "smooth" },
    ];
    brushBtns.forEach(({ id, b }) => {
      document.getElementById(id)?.addEventListener("click", () => {
        lsBrush = lsBrush === b ? "" : b;
        brushBtns.forEach((x) => document.getElementById(x.id)?.classList.toggle("primary", lsBrush === x.b));
      });
    });

    const syncLsRad = (val) => {
      const v = parseFloat(val);
      if (isNaN(v) || v <= 0) return;
      lsBrushRadius = v;
      const sl = document.getElementById("lsRadSlider");
      const inp = document.getElementById("lsRadInput");
      if (sl) { if (v > parseFloat(sl.max)) sl.max = String(v); sl.value = String(v); }
      if (inp && document.activeElement !== inp) inp.value = String(v);
    };
    const syncLsStr = (val) => {
      const v = parseFloat(val);
      if (isNaN(v) || v <= 0) return;
      lsBrushStrength = v;
      const sl = document.getElementById("lsStrSlider");
      const inp = document.getElementById("lsStrInput");
      if (sl) { if (v > parseFloat(sl.max)) sl.max = String(v); sl.value = String(v); }
      if (inp && document.activeElement !== inp) inp.value = String(v);
    };
    document.getElementById("lsRadSlider")?.addEventListener("input", (e) => syncLsRad(e.target.value));
    document.getElementById("lsRadInput")?.addEventListener("input", (e) => syncLsRad(e.target.value));
    document.getElementById("lsStrSlider")?.addEventListener("input", (e) => syncLsStr(e.target.value));
    document.getElementById("lsStrInput")?.addEventListener("input", (e) => syncLsStr(e.target.value));

    // Sculpting on 3D Landscape Mesh
    vp.addEventListener("mousedown", (e) => {
      if (lsOpen && lsBrush && e.button === 0 && lsMesh3D) {
        lsPainting = true;
        if (get3DControls()) get3DControls().enabled = false;
        applySculptBrushAtMouse(e);
      }
    });
    window.addEventListener("mousemove", (e) => {
      if (lsPainting && lsOpen && lsBrush) applySculptBrushAtMouse(e);
    });
    window.addEventListener("mouseup", () => {
      if (lsPainting) {
        lsPainting = false;
        if (get3DControls()) get3DControls().enabled = true;
      }
    });

    document.getElementById("btnCompileLandscapeCform")?.addEventListener("click", async () => {
      const st = document.getElementById("lsStatusMsg");
      if (!lsHeights.length) {
        if (st) {
          st.style.color = "#d29a86";
          st.textContent =
            "Nothing to compile: load a DEM, heightmap or preset first.";
        }
        return;
      }
      const lvlName = (getCurrentLevel() || "l99_custom_terrain").replace(":", "_");
      try {
        const out = await window.studioFetchJson(
          "/api/landscape/compile_cform", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              level_name: lvlName,
              grid_res: lsGridRes,
              world_size: lsWorldSize,
              heights: lsHeights,
            }),
          });
        if (st) st.innerHTML = `Compiled!<br>• <code>${escapeHtml(out.cform_path)}</code> (${(out.cform_bytes / 1024).toFixed(1)} KB)<br>• 16-Bit PNG: <code>${escapeHtml(out.heightmap_png)}</code>`;
      } catch (e) {
        if (st) {
          st.style.color = "#d29a86";
          st.textContent =
            `Landscape compile unavailable: ${(e && e.message) || e}`;
        }
      }
    });
  }

  function buildOrUpdateLandscapeMesh3D(topoDataUrl) {
    if (!get3DScene() || !window.THREE || !lsHeights.length) return;
    const THREE = window.THREE;
    if (lsMesh3D) get3DScene().remove(lsMesh3D);

    const geom = new THREE.PlaneGeometry(lsWorldSize, lsWorldSize, lsGridRes - 1, lsGridRes - 1);
    geom.rotateX(-Math.PI / 2);
    const posAttr = geom.attributes.position;
    const colors = new Float32Array(posAttr.count * 3);

    for (let i = 0; i < posAttr.count; i++) {
      const h = lsHeights[i] || 0;
      posAttr.setY(i, h);
      // Natural Zone elevation biome coloring (valley grass -> olive slope -> rocky peak)
      if (h < 4.0) {
        colors[i * 3] = 0.22; colors[i * 3 + 1] = 0.34; colors[i * 3 + 2] = 0.18;
      } else if (h < 18.0) {
        colors[i * 3] = 0.28; colors[i * 3 + 1] = 0.38; colors[i * 3 + 2] = 0.21;
      } else {
        colors[i * 3] = 0.42; colors[i * 3 + 1] = 0.41; colors[i * 3 + 2] = 0.37;
      }
    }
    geom.setAttribute("color", new THREE.BufferAttribute(colors, 3));
    geom.computeVertexNormals();

    let mat;
    if (topoDataUrl) {
      const tex = new THREE.TextureLoader().load(topoDataUrl);
      mat = new THREE.MeshLambertMaterial({ map: tex, side: THREE.DoubleSide });
    } else {
      mat = new THREE.MeshLambertMaterial({ vertexColors: true, side: THREE.DoubleSide });
    }

    lsMesh3D = new THREE.Mesh(geom, mat);
    lsMesh3D.name = "SculptableLandscape3D";
    get3DScene().add(lsMesh3D);
  }

  function applySculptBrushAtMouse(ev) {
    const vp = document.getElementById("mapCanvas");
    if (!vp || !lsMesh3D || !get3DCamera() || !window.THREE) return;
    const THREE = window.THREE;
    const rect = vp.getBoundingClientRect();
    const mouse = new THREE.Vector2(
      ((ev.clientX - rect.left) / rect.width) * 2 - 1,
      -((ev.clientY - rect.top) / rect.height) * 2 + 1
    );
    const raycaster = new THREE.Raycaster();
    raycaster.setFromCamera(mouse, get3DCamera());
    const hits = raycaster.intersectObject(lsMesh3D);
    if (!hits.length) return;

    const pt = hits[0].point;
    const posAttr = lsMesh3D.geometry.attributes.position;
    const r2 = lsBrushRadius * lsBrushRadius;

    for (let i = 0; i < posAttr.count; i++) {
      const vx = posAttr.getX(i);
      const vy = posAttr.getY(i);
      const vz = posAttr.getZ(i);
      const d2 = (vx - pt.x) * (vx - pt.x) + (vz - pt.z) * (vz - pt.z);
      if (d2 <= r2) {
        const falloff = 1.0 - Math.sqrt(d2) / lsBrushRadius;
        let nh = vy;
        if (lsBrush === "raise") nh += lsBrushStrength * falloff * 0.35;
        else if (lsBrush === "lower") nh -= lsBrushStrength * falloff * 0.35;
        else if (lsBrush === "flatten") nh = vy + (pt.y - vy) * falloff * 0.4;
        else if (lsBrush === "smooth") nh = vy * 0.85 + pt.y * 0.15;
        lsHeights[i] = Number(nh.toFixed(3));
        posAttr.setY(i, lsHeights[i]);
      }
    }
    posAttr.needsUpdate = true;
    lsMesh3D.geometry.computeVertexNormals();
  }

  // escapeHtml is provided globally by studio_utils.js (loaded in <head>).

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initProStudioExtensions);
  } else {
    initProStudioExtensions();
  }

  
  // =========================================================================
  // X-RAY SDK 0.7 FULL PARITY MODULE — delegated to frontend/modules/sdk07_tab.js
  // =========================================================================
  let sdk07Tab = null;
  function sdk07TabInstance() {
    if (!sdk07Tab) {
      sdk07Tab = window.createStudioSdk07Tab({
        doc: document,
        fetch: window.fetch,
        escapeHtml: window.escapeHtml,
        studioBackendError: window.studioBackendError,
        switchTab: window.switchTab,
      });
    }
    return sdk07Tab;
  }
  window.loadSdk07ParityTab = async function () { return sdk07TabInstance().load(); };
  window.switchSdk07Sub = function (mode) { return sdk07TabInstance().switchSub(mode); };
  window.renderSdk07List = function () { return sdk07TabInstance().renderList(); };
  window.inspectSdk07Item = async function (idx) { return sdk07TabInstance().inspectItem(idx); };
  window.renderSdk07OverviewDashboard = function () { return sdk07TabInstance().renderOverviewDashboard(); };
  window.runSdk07ScriptValidator = async function () { return sdk07TabInstance().runValidator(); };


  // =====================================================================
  // URL PARAMS & AUTOMATED WEB UI QA HARNESS (window.runStudioWebQA)
  // =====================================================================
  function handleUrlParamsAndQA() {
    const params = new URLSearchParams(window.location.search);
    const reqTab = params.get("tab");
    if (reqTab && typeof window.switchTab === "function") {
      window.switchTab(reqTab);
      if (reqTab === "quests") window.loadQuestsAndTipsOverview?.();
      if (reqTab === "particles") window.studioParticlesPanel?.loadCatalog();
      if (reqTab === "sdk07" && typeof window.loadSdk07ParityTab === "function") window.loadSdk07ParityTab();
    }
    if ((params.get("qa_auto") === "1" || params.get("wait_sec")) && !window._qaAutoStarted) {
      window._qaAutoStarted = true;
      const waitParam = params.get("wait_sec");
      const holdImg = document.createElement("img");
      holdImg.src = waitParam
        ? `/api/qa_hold_until_done?timer_only=1&wait=${encodeURIComponent(waitParam)}&t=${Date.now()}`
        : `/api/qa_hold_until_done?t=${Date.now()}`;
      holdImg.style.cssText = "position:fixed;width:1px;height:1px;opacity:0;pointer-events:none;";
      document.body.appendChild(holdImg);
      if (params.get("qa_auto") !== "1") return;
      setTimeout(async () => {
        window.studioQuestGraphInternals?.setPersistDisabled(true); // QA mutations are not author work
        window.studioQuestGraphInternals?.setPersistReady(false);
        await window.loadQuestsAndTipsOverview?.();
        try {
          // Switch to Dialogs sub-tab and load dm_encrypted_pda (6 phrases)
          document.getElementById("qSubTabDialogs")?.click();
          const res = await fetch("/api/quests/dialog/dm_encrypted_pda");
          window.studioQuestGraphInternals.graphIdentity = { kind: "dialog", graph_id: "dm_encrypted_pda" };
          window.studioHistory?.clearKinds(["graph"]);
          window.studioQuestGraphInternals.currentLayoutMode = "serpentine";
          window.studioQuestGraphInternals.currentGraph = await res.json();
          const _qg = window.studioQuestGraphInternals;
          const _g = _qg.currentGraph;
          window.computeHierarchicalGraphLayout(_g.nodes || [], _g.edges || [], _qg.currentLayoutMode, window.snapCoordToGrid);
          _qg.selectedQuestNode = (_g.nodes && _g.nodes[0]) || null;
          window.renderBlueprintGraph?.();
          if (_qg.selectedQuestNode) await window.selectBlueprintNode(_qg.selectedQuestNode);

          const nEls = Array.from(document.querySelectorAll("#bpNodesContainer .bp-node"));
          const n0 = nEls[0], n1 = nEls[1], n2 = nEls[2], n3 = nEls[3], n4 = nEls[4], n5 = nEls[5];
          const results = {};

          const centerOf = (el) => {
            const r = el.getBoundingClientRect();
            return { x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2) };
          };
          const hasEdge = (f, t) => (window.studioQuestGraphInternals.currentGraph.edges || []).some((e) => e.from === f && e.to === t);

          // Test 1: Hold Left Mouse Button & Drag from OUT (phr_0) -> IN (phr_2)
          const p0Out = n0.querySelector(".bp-pin-hit-out");
          const p2In = n2.querySelector(".bp-pin-hit-in");
          const c0Out = centerOf(p0Out), c2In = centerOf(p2In);
          p0Out.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true, button: 0, clientX: c0Out.x, clientY: c0Out.y }));
          window.dispatchEvent(new MouseEvent("mousemove", { bubbles: true, clientX: Math.round((c0Out.x + c2In.x) / 2), clientY: Math.round((c0Out.y + c2In.y) / 2) }));
          const liveWireDuringDrag1 = Boolean(document.getElementById("bpLiveDragWire"));
          window.dispatchEvent(new MouseEvent("mousemove", { bubbles: true, clientX: c2In.x, clientY: c2In.y }));
          window.dispatchEvent(new MouseEvent("mouseup", { bubbles: true, button: 0, clientX: c2In.x, clientY: c2In.y }));
          results.test1_drag_out_to_in = liveWireDuringDrag1 && hasEdge("phr_0", "phr_2");

          // Test 2: Hold Left Mouse Button & Drag from OUT (phr_1) -> Drop on Target Node Bubble body (phr_4)
          const nEls2 = Array.from(document.querySelectorAll("#bpNodesContainer .bp-node"));
          const p1Out = nEls2[1].querySelector(".bp-pin-hit-out");
          const c1Out = centerOf(p1Out), c4Body = centerOf(nEls2[4].querySelector(".bp-node-header"));
          p1Out.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true, button: 0, clientX: c1Out.x, clientY: c1Out.y }));
          window.dispatchEvent(new MouseEvent("mousemove", { bubbles: true, clientX: c4Body.x, clientY: c4Body.y }));
          nEls2[4].dispatchEvent(new MouseEvent("mouseup", { bubbles: true, button: 0, clientX: c4Body.x, clientY: c4Body.y }));
          results.test2_drag_out_to_bubble = hasEdge("phr_1", "phr_4");

          // Test 3: Reverse Hold Left Mouse Button & Drag from IN (phr_5) -> OUT (phr_0)
          const nEls3 = Array.from(document.querySelectorAll("#bpNodesContainer .bp-node"));
          const p5In = nEls3[5].querySelector(".bp-pin-hit-in");
          const p0Out3 = nEls3[0].querySelector(".bp-pin-hit-out");
          const c5In = centerOf(p5In), c0Out3 = centerOf(p0Out3);
          p5In.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true, button: 0, clientX: c5In.x, clientY: c5In.y }));
          window.dispatchEvent(new MouseEvent("mousemove", { bubbles: true, clientX: c0Out3.x, clientY: c0Out3.y }));
          const liveWireReverse = Boolean(document.getElementById("bpLiveDragWire"));
          window.dispatchEvent(new MouseEvent("mouseup", { bubbles: true, button: 0, clientX: c0Out3.x, clientY: c0Out3.y }));
          results.test3_reverse_drag_in_to_out = liveWireReverse && hasEdge("phr_0", "phr_5");

          // Test 4: Two-Click Connection (Click OUT on phr_2, release, move, Click IN on phr_5)
          const nEls4 = Array.from(document.querySelectorAll("#bpNodesContainer .bp-node"));
          const p2Out = nEls4[2].querySelector(".bp-pin-hit-out");
          const p5In4 = nEls4[5].querySelector(".bp-pin-hit-in");
          const c2Out = centerOf(p2Out), c5In4 = centerOf(p5In4);
          p2Out.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true, button: 0, clientX: c2Out.x, clientY: c2Out.y }));
          window.dispatchEvent(new MouseEvent("mouseup", { bubbles: true, button: 0, clientX: c2Out.x, clientY: c2Out.y }));
          window.dispatchEvent(new MouseEvent("mousemove", { bubbles: true, clientX: c5In4.x, clientY: c5In4.y }));
          const liveWireTwoClick = Boolean(document.getElementById("bpLiveDragWire"));
          p5In4.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true, button: 0, clientX: c5In4.x, clientY: c5In4.y }));
          results.test4_twoclick_out_to_in = liveWireTwoClick && hasEdge("phr_2", "phr_5");

          // Test 5: Reverse Two-Click Connection (Click IN on phr_3, release, Click Node Bubble on phr_0)
          const nEls5 = Array.from(document.querySelectorAll("#bpNodesContainer .bp-node"));
          const p3In = nEls5[3].querySelector(".bp-pin-hit-in");
          const c3In = centerOf(p3In), c0Bubble = centerOf(nEls5[0].querySelector(".bp-node-header"));
          p3In.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true, button: 0, clientX: c3In.x, clientY: c3In.y }));
          window.dispatchEvent(new MouseEvent("mouseup", { bubbles: true, button: 0, clientX: c3In.x, clientY: c3In.y }));
          nEls5[0].dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true, button: 0, clientX: c0Bubble.x, clientY: c0Bubble.y }));
          results.test5_reverse_twoclick_in_to_bubble = hasEdge("phr_0", "phr_3");

          // Test 6: Click SVG Wire Hit-Path to Disconnect (phr_0 -> phr_3)
          const hitEl = document.querySelector('.bp-edge-hit[data-from="phr_0"][data-to="phr_3"]');
          hitEl?.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true }));
          results.test6_click_wire_disconnect = Boolean(hitEl) && !hasEdge("phr_0", "phr_3");

          // Test 7: Undo & Redo restores and reapplies the disconnect + 24px Grid Alignment check
          window.undoQuestOrDialogGraph();
          const undoRestored = hasEdge("phr_0", "phr_3");
          window.redoQuestOrDialogGraph();
          const redoRemoved = !hasEdge("phr_0", "phr_3");
          document.getElementById("btnSnapAllNodesToGrid")?.click();
          const allSnapped24 = (_qg.currentGraph.nodes || []).every((n) => n.x % 24 === 0 && n.y % 24 === 0);
          results.test7_undo_redo_and_grid24 = undoRestored && redoRemoved && allSnapped24;

          // Test 8: SDK Best Practices UI checks (Resizable textareas, Debug Console Input, Graph Softlock Validator, Zero Emojis in DOM)
          const allTextareasResizable = Array.from(document.querySelectorAll("#tab-quests textarea")).every((ta) => getComputedStyle(ta).resize !== "none");
          const consoleInputExists = Boolean(document.getElementById("v010ConsoleCmdInput"));
          const valRes = await window.validateCurrentStudioGraph();
          const bodyEmojis = (document.body.innerText || "").match(/[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}]/gu) || [];
          // Verify Quest Template dropdown options & Apply button on a task node
          window.studioQuestGraphInternals.activeSubTab = "tasks";
          const taskNode = { id: "esc_wolf_test_qa", title_en: "Initial Title" };
          let tplTestPassed = false;
          await window.selectBlueprintNode(taskNode);
          const tplSel = document.getElementById("qiTemplateSelect");
          const optTexts = tplSel ? Array.from(tplSel.options).map((o) => o.textContent.trim()).filter(Boolean) : [];
          if (tplSel && optTexts.length >= 5 && optTexts.some((t) => t.includes("Wolf"))) {
            tplSel.value = "wolf_carpark_box";
            document.getElementById("btnApplyQuestTpl")?.click();
            await new Promise((r) => setTimeout(r, 150));
            const titleVal = document.getElementById("qiTitleEn")?.value || "";
            tplTestPassed = titleVal.includes("Wolf");
          }
          results.test8_sdk_best_practices_ui = Boolean(allTextareasResizable && consoleInputExists && valRes && typeof valRes.error_count === "number" && bodyEmojis.length === 0 && tplTestPassed);

          // Test 9: Tab 2 (3D Map), Tab 3 (3D OGF Viewer), Tab 4 (.db0 Pack), Tab 5 (Handbook) Full Viewport & Zero-German Check
          window.switchTab("map");
          window.dispatchEvent(new Event("resize"));
          await new Promise((r) => setTimeout(r, 350));
          let sdk3dPlaceOk = false;
          if (typeof window.placeStudio3DObject === "function") {
            const pRes = await window.placeStudio3DObject({
              x: -146.5,
              y: -19.8,
              z: -145.2,
              section: "quest_case_01",
              mesh: "dynamics\\equipments\\quest\\box_black.ogf",
              category: "item"
            });
            await new Promise((r) => setTimeout(r, 250));
            const count3D = window.studioPlacementGroup3D ? window.studioPlacementGroup3D.children.length : 0;
            const gizmoOk = Boolean(window.transformControl && window.transformControl.object);
            sdk3dPlaceOk = Boolean(pRes && pRes.ok && count3D >= 1 && gizmoOk);
            if (pRes && pRes.ok && typeof window.deleteSelectedStudio3DObject === "function") {
              await window.deleteSelectedStudio3DObject();
            }
          }
          const mapCanvasEl = document.querySelector("#mapCanvas canvas");
          const mapRect = mapCanvasEl ? mapCanvasEl.getBoundingClientRect() : { width: 0, height: 0 };
          const mapParentRect = document.getElementById("mapCanvas")?.getBoundingClientRect() || { width: 0, height: 0 };
          results.test9_tab2_map_full_viewport = Boolean(
            mapRect.width >= mapParentRect.width - 4 &&
            mapRect.height >= mapParentRect.height - 4 &&
            mapRect.width > 700 &&
            sdk3dPlaceOk
          );

          window.switchTab("ogf");
          if (typeof window.searchOgfList === "function") await window.searchOgfList();
          if (typeof window.loadOgfModel === "function") {
            await window.loadOgfModel("dynamics/weapons/wpn_ak74/wpn_ak74.ogf");
          }
          await new Promise((r) => setTimeout(r, 400));
          const ogfCanvasEl = document.querySelector("#ogfCanvas canvas");
          const ogfRect = ogfCanvasEl ? ogfCanvasEl.getBoundingClientRect() : { width: 0, height: 0 };
          const ogfParentRect = document.getElementById("ogfCanvas")?.getBoundingClientRect() || { width: 0, height: 0 };
          const ogfInspText = document.getElementById("ogfInspector")?.innerText || "";
          const ogfTabText = document.getElementById("tab-ogf")?.innerText || "";
          results.test10_tab3_ogf_full_viewport_and_mesh = Boolean(
            ogfRect.width >= ogfParentRect.width - 4 &&
            ogfRect.height >= ogfParentRect.height - 4 &&
            ogfRect.width > 700 &&
            /19[,.]450/.test(ogfInspText) &&
            !/Modelle|Echte|suchen|Durchsuchen/i.test(ogfTabText)
          );

          window.switchTab("pack");
          await new Promise((r) => setTimeout(r, 150));
          const packText = document.getElementById("tab-pack")?.innerText || "";
          window.switchTab("howto");
          await new Promise((r) => setTimeout(r, 150));
          const howtoText = document.getElementById("tab-howto")?.innerText || "";
          results.test11_tab4_and_tab5_clean_en_ru = Boolean(
            packText.includes("Direct .db0 Mod Archive Builder") &&
            howtoText.includes("Keyboard & Mouse Shortcuts") &&
            !/Quell-Ordner|Modulare|Komplettes|Danksagungen/i.test(packText + " " + howtoText)
          );

          // Test 12: Verify all 8 user-reported Quest & 3D fixes in live Gecko DOM
          window.switchTab("quests");
          window.studioQuestGraphInternals.activeSubTab = "story";
          await window.loadCampaignGraph?.("tm_escape.ltx");
          await new Promise((r) => setTimeout(r, 250));
          const campLabels = Array.from(document.getElementById("qCampaignSelect")?.options || []).map((o) => o.textContent.trim());
          const noRawTmNames = campLabels.length >= 25 && campLabels.every((lbl) => !lbl.startsWith("tm_"));

          const beforeTplTitle = document.getElementById("qiTitleEn")?.value || "";
          const tplSel2 = document.getElementById("qiTemplateSelect");
          if (tplSel2 && tplSel2.options.length > 1) {
            tplSel2.selectedIndex = 1;
            tplSel2.dispatchEvent(new Event("change", { bubbles: true }));
          }
          const afterTplChangeOnly = document.getElementById("qiTitleEn")?.value || "";
          const templateWaitForApply = beforeTplTitle === afterTplChangeOnly;

          document.getElementById("btnAddQuestNode")?.click();
          await new Promise((r) => setTimeout(r, 350));
          const selCard = document.querySelector("#bpNodesContainer .bp-node.selected");
          const overlaps = (_qg.currentGraph.nodes || []).filter((n) => {
            if (!_qg.selectedQuestNode || n.id === _qg.selectedQuestNode.id) return false;
            return Math.abs((n.x || 0) - (window.studioQuestGraphInternals.selectedQuestNode.x || 0)) < 240 && Math.abs((n.y || 0) - (window.studioQuestGraphInternals.selectedQuestNode.y || 0)) < 95;
          });
          const newNodeNoOverlap = Boolean(selCard && window.studioQuestGraphInternals.selectedQuestNode && overlaps.length === 0);

          if (typeof window.spawnQuestTargetIn3DWorld === "function") {
            await window.spawnQuestTargetIn3DWorld();
          } else {
            document.getElementById("btnSpawnQuestItem3D")?.click();
            await new Promise((r) => setTimeout(r, 800));
          }
          const spawnBadgeTxt = document.getElementById("qiSpawnLvGvBadge")?.textContent || "";
          const spawnXYZWorked = spawnBadgeTxt.includes("LVID") && spawnBadgeTxt.includes("GVID");

          const zipRes = await window.exportSingleQuestMo2Zip?.();
          const singleMo2ZipWorked = Boolean(zipRes && zipRes.ok && String(zipRes.zip_filename || "").endsWith(".zip"));

          window.toggleQuestLogicGuideModal?.();
          const guideModalOpen = document.getElementById("questLogicGuideModal")?.style?.display === "flex";
          if (params.get("show_guide") !== "1") {
            window.toggleQuestLogicGuideModal?.();
          }

          results.test12_eight_user_fixes_verified = Boolean(
            noRawTmNames &&
            templateWaitForApply &&
            newNodeNoOverlap &&
            spawnXYZWorked &&
            singleMo2ZipWorked &&
            guideModalOpen
          );
          if (!results.test12_eight_user_fixes_verified) {
            results._t12_debug = { noRawTmNames, templateWaitForApply, newNodeNoOverlap, spawnXYZWorked, singleMo2ZipWorked, guideModalOpen };
          }

          // Test 13: Godot-Style Project Manager (project.anomaly) & In-Game Lua Spawn Generator UI Modal Playtest
          const projBtn = document.getElementById("btnV010ProjectMgr");
          projBtn?.click();
          await new Promise((r) => setTimeout(r, 450));
          const projModal = document.getElementById("v010ProjectModal");
          const projModalOpen = Boolean(projModal && projModal.style.display === "flex");
          document.getElementById("btnRegenLuaSpawn")?.click();
          await new Promise((r) => setTimeout(r, 350));
          document.getElementById("btnSaveProjManifest")?.click();
          await new Promise((r) => setTimeout(r, 350));
          const luaTxt = document.getElementById("txtLuaSpawnPreview")?.value || "";
          const luaPreviewValid = luaTxt.includes("alife_create") && luaTxt.includes("spawn_project_entities");
          if (params.get("show_project_modal") !== "1") {
            document.getElementById("btnCloseProjectModal")?.click();
          }
          results.test13_project_manager_and_lua_spawn_ui = Boolean(projBtn && projModalOpen && luaPreviewValid);

          // Test 14: Lua Placer in Tab 2 (Place 3D Object -> Click #btnLuaPlacerSim3D -> Real Lua 5.5 VM ALife Simulation -> Clean up)
          window.switchTab("map");
          await new Promise((r) => setTimeout(r, 350));
          const placedRes = await window.placeStudio3DObject?.({
            x: -145.75,
            y: -19.81,
            z: -144.25,
            rot_y: 135.0,
            section: "stalker_sim_ecolog",
            mesh: "actors\\stalker_ecologist\\stalker_ecolog.ogf",
            category: "npc",
            name: "qa_lua_placer_ecolog",
            story_id: "qa_lua_placer_ecolog_sid"
          });
          await new Promise((r) => setTimeout(r, 250));
          const simBtn3D = document.getElementById("btnLuaPlacerSim3D");
          simBtn3D?.click();
          await new Promise((r) => setTimeout(r, 550));
          const statusBadge3D = document.getElementById("lblLuaPlacerStatus3D")?.textContent || "";
          const luaPlacerPassed = Boolean(
            placedRes?.ok &&
            simBtn3D &&
            statusBadge3D.includes("PASS:") &&
            statusBadge3D.includes("0 reload duplicates")
          );
          if (placedRes?.ok && placedRes?.object?.id && params.get("keep_lua_demo") !== "1") {
            window.selectedStudioObjectId = placedRes.object.id;
            await window.deleteSelectedStudio3DObject?.();
            window.refreshPlacedObjectsForLevel?.(window.currentLevel || "l01_escape");
          }
          results.test14_lua_placer_3d_to_alife_vm = luaPlacerPassed;

          const endTab = params.get("tab") || "quests";
          window.switchTab(endTab);
          if (endTab === "ogf" && typeof window.loadOgfModel === "function") {
            await window.loadOgfModel("dynamics/weapons/wpn_ak74/wpn_ak74.ogf");
          }
          if (params.get("show_guide") === "1" && document.getElementById("questLogicGuideModal")?.style?.display !== "flex") {
            window.toggleQuestLogicGuideModal?.();
          }
          if (endTab === "map") {
            window.dispatchEvent(new Event("resize"));
            await new Promise((r) => setTimeout(r, 2500));
          } else {
            await new Promise((r) => setTimeout(r, 400));
          }

          // Paket AO: honest append -- a lost QA result must toast,
          // not vanish (was a silent raw fetch).
          await window.appendStudioLog?.("INFO",
            "QA_AUTO_RESULT:" + JSON.stringify(results),
            "QA_AUTO_RESULT:" + JSON.stringify(results), "qa_auto");
        } catch (err) {
          await window.appendStudioLog?.("ERROR",
            "QA_AUTO_ERROR:" + String(err && err.stack || err),
            "QA_AUTO_ERROR:" + String(err), "qa_auto");
        }
      }, 900);
    }
    const reqDrawer = params.get("drawer");
    if (reqDrawer === "landscape") {
      const d = document.getElementById("landscapeDrawer");
      if (d) d.style.display = "block";
    }
    // Wait until CFORM level 3D geometry is loaded before applying camera/grass/play QA params
    if (params.get("cam") || params.get("grass") === "1" || params.get("play") === "1") {
      let tries = 0;
      const pollTimer = setInterval(() => {
        tries++;
        const ready = typeof cformMeshes !== "undefined" && cformMeshes && cformMeshes[0] && window.mapCamera && window.mapControls;
        if (ready || tries > 35) {
          clearInterval(pollTimer);
          const camStr = params.get("cam");
          if (camStr && window.mapCamera && window.mapControls) {
            const nums = camStr.split(",").map(Number);
            if (nums.length >= 6) {
              window.mapCamera.position.set(nums[0], nums[1], nums[2]);
              window.mapControls.target.set(nums[3], nums[4], nums[5]);
              window.mapControls.update();
            }
          }
          if (params.get("grass") === "1" && typeof window.toggleRealTexturesAndGrass === "function") {
            window.toggleRealTexturesAndGrass(true);
          }
          if (params.get("play") === "1") {
            window.showStudioToast?.(
              "Play-in-Engine UI was removed in v0.2. Use the standalone live-engine smoke CLI for engine tests.",
              true);
          }
        }
      }, 150);
    }
  }

  window.runStudioWebQA = function () {
    const workspaces = Array.from(document.querySelectorAll(".workspace"));
    const visibleWorkspaces = workspaces.filter((w) => getComputedStyle(w).display !== "none");
    const navBtns = Array.from(document.querySelectorAll(".nav-btn"));
    const canvas = document.getElementById("mapCanvas");
    const rect = canvas ? canvas.getBoundingClientRect() : { width: 0, height: 0 };
    return {
      ok: visibleWorkspaces.length === 1 && navBtns.length === 8,
      totalWorkspaces: workspaces.length,
      visibleWorkspaceCount: visibleWorkspaces.length,
      activeWorkspaceId: visibleWorkspaces[0] ? visibleWorkspaces[0].id : null,
      navButtonsCount: navBtns.length,
      navButtonLabels: navBtns.map((b) => b.textContent.trim()),
      mapCanvasSize: { width: Math.round(rect.width), height: Math.round(rect.height) },
      hasEdenToolbar: !!document.getElementById("btnToggleDirector"),
      hasLandscapeToolbar: !!document.getElementById("btnToggleLandscape"),
      hasLandscapeDrawer: !!document.getElementById("landscapeDrawer"),
    };
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => setTimeout(handleUrlParamsAndQA, 200));
  } else {
    setTimeout(handleUrlParamsAndQA, 200);
  }

})();
