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
    if (typeof window.createProTabNav !== "function") return;
    if (!window.studioProTabNav) {
      window.studioProTabNav = window.createProTabNav({
        window,
        document,
        onSwitch: (tabId) => {
          if (tabId === "quests") window.loadQuestsAndTipsOverview?.();
          if (tabId === "particles") window.studioParticlesPanel?.loadCatalog();
          if (tabId === "sdk07" && typeof window.loadSdk07ParityTab === "function") {
            window.loadSdk07ParityTab();
          }
        },
        getMapCanvas: () => document.getElementById("mapCanvas"),
        getMapRenderer: () => window.mapRenderer,
        getMapCamera: () => window.mapCamera,
        getMapControls: () => window.mapControls,
        getMapScene: () => window.mapScene,
        showToast: (msg, isWarn) => window.showStudioToast?.(msg, isWarn),
        warn: (...args) => console.warn(...args),
      });
    }
    window.studioProTabNav.install();
  }

  function activateProTab(tabId) {
    if (typeof window.studioProTabNav?.activate === "function") {
      window.studioProTabNav.activate(tabId);
    } else if (typeof window.switchTab === "function") {
      window.switchTab(tabId);
    }
  }

  function appendProWorkspace(id, html) {
    const el = document.createElement("div");
    el.id = id;
    el.className = "workspace";
    el.innerHTML = html;
    document.body.appendChild(el);
    return el;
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
    const templates = typeof window.createProTabTemplates === "function"
      ? window.createProTabTemplates()
      : null;
    const reference = typeof window.createProTabReference === "function"
      ? window.createProTabReference()
      : null;
    if (!templates || !reference) {
      console.warn("[studio_pro_tabs] pro tab template modules not loaded; skipping pro tab injection");
      return;
    }
    appendProWorkspace("tab-quests", templates.questsTab());
    appendProWorkspace("tab-particles", templates.particlesTab());
    appendProWorkspace("tab-howto", reference.howtoTab());
    appendProWorkspace("tab-sdk07", reference.sdk07Tab());

    // Global Keyboard Shortcuts Modal (Shortcut: H or ?)
    const modalEl = document.createElement("div");
    modalEl.id = "shortcutsModal";
    modalEl.style.cssText = "display:none;position:fixed;inset:0;background:rgba(5,8,15,0.82);z-index:9999;align-items:center;justify-content:center;padding:20px;";
    modalEl.innerHTML = reference.shortcutsModal();
    document.body.appendChild(modalEl);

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
  // Campaign state, 3D rebuilding, the entity inspector and per-level syncing
  // live in frontend/modules/eden_editor.js (M2.3 slice 27). This thin builder
  // installs the configured instance; the module owns all Eden behavior.
  let edenEditor = null;

  function injectArmaEdenToolbar() {
    if (typeof window.createStudioEdenEditor !== "function") return;
    if (!window.studioEdenEditor) {
      window.studioEdenEditor = window.createStudioEdenEditor({
        window,
        document,
        getLevel: getCurrentLevel,
        getScene: get3DScene,
        getCamera: get3DCamera,
        getControls: get3DControls,
        fetchJson: (url, init) => (window.studioFetchJson
          ? window.studioFetchJson(url, init)
          : fetch(url, init)),
        toast: (msg, isWarn) => (window.showStudioToast || console.error)(msg, isWarn),
        escapeHtml,
      });
    }
    window.studioEdenEditor.inject();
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
  // URL routing, the QA hold/boot and the 14-step browser QA flow live in
  // frontend/modules/studio_web_qa.js (M2.3 slice 27). This thin builder
  // installs the configured instance; the module owns all QA behavior.
  let studioWebQa = null;

  function getStudioWebQa() {
    if (typeof window.createStudioWebQa !== "function") return null;
    if (!studioWebQa) {
      studioWebQa = window.createStudioWebQa({
        runtime: window,
        document,
        fetch,
        timers: { setTimeout, setInterval, clearInterval },
        URLSearchParams,
        getComputedStyle,
      });
    }
    return studioWebQa;
  }

  function handleUrlParamsAndQA() {
    getStudioWebQa()?.handleUrlParamsAndQA();
  }

  window.runStudioWebQA = function () {
    const qa = getStudioWebQa();
    return qa ? qa.runStudioWebQA() : { ok: false, error: "studio_web_qa module not loaded" };
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => setTimeout(handleUrlParamsAndQA, 200));
  } else {
    setTimeout(handleUrlParamsAndQA, 200);
  }

})();
