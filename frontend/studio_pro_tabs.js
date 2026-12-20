/* =========================================================================
   ANOMALY STUDIO 1.5.3 — CORE & EXPERIMENTAL WORKSPACES
   ========================================================================= */
(function () {
  "use strict";

  let questsOverview = null;
  let currentGraph = { nodes: [], edges: [], campaign: "" };
  // Paket L: whole-graph persistence.  Identity = which persisted
  // graph the canvas currently shows (quest:<campaign file|custom>
  // or dialog:<dialog id>) in the active project.  Persistence is
  // armed only after a load/restore baseline is set, so opening a
  // campaign/dialog never overwrites its saved graph with the fresh
  // one; every later edit (render, drag end, undo/redo restore)
  // re-saves debounced, signature-guarded.
  let _graphIdentity = { kind: "quest", graph_id: "custom" };
  let _graphPersistReady = false;
  let _graphPersistDisabled = false; // QA harness: never persist
  let _graphPersistSignature = "";
  let _graphPersistTimer = null;
  let _graphPersistChain = Promise.resolve();
  let _graphPersistErrorSignature = "";
  let selectedQuestNode = null;
  let loadscreenTips = [];
  let selectedTip = null;
  let particlesData = { total: 0, categories: [], particles: [] };
  let selectedParticle = null;

  let rulerActive = false;
  let rulerPoints = [];
  let rulerGroup = null;
  // Paket AI: the last two window.prompt flows (camera bookmark,
  // mod-archive export) are gone.  The validation cores below are
  // pure so tests can execute them under Node; they mirror the
  // backend sanitizers exactly instead of guessing what will be
  // written (quest_logic_service.build_moddb_addon_zip +
  // path_security.sanitize_component).
  const CAM_BOOKMARK_MAX = 100;
  const CAM_BOOKMARK_NAME_MAX = 80;

  function cameraBookmarkSanitizeList(parsed) {
    if (!Array.isArray(parsed)) return [];
    const seen = new Set();
    const out = [];
    for (const b of parsed) {
      if (!b || typeof b.name !== "string") continue;
      const name = b.name.trim().replace(/\s+/g, " ");
      if (!name || name.length > CAM_BOOKMARK_NAME_MAX) continue;
      if (!Array.isArray(b.pos) || b.pos.length !== 3
          || !b.pos.every(Number.isFinite)) continue;
      if (!Array.isArray(b.target) || b.target.length !== 3
          || !b.target.every(Number.isFinite)) continue;
      const key = name.toLowerCase();
      if (seen.has(key)) continue;
      seen.add(key);
      out.push({ name, pos: b.pos.slice(), target: b.target.slice() });
      if (out.length >= CAM_BOOKMARK_MAX) break;
    }
    return out;
  }

  function cameraBookmarkValidateName(raw, existingNames) {
    const name = String(raw || "").trim().replace(/\s+/g, " ");
    if (!name) {
      return { ok: false,
        error: "Bookmark name is empty -- type one first. Nothing was saved." };
    }
    if (name.length > CAM_BOOKMARK_NAME_MAX) {
      return { ok: false,
        error: `Bookmark name is ${name.length} characters (max ${CAM_BOOKMARK_NAME_MAX}). Nothing was saved.` };
    }
    if ((existingNames || []).some(
        (n) => String(n).toLowerCase() === name.toLowerCase())) {
      return { ok: false,
        error: `A camera bookmark named "${name}" already exists -- pick another name or delete the old one. Nothing was overwritten.` };
    }
    if ((existingNames || []).length >= CAM_BOOKMARK_MAX) {
      return { ok: false,
        error: `Already ${CAM_BOOKMARK_MAX} camera bookmarks -- delete one first. Nothing was saved.` };
    }
    return { ok: true, name };
  }

  function modArchiveSanitizeName(raw) {
    // Mirror of build_moddb_addon_zip safe_name, minus its
    // empty-string fallback: the panel refuses emptiness itself.
    return String(raw || "").trim()
      .replace(/[^A-Za-z0-9_\-]+/g, "_").replace(/^_+|_+$/g, "");
  }

  function modArchiveSanitizeVersion(raw) {
    // Mirror of sanitize_component(version, fallback="1.0.0")
    // after the backend's (version or "1.0.0").strip().
    let text = String(raw || "").trim() || "1.0.0";
    text = text.replace(/\\/g, "/").split("/").pop().trim();
    text = text.replace(/[^A-Za-z0-9._-]+/g, "_").replace(/^[._]+|[._]+$/g, "");
    if (!text || text === "." || text === "..") return "1.0.0";
    return text.slice(0, 128);
  }

  function modArchiveValidateInput(nameRaw, versionRaw, authorRaw) {
    const modName = String(nameRaw || "").trim();
    if (!modName) {
      return { ok: false,
        error: "Mod archive name is empty -- enter one. Nothing was exported." };
    }
    if (modName.length > 128) {
      return { ok: false,
        error: `Mod archive name is ${modName.length} characters (backend max 128). Nothing was exported.` };
    }
    const author = String(authorRaw || "").trim();
    if (author.length > 4096) {
      return { ok: false,
        error: `Author is ${author.length} characters (backend max 4096). Nothing was exported.` };
    }
    const safeName = modArchiveSanitizeName(modName)
      || "Anomaly_Studio_Addon";
    const version = modArchiveSanitizeVersion(versionRaw);
    return {
      ok: true, modName, safeName, version, author,
      zipFilename: `${safeName}_v${version}.zip`,
      sanitized: safeName !== modName
        || version !== (String(versionRaw || "").trim() || "1.0.0"),
      authorDefaulted: !author,
    };
  }

  let cameraBookmarks = (() => {
    try {
      return cameraBookmarkSanitizeList(
        JSON.parse(localStorage.getItem("anomaly_cam_bookmarks_v1") || "[]"));
    } catch (e) {
      return [];
    }
  })();

  function persistCameraBookmarks() {
    try {
      localStorage.setItem(
        "anomaly_cam_bookmarks_v1", JSON.stringify(cameraBookmarks));
      return true;
    } catch (e) {
      return false;
    }
  }

  // Paket AI: mod-archive export panel instead of a window.prompt
  // with hardcoded version/author.  Preview shows the exact zip
  // filename the backend will write under exports/ (sanitizing
  // announced), empty/overlong names are refused before any
  // request, the export button is disabled while running (a
  // double-click used to race two exports onto the same file),
  // and network/JSON failures land in the status line instead of
  // an unhandled rejection with no feedback.
  function ensureModArchivePanel() {
    let panel = document.getElementById("modArchivePanel");
    if (panel) return panel;
    panel = document.createElement("div");
    panel.id = "modArchivePanel";
    panel.style.cssText = "display:none;position:fixed;inset:0;z-index:100000;"
      + "background:rgba(2,6,16,0.72);align-items:center;justify-content:center;";
    panel.innerHTML = `
      <div style="background:#202326;border:1px solid #7d8a5f;border-radius:10px;
                  padding:16px 18px;width:min(480px,92vw);color:#e9e7de;
                  display:flex;flex-direction:column;gap:8px;">
        <div id="lblModArchiveTitle" style="font-weight:700;font-size:14px;color:#a9b287;">Export All Custom (.zip)</div>
        <div id="lblModArchiveDesc" style="font-size:11px;color:#a3a49b;">
          Packages all custom quests, dialogs, string tables and 3D
          spawns into a Mod Organizer 2 / ModDB ready .zip under
          <code>exports/</code> (local only, then downloaded).
          An existing archive with the same filename is replaced.
        </div>
        <label style="font-size:11px;color:#bdbcb2;">Mod archive name
          <input type="text" id="inpModArchiveName" class="search-box" maxlength="128"
                 value="Anomaly_153_Custom_Quest_Mod"
                 style="width:100%;padding:5px 6px;font-size:12px;margin-top:3px;box-sizing:border-box;">
        </label>
        <label style="font-size:11px;color:#bdbcb2;">Version
          <input type="text" id="inpModArchiveVersion" class="search-box" maxlength="128"
                 value="1.0.0"
                 style="width:100%;padding:5px 6px;font-size:12px;margin-top:3px;box-sizing:border-box;">
        </label>
        <label style="font-size:11px;color:#bdbcb2;">Author (readme / meta.ini)
          <input type="text" id="inpModArchiveAuthor" class="search-box" maxlength="4096"
                 value="EternalPain"
                 style="width:100%;padding:5px 6px;font-size:12px;margin-top:3px;box-sizing:border-box;">
        </label>
        <div id="lblModArchivePreview" style="font-size:11px;color:#a3a49b;font-family:monospace;"></div>
        <div id="lblModArchiveStatus" style="font-size:11px;color:#bdbcb2;"></div>
        <div style="display:flex;gap:8px;justify-content:flex-end;">
          <button type="button" class="btn" id="btnModArchiveClose" style="padding:5px 10px;font-size:12px;">Close</button>
          <button type="button" class="btn primary" id="btnModArchiveExport" style="padding:5px 10px;font-size:12px;">Export .zip</button>
        </div>
      </div>`;
    document.body.appendChild(panel);

    const inpName = panel.querySelector("#inpModArchiveName");
    const inpVersion = panel.querySelector("#inpModArchiveVersion");
    const inpAuthor = panel.querySelector("#inpModArchiveAuthor");
    const preview = panel.querySelector("#lblModArchivePreview");
    const status = panel.querySelector("#lblModArchiveStatus");
    const exportBtn = panel.querySelector("#btnModArchiveExport");
    const validate = () => modArchiveValidateInput(
      inpName.value, inpVersion.value, inpAuthor.value);
    const refreshPreview = () => {
      const v = validate();
      preview.textContent = v.ok
        ? `Will write exports/${v.zipFilename}`
          + (v.sanitized ? " (name/version sanitized to this form)" : "")
          + (v.authorDefaulted
            ? " -- author empty, backend default author is used" : "")
        : v.error;
    };
    panel._refreshModArchivePreview = refreshPreview;
    [inpName, inpVersion, inpAuthor].forEach((el) =>
      el.addEventListener("input", refreshPreview));
    const close = () => { panel.style.display = "none"; };
    panel.querySelector("#btnModArchiveClose")
      .addEventListener("click", close);
    panel.addEventListener("click", (ev) => {
      if (ev.target === panel) close();
    });
    panel.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape") close();
    });
    exportBtn.addEventListener("click", async () => {
      const v = validate();
      if (!v.ok) {
        status.textContent = v.error;
        status.style.color = "#d29a86";
        return;
      }
      exportBtn.disabled = true;
      status.textContent = "Exporting…";
      status.style.color = "#bdbcb2";
      try {
        const res = await fetch("/api/quests/export_mod", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(panel._buildPayload
            ? panel._buildPayload(v)
            : {
              mod_name: v.modName,
              version: v.version,
              author: v.author,
              include_loadscreen: true,
            }),
        });
        const out = await res.json().catch(() => ({}));
        if (!res.ok || !out.ok || !out.download_url) {
          throw new Error(out.error || `HTTP ${res.status}`);
        }
        const a = document.createElement("a");
        a.href = out.download_url;
        a.download = out.zip_filename;
        document.body.appendChild(a);
        a.click();
        a.remove();
        const warnings = Array.isArray(out.warnings) ? out.warnings : [];
        if (panel._onExported) panel._onExported(out, warnings);
        const fileCount = Array.isArray(out.included_files)
          ? out.included_files.length : 0;
        status.textContent =
          `Created exports/${out.zip_filename} (${out.size_bytes} bytes, `
          + `${fileCount} included file(s)).`
          + (warnings.length
            ? ` Warnings: ${warnings.join("; ")}` : "");
        status.style.color = warnings.length ? "#d6a055" : "#a9b287";
        (window.showStudioToast || console.log)(
          `Local mod archive created: exports/${out.zip_filename} `
          + `(${out.size_bytes} bytes, ${fileCount} file(s))`
          + (warnings.length
            ? `\nWarnings: ${warnings.join("; ")}` : ""),
          warnings.length > 0);
      } catch (err) {
        status.textContent =
          `Mod archive export failed: ${err.message || err}. `
          + "Nothing was downloaded.";
        status.style.color = "#d29a86";
        (window.showStudioToast || console.error)(
          `Mod archive export failed: ${err.message || err}`, true);
      } finally {
        exportBtn.disabled = false;
      }
    });
    refreshPreview();
    return panel;
  }

  function openModArchivePanel() {
    const panel = ensureModArchivePanel();
    panel._buildPayload = null;
    panel._onExported = null;
    panel.querySelector("#lblModArchiveTitle").textContent =
      "Export All Custom (.zip)";
    panel.querySelector("#lblModArchiveDesc").textContent =
      "Packages all custom quests, dialogs, string tables and 3D "
      + "spawns into a Mod Organizer 2 / ModDB ready .zip under "
      + "exports/ (local only, then downloaded). An existing "
      + "archive with the same filename is replaced.";
    panel.querySelector("#inpModArchiveName").value =
      "Anomaly_153_Custom_Quest_Mod";
    panel.style.display = "flex";
    panel._refreshModArchivePreview?.();
    const inp = panel.querySelector("#inpModArchiveName");
    inp.focus();
    inp.select();
  }

  // Paket AJ: single-quest export reuses this panel so name,
  // version and author are editable with the same live preview
  // and validation instead of hardcoded 1.0.0/EternalPain.
  window.openSingleQuestExportPanel = function (opts) {
    const panel = ensureModArchivePanel();
    panel._buildPayload = opts.buildPayload;
    panel._onExported = opts.onExported || null;
    panel.querySelector("#lblModArchiveTitle").textContent =
      `Export Single Quest (.zip): ${opts.questId}`;
    panel.querySelector("#lblModArchiveDesc").textContent =
      "Packages only this quest (plus its string table and "
      + "custom 3D spawns) into a Mod Organizer 2 / ModDB ready "
      + ".zip under exports/ (local only, then downloaded). "
      + "An existing archive with the same filename is replaced.";
    panel.querySelector("#inpModArchiveName").value = opts.modName;
    panel.querySelector("#lblModArchiveStatus").textContent = "";
    panel.style.display = "flex";
    panel._refreshModArchivePreview?.();
    const inp = panel.querySelector("#inpModArchiveName");
    inp.focus();
    inp.select();
  };

  function get3DScene() { return window.mapScene || (typeof mapScene !== "undefined" ? mapScene : null); }
  function get3DCamera() { return window.mapCamera || (typeof mapCamera !== "undefined" ? mapCamera : null); }
  function get3DControls() { return window.mapControls || (typeof mapControls !== "undefined" ? mapControls : null); }
  function getCurrentLevel() { return window.currentLevelName || (typeof currentLevel !== "undefined" ? currentLevel : "l01_escape"); }

  function initProStudioExtensions() {
    injectStylesheet();
    injectHeaderTabs();
    injectWorkspacePanels();
    inject3DProToolbar();
    injectArmaEdenToolbar();
    injectLandscapeToolbarAndDrawer();
    setupShiftDragBoxSelection();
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
    if (!tabsBar || document.getElementById("tabBtnQuests")) return;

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
      const idx = allIds.indexOf(tabId);
      const btns = document.querySelectorAll(".nav-btn");
      if (idx >= 0 && btns[idx]) btns[idx].classList.add("active");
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
      if (tabId === "quests" && !questsOverview) loadQuestsAndTipsOverview();
      if (tabId === "particles" && (!particlesData.particles || !particlesData.particles.length)) loadParticlesCatalog();
      if (tabId === "sdk07" && typeof window.loadSdk07ParityTab === "function") window.loadSdk07ParityTab();
      window.dispatchEvent(new Event("resize"));
    };
  }

  function activateProTab(tabId) {
    if (typeof window.switchTab === "function") window.switchTab(tabId);
  }

  function injectWorkspacePanels() {
    if (document.getElementById("tab-quests")) return;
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
              <h3 style="font-size:16px;color:#8ab8b8;margin:0;">Ladebildschirm-Texte & Tipps Editor (ui_st_loadscreen.xml)</h3>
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
          <div style="color:var(--muted);font-size:12px;">Select a storyline/quest, dialog, or loadscreen tip on the left to edit nodes, transitions, and strings (EN / RU).</div>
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
    // TAB 7: STEP-BY-STEP HOW-TO GUIDE & NEXT STEPS ROADMAP (DE / EN / RU)
    // =====================================================================
    const pHowto = document.createElement("div");
    pHowto.id = "tab-howto";
    pHowto.className = "workspace";
    pHowto.innerHTML = `
      <div style="flex:1;overflow-y:auto;padding:24px 36px;background:#1d2123;color:#e9e7de;line-height:1.65;">
        <div style="max-width:1040px;margin:0 auto;">
          <h1 style="color:#8ab8b8;font-size:24px;margin-bottom:6px;">S.T.A.L.K.E.R. Anomaly 1.5.3 Studio — Complete Handbook & Workflow Guide (EN / RU)</h1>
          <p style="color:#a3a49b;font-size:13px;margin-bottom:20px;"><b>Open Source (MIT License) · Early Alpha / Tech Demo (<code>v0.1.1-alpha</code>)</b> · Built for <b>S.T.A.L.K.E.R. Anomaly 1.5.3 (64-bit Monolith Engine)</b> · Local execution with direct <code>.db0</code> and Mod Organizer 2 (<code>.zip</code>) export.</p>

          <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:16px;margin-bottom:24px;">
            <div style="background:#202326;border:1px solid #292d30;border-radius:8px;padding:16px;">
              <h3 style="color:#a9b287;font-size:15px;margin-top:0;">Tab 2 — 3D World & Eden Placement</h3>
              <ul style="font-size:13px;padding-left:18px;margin:8px 0;">
                <li><b>Camera Controls:</b> Left-click orbit, Ctrl/Cmd+left-drag pan, scroll wheel zoom, <code>Arrow Keys + PgUp/PgDn</code> for free flight, or Eden-style: <b>hold right mouse button</b> to look around with the mouse while <code>WASD</code> flies and <code>Q/E</code> sink/rise (Shift = fast). Without RMB held, W/E/S/Q keep their gizmo/director meanings. While a level loads, the inspector shows the phase, elapsed time and pending textures, and <b>Cancel load</b> stops the level-data download (texture builds already started on the server may finish in the background and are discarded; Save stays blocked until a level loads successfully). Camera bookmarks: type a name next to <b>Kamera-Pos</b> and click <b>Save view</b> (Enter works too; duplicate names are refused, nothing is overwritten), pick an entry to jump there, <b>Delete view</b> removes the selected one -- stored in this browser only. The <b>History</b> panel in the right inspector lists every undo/redo step (placed objects, spawns, graph, visuals) -- click an entry to jump straight there; if a step in between refuses, the toast says how many of the requested steps were applied.</li>
                <li><b>Place Object:</b> Pick a <b>Quick-Spawn Preset</b> at the top, click <b>Place Object</b>, and click directly on the 3D terrain (automatic AI node lookup for LVID/GVID).</li>
                <li><b>Multi-Select & Ruler:</b> <code>Shift + Left-Drag</code> draws a marquee selection box; <code>3D Ruler</code> measures distances in meters; <code>Ctrl+Z / Ctrl+Y</code> provides <b>200-step Undo/Redo</b>.</li>
                <li><b>View modes & gizmo axes:</b> <b>Layers & Visibility</b> has <b>Wireframe (Alt+W)</b> and <b>Plain (no textures)</b> -- plain hides textures on level geometry, spawn OGFs and placed objects (flat colours, terrain vertex colours) so shapes stay readable; markers/rings keep their colours and switching back restores the exact textures. The <b>Gizmo: World/Local</b> select switches the transform gizmo between map axes and the selected object's own rotated axes (scale is always local); the choice is remembered in this browser.</li>
                <li><b>In-Editor Play Mode:</b> Click <b>Play Here (F5)</b> for first-person walkthrough with flashlight (<code>F</code>), Geiger counter & compass.</li>
              </ul>
            </div>

            <div style="background:#202326;border:1px solid #292d30;border-radius:8px;padding:16px;">
              <h3 style="color:#8ab8b8;font-size:15px;margin-top:0;">Tab 1 — Story, Dialog & Quest Builder</h3>
              <ul style="font-size:13px;padding-left:18px;margin:8px 0;">
                <li>Open Tab <b>1. Story, Dialog & Quest Builder</b>.</li>
                <li>Select a campaign at the top left, or <b>Custom graph</b> for your own nodes without a campaign. Your saved graph per campaign/dialog/custom canvas is restored on load; <b>Reset Graph…</b> returns it to the fresh config state (asks first, keeps a backup, Ctrl+Z undoes).</li>
                <li>Click any node in the <b>visual node graph</b>: The right inspector shows the live <b>Quest Title & Description (EN / RU)</b>, preconditions (<code>condlist</code>), rewards (<code>on_complete</code>), and linked dialogs.</li>
                <li><b>Export All Custom (.zip)</b> (quest toolbar) opens a panel -- set mod archive name, version and author and check the preview line (exact <code>exports/&lt;name&gt;_v&lt;version&gt;.zip</code> filename, sanitizing announced) before exporting; an existing archive with the same filename is replaced, warnings are shown in the panel, and a failed export says so instead of downloading nothing silently.</li>
                <li><b>Item Cloner</b> (quest toolbar) opens a panel -- pick a verified quest-item template, set the new section ID and inventory display name, and check the preview line (exact section and <code>inv_name = st_&lt;section&gt;_name</code> string id) before cloning. Cloning an existing section ID replaces that custom item, and the result line says so.</li>
                <li><b>Honest failures:</b> if graph autosave or live validation cannot reach the backend, the toast/badge say so (<b>Validation: unavailable</b> is not an OK) and both retry on the next edit -- a failed save never silently stops later saves. Copy buttons (console log, Lua script, quest snippets, launch command) only claim "copied" after the clipboard write really succeeded. Destructive actions ask in an in-app dialog (Cancel is focused, Esc cancels). If a campaign/dialog graph, quest-node/template/tip save, quest-item spawn, particle preset, Zone Director save or landscape step fails, the status line/toast names the backend error and nothing is claimed saved; a failed graph load keeps the previous graph (and its identity) instead of showing an empty canvas. Zone Director entities placed without a mounted <code>level.ai</code> get LVID/GVID 0 (no AI ids) -- never invented ids. The same rule covers the level overview, OGF/LTX lists, quest overview/presets, particle catalog, settings folder/mod lists, Spawn &amp; Load Check, Lua placer simulation/regeneration and .db0 export: a backend error is named as one and never dressed up as an empty list, a zero count, a PASS or a stuck "Compiling..." -- and the project badge shows "Project: ?" instead of a possibly stale project name. A failed settings check at startup does not open the first-run wizard as if nothing were configured, a failed custom-OGF import or SDK07 inspect says so instead of doing nothing / keeping the previous item on screen, console-log outages toast once (shown logs may be stale) and unrecorded log entries are named, a failed undo-history seed is toasted, failed level atlas/splat textures toast once per load instead of only logging to the browser console, and the Play-mode HUD clears its AI node instead of keeping a stale id. Placed-object list refreshes, gizmo transforms (rolled back on failure), placed-object delete and quest 3D picks name backend/network failures instead of keeping stale objects, a diverged position or a silent click; the 3D-grass toggle names why it turned itself back off; failed spawn 3D models and model textures toast once instead of only logging to the browser console. A level that loads without <code>level.geom</code>/<code>level.ai</code> says so in the meta line (plain CFORM buildings / empty AI overlay, sampled AI points counted), and a backend/network failure of those overlays toasts instead of reading as missing data; corrupt saved particle presets are named instead of silently vanishing; a meta-autosave whose browser backup cannot be written still saves to the backend and says the backup failed; the quest bind dropdown names its 400-spawn cap and always keeps the bound spawn selectable. If browser storage is blocked/full, preferences (language, inspector width, Play-in-Engine launch choices, gizmo world/local) apply to the session only and a toast says so instead of the UI failing to start. Play-in-Engine only claims the teleport hook is synchronized when the MO2 live-mod sync really succeeded -- a failed sync (read-only MO2 folder, missing <code>modlist.txt</code>) is named and the launch is refused instead of starting into a stale hook; failed placed-object/ghost models toast once instead of silently staying wireframe cages/rings, and a refused pointer lock in Play mode says to drag-look instead; if the browser refuses Play-mode audio, a toast says the geiger/flashlight sounds stay silent, and a failing tab-switch handler names its fallback. A corrupt game-graph GVID index, a corrupt legacy spawn-claim file (excluded from export, owner unknown), a corrupt project autosave (counts flagged, not shown as 0) and a corrupt VFS mount marker (named remount) are reported instead of silently degrading. The same goes for a corrupt legacy spawn claim on level load (legacy cache excluded, owner unknown), corrupt custom quest-template / quest-item stores and a corrupt project manifest: they are named in the UI and saving/cloning/deleting/bundling refuses instead of overwriting them with an empty or default state.</li>
                <li>Under <b>Loadscreen Tips</b> you can edit the loadscreen strings from the mounted configs (<code>ls_header</code>, <code>ls_tip_1</code> ..) or add custom tips; the badge shows the real count.</li>
              </ul>
            </div>

            <div style="background:#202326;border:1px solid #292d30;border-radius:8px;padding:16px;">
              <h3 style="color:#8ab8b8;font-size:15px;margin-top:0;">Placed-Object Groups (Tab 2)</h3>
              <ul style="font-size:13px;padding-left:18px;margin:8px 0;">
                <li><b>Multi-select:</b> Ctrl/Cmd+click (or Shift+click) in the placed-objects list, then <b>Set Group</b> assigns all selected at once and <b>Move Selected</b> shifts all by a ΔX/ΔY/ΔZ delta, <b>Rotate Selected</b> turns all around their selection centre by Δ° (height unchanged, each yaw turns too), <b>Align Selected</b> (at least 2) sets all to the same X/Y/Z coordinate of their object origin (selection min, mean or max -- origin, not mesh edge), <b>Distribute Selected</b> (at least 3) spaces them evenly along that axis between the current extremes (endpoints stay), <b>Duplicate Selected</b> copies all by the Move Δ offset, <b>Array Selected</b> creates N additional copies of each selected object stepped by the Move Δ values (rows of posts/lamps/crates; copies keep group/rotation, <code>story_id</code> is cleared and AI ids are rebound per copy), <b>Copy Selected</b> (Ctrl+C) snapshots the selection into a clipboard that survives a level switch and a browser restart (stored in this browser only; <code>story_id</code> is never stored) and <b>Paste</b> (Ctrl+V) inserts it into the current level offset by the Move Δ values (fresh ids/names, <code>story_id</code> cleared, AI ids rebound at the paste position -- clipboard AI ids are never reused, and the toast says how many got no fresh AI ids without a mounted <code>level.ai</code>), <b>Select All</b> (Ctrl+A) selects the placed objects matching the search/group filter, and <b>Delete Selected</b> removes all (atomic, one undo step each; locked groups refuse). Hovering a placed object or spawn in 3D shows its name and an amber ring; the primary selection is green, other multi-selected objects are violet, and <b>F</b> frames the whole selection. Scale needs a single selection and is <b>editor-only</b>: the engine spawn (<code>alife_create</code>) carries position/angle only, there is no scale in <code>all.spawn</code>/Lua -- a scaled object spawns at scale 1 in-game. The placement panel and the export warn with the exact count; no multi-scale is offered for the same reason.</li>
                <li><b>AI-Node Snap:</b> enable <b>AI-Node Snap (G)</b> in the map toolbar, then <b>Ground (G)</b> moves the selected placed object/spawn exactly onto the nearest real AI navmesh node (<code>level.ai</code>, at most 10m away; the toast names node id and distance). Without a mounted <code>level.ai</code> or off the navmesh it refuses honestly and moves nothing -- it is not a grid snap. While gizmo-dragging it only ground-snaps the height.</li>
                <li><b>Hide / Solo / Lock:</b> <b>Hide Selected</b> hides the selected placed objects in 3D, <b>Solo Selected</b> shows only the selection on this level, <b>Show All</b> brings everything back (per-object, persisted, one undo step; hidden objects are marked [hidden] in the list with an exact count). For whole groups, pick a group in the group filter, then use <b>Hide group in 3D</b> / <b>Lock group</b> (persist per level+group). All of it is editor-only: hidden/locked objects still export. Locked objects cannot be moved, renamed, reassigned or deleted until unlocked.</li>
                <li><b>Preview panels:</b> particle, shader/engine-asset and landscape panels are previews without a working backend in this build; their controls are disabled or labelled preview-only. The LTX editor (lab) reads/saves real files.</li>
              </ul>
            </div>

            <div style="background:#202326;border:1px solid #292d30;border-radius:8px;padding:16px;">
              <h3 style="color:#c58a3a;font-size:15px;margin-top:0;">Tab 4 — .db0 Export & Spawn Check</h3>
              <ul style="font-size:13px;padding-left:18px;margin:8px 0;">
                <li>Click <b>Export .db0</b> in the top bar or open Tab <b>4. .db0 Export & Spawn Check</b>.</li>
                <li>The Studio packs all your modified quests, string tables, loadscreen tips, and configs <b>strictly locally</b> into a ready-to-use <code>.db0</code> or <code>.zip</code> archive under <code>exports/</code>.</li>
                <li>The archive contains a valid Anomaly 1.5.3 <code>.db0</code> / <code>gamedata/</code> structure and <code>meta.ini</code> for <b>Mod Organizer 2 (MO2)</b>.</li>
              </ul>
            </div>
          </div>

          <div style="background:#202326;border:1px solid #174b50;border-radius:8px;padding:18px;margin-top:16px;">
            <h3 style="color:#d6a055;font-size:16px;margin-top:0;">4. Credits & Attribution (CREDITS.md)</h3>
            <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px;font-size:13px;">
              <div>
                <b style="color:#8ab8b8;">Project & Engineering:</b><br>
                • <b>EternalPain</b> (Project Lead & Architecture for S.T.A.L.K.E.R. Anomaly 1.5.3 Studio)<br>
                • Native C acceleration (<code>libfast_cform</code>), direct <code>.db0</code> VFS reader/packer, 3D level editor, and visual Quest/Dialog builder.
              </div>
              <div>
                <b style="color:#a9b287;">Engine & Game Teams:</b><br>
                • <b>S.T.A.L.K.E.R. Anomaly Team</b> (Anomaly 1.5.3 & 64-bit Monolith Engine)<br>
                • <b>GSC Game World</b> (Original S.T.A.L.K.E.R. Series)<br>
              </div>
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
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">F5</kbd> Play Here (first-person play-test inside the viewport; launching the real engine is the separate Play-in-Engine button)</div>
          </div>
          <div>
            <h4 style="margin:0 0 6px 0;color:#8ab8b8;">Tools & Viewport</h4>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">Q</kbd> Toggle Zone 3D Director (in place mode: rotate ghost)</div>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">L</kbd> Toggle 3D Landscape panel (not in this build)</div>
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
    wireParticleTabEvents();
  }

  // =========================================================================
  // QUESTS, STORYLINES, DIALOGS & LOADSCREEN TIPS LOGIC
  // =========================================================================
  let activeSubTab = "story"; // "story" | "dialogs" | "tips"

  window.loadQuestsAndTipsOverview = loadQuestsAndTipsOverview;
  let _questsOverviewPromise = null;
  async function loadQuestsAndTipsOverview() {
    if (_questsOverviewPromise) return _questsOverviewPromise;
    _questsOverviewPromise = (async () => {
      try {
        const res = await fetch("/api/quests/overview");
        const overview = await res.json().catch(() => null);
        // Paket AM: an ok:false body used to render as
        // "0 Quests | 0 Dialogs | 0 Tips" with no campaigns --
        // indistinguishable from an unmounted base game.
        if (!res.ok || !overview || overview.ok === false) {
          throw new Error(window.studioBackendError(overview, res.status));
        }
        questsOverview = overview;
        loadscreenTips = questsOverview.loadscreen_tips || [];

        // B-03: badge shows the real counts from the backend, never
        // hardcoded numbers that contradict an empty list.
        const badge = document.getElementById("qGraphBadge");
        if (badge) {
          badge.textContent =
            `${questsOverview.total_tasks ?? 0} Quests | ` +
            `${questsOverview.total_dialogs ?? 0} Dialogs | ` +
            `${loadscreenTips.length} Tips`;
        }

        const sel = document.getElementById("qCampaignSelect");
        const campaigns = questsOverview.campaigns || [];
        if (sel) {
          // Paket M: the custom graph (quest:custom) is a real,
          // selectable entry -- with a mounted base it used to be
          // saved but unreachable, because only campaigns were
          // listed and the first one auto-loaded.
          sel.disabled = false;
          sel.innerHTML =
            `<option value="custom">Custom graph (your own nodes, no campaign)</option>` +
            campaigns
              .map((c) => `<option value="${escapeHtml(c.file)}">${escapeHtml(c.label)} (${escapeHtml(c.count)})</option>`)
              .join("") +
            (campaigns.length ? "" :
              `<option value="" disabled>No campaigns — base-game configs not mounted (set Anomaly path in Settings)</option>`);
          if (campaigns.length) {
            if (!currentGraph || !currentGraph.nodes || !currentGraph.nodes.length) {
              sel.value = campaigns[0].file;
              await loadCampaignGraph(campaigns[0].file);
            } else if (_graphIdentity.kind === "quest") {
              sel.value = _graphIdentity.graph_id;
            }
          } else {
            sel.value = "custom";
            // Paket L: no campaign to load, but a persisted custom
            // graph (built with + New Node in this mount) must come
            // back after a reload instead of an empty canvas.
            if (!currentGraph.nodes || !currentGraph.nodes.length) {
              const restored = await restorePersistedGraph(
                "quest", "custom");
              if (!restored) {
                _graphIdentity = { kind: "quest", graph_id: "custom" };
                armGraphPersistenceBaseline();
              }
            }
            renderQuestSidebarList();
          }
        }
        renderLoadscreenTipsList();
        scheduleLiveGraphValidation();
      } catch (e) {
        console.error("Failed to load quests overview:", e);
        _questsOverviewPromise = null; // allow a retry on next tab open
        const badge = document.getElementById("qGraphBadge");
        if (badge) badge.textContent = "Quest data unavailable (backend error)";
        const sel = document.getElementById("qCampaignSelect");
        if (sel) {
          sel.disabled = true;
          sel.innerHTML = `<option value="">Campaigns unavailable — backend error, reopen tab to retry</option>`;
        }
        renderQuestSidebarList();
      }
    })();
    return _questsOverviewPromise;
  }

  // Fresh config graph for a campaign, ignoring any persisted entry.
  // Callers own flush/identity: loadCampaignGraph (normal open) and
  // the Paket M reset (entry already removed, persistence disarmed
  // so the old canvas can never re-save over the reset).
  async function loadFreshCampaignGraph(fileName) {
    // Paket AL: ok:false (campaign not found) used to become an
    // empty canvas that was then armed as the persistence
    // baseline -- a reset claimed success and the next edit
    // saved the empty graph over the real one.  Throw before
    // touching history/canvas; callers keep the previous graph.
    const graph = await window.studioFetchJson(
      "/api/quests/campaign/" + encodeURIComponent(fileName));
    if (!Array.isArray(graph.nodes) || !Array.isArray(graph.edges)) {
      throw new Error("Campaign graph response has no nodes/edges");
    }
    window.studioHistory?.clearKinds(["graph"]);
    currentLayoutMode = "serpentine";
    currentGraph = graph;
    (currentGraph.nodes || []).forEach((n) => {
      n.title_en = n.title_en || n.title_text || n.title || n.id;
      n.descr_en = n.descr_en || n.descr_text || n.subtitle || "";
      n.target_functor = n.target_functor || n.target || "";
    });
    computeHierarchicalGraphLayout(currentGraph.nodes || [], currentGraph.edges || [], currentLayoutMode);
    renderQuestSidebarList();
    renderBlueprintGraph();
    if (
      currentGraph.nodes &&
      currentGraph.nodes.length &&
      (!selectedQuestNode || !currentGraph.nodes.some((n) => n.id === selectedQuestNode.id))
    ) {
      await selectBlueprintNode(currentGraph.nodes[0]);
    }
    armGraphPersistenceBaseline();
  }

  async function loadCampaignGraph(fileName) {
    await window.flushQuestGraphPersistence?.(); // save old graph first
    const prevIdentity = { ..._graphIdentity };
    beginGraphLoad("quest", fileName);
    const sel = document.getElementById("qCampaignSelect");
    if (sel && [...sel.options].some((o) => o.value === fileName)) {
      sel.value = fileName;
    }
    try {
      // Paket L: a persisted author graph for this campaign in the
      // active project wins over the fresh config graph (kinds,
      // positions, wires, provenance exactly as left).  Corrupt
      // persisted data is reported and left untouched; the fresh
      // graph below only replaces it after a real edit.
      if (await restorePersistedGraph("quest", fileName)) return;
      await loadFreshCampaignGraph(fileName);
    } catch (e) {
      // Paket AL: was console-only -- the old graph stayed on
      // screen under the new campaign's name with persistence
      // disarmed, so edits silently never saved.  Restore the
      // previous identity/baseline and say so.
      console.error("Failed to load campaign graph:", e);
      _graphIdentity = prevIdentity;
      armGraphPersistenceBaseline();
      if (sel && [...sel.options].some(
          (o) => o.value === prevIdentity.graph_id)) {
        sel.value = prevIdentity.graph_id;
      }
      renderQuestSidebarList();
      renderBlueprintGraph();
      (window.showStudioToast || console.error)(
        `Campaign '${fileName}' could not be loaded ` +
        `(${(e && e.message) || e}) -- previous graph kept, ` +
        "nothing was overwritten.", true);
    }
  }

  // Paket M: the custom graph as a first-class selection.  Restores
  // the persisted quest:custom entry when there is one, otherwise an
  // empty canvas the author builds on with + New Node.
  async function loadCustomGraph() {
    await window.flushQuestGraphPersistence?.(); // save old graph first
    beginGraphLoad("quest", "custom");
    const sel = document.getElementById("qCampaignSelect");
    if (sel) sel.value = "custom";
    if (await restorePersistedGraph("quest", "custom")) return;
    window.studioHistory?.clearKinds(["graph"]);
    currentLayoutMode = "serpentine";
    currentGraph = { nodes: [], edges: [], campaign: "custom" };
    selectedQuestNode = null;
    renderQuestSidebarList();
    renderBlueprintGraph();
    armGraphPersistenceBaseline();
  }
  window.loadCustomQuestGraph = loadCustomGraph;

  // Fresh dialog graph, ignoring any persisted entry (reset path).
  async function loadFreshDialogGraph(dialogId) {
    // Paket AL: same ok:false-as-empty-canvas bug as campaigns.
    const graph = await window.studioFetchJson(
      "/api/quests/dialog/" + encodeURIComponent(dialogId));
    if (!Array.isArray(graph.nodes) || !Array.isArray(graph.edges)) {
      throw new Error("Dialog graph response has no nodes/edges");
    }
    window.studioHistory?.clearKinds(["graph"]);
    currentLayoutMode = "serpentine";
    currentGraph = graph;
    currentGraph.is_dialog = true;
    computeHierarchicalGraphLayout(currentGraph.nodes || [], currentGraph.edges || [], currentLayoutMode);
    selectedQuestNode = (currentGraph.nodes && currentGraph.nodes[0]) || null;
    renderQuestSidebarList();
    renderBlueprintGraph();
    if (currentGraph.nodes && currentGraph.nodes[0]) selectBlueprintNode(currentGraph.nodes[0]);
    armGraphPersistenceBaseline();
  }

  // B-03: honest empty states. Without a mounted base installation
  // there are no tm_*.ltx campaigns / dialogs*.xml, so the lists are
  // legitimately empty -- say so instead of showing a blank panel.
  function questEmptyStateHtml(title, hint) {
    return `<div style="padding:14px 12px;color:#a3a49b;font-size:12px;line-height:1.55;">
      <div style="font-weight:700;color:#e9e7de;margin-bottom:4px;">${escapeHtml(title)}</div>
      <div>${escapeHtml(hint)}</div>
    </div>`;
  }
  const NO_BASE_HINT =
    "No base-game configs are mounted. Set the Anomaly installation path in Settings; " +
    "addon-only data (e.g. New Levels) contains levels, but no quest/dialog configs. " +
    "You can still create custom quest nodes with + New Node.";

  const _listNavState = { questShown: 100, dialogShown: 100, tipShown: 100, particleShown: 100 };
  function _groupHeads(items, keyFn) {
    const counts = {};
    items.forEach((it) => { const k = keyFn(it); counts[k] = (counts[k] || 0) + 1; });
    return counts;
  }
  function _headHtml(label, count) {
    return `<div class="spawn-group-head" style="cursor:default"><span class="spawn-group-caret">▾</span><span class="spawn-group-label">${escapeHtml(label)}</span><span class="spawn-group-count">${count}</span></div>`;
  }
  function _showMoreHtml(kind, shown, total) {
    return total > shown
      ? `<button type="button" class="spawn-show-more" data-show-more="${kind}">Show more (${shown} of ${total})</button>` : "";
  }
  function _bindShowMore(listEl) {
    listEl.querySelectorAll("[data-show-more]").forEach((b) => {
      b.addEventListener("click", () => {
        const k = b.dataset.showMore;
        if (k === "particle") { _listNavState.particleShown += 100; renderParticlesSidebar(); }
        else { _listNavState[k + "Shown"] += 100; renderQuestSidebarList(); }
      });
    });
  }

  function renderQuestSidebarList() {
    const listEl = document.getElementById("qItemList");
    const q = (document.getElementById("qSearchInput")?.value || "").toLowerCase();
    if (!listEl) return;

    if (activeSubTab === "story") {
      const nodes = (currentGraph.nodes || []).filter(
        (n) =>
          !q ||
          n.id.toLowerCase().includes(q) ||
          (n.title_en || "").toLowerCase().includes(q) ||
          (n.descr_en || "").toLowerCase().includes(q)
      );
      if (!nodes.length) {
        listEl.innerHTML = q
          ? questEmptyStateHtml("No quests match your search.", "Clear the search to see all quests of this campaign.")
          : (_graphIdentity.kind === "quest" && _graphIdentity.graph_id === "custom"
            ? questEmptyStateHtml("Custom graph is empty.",
              "Build your own quest graph with + New Node / + Condition / + Action. " +
              "It is saved per project and selectable above as 'Custom graph', " +
              "with or without a mounted base installation.")
            : questEmptyStateHtml("No campaign loaded.", NO_BASE_HINT));
        return;
      }
      const _kindOf = (n) => n.node_kind === "condition" ? "Conditions"
        : n.node_kind === "action" ? "Actions" : "Tasks";
      const _sortedNodes = [...nodes].sort((a, b) =>
        _kindOf(a).localeCompare(_kindOf(b)) || (a.title_en || a.id).localeCompare(b.title_en || b.id));
      const _counts = _groupHeads(_sortedNodes, _kindOf);
      let _lastKind = "";
      listEl.innerHTML = _sortedNodes.slice(0, _listNavState.questShown)
        .map((n) => {
          const kind = _kindOf(n);
          const head = kind !== _lastKind ? _headHtml(kind, _counts[kind]) : "";
          _lastKind = kind;
          return head + `
        <div class="list-item" data-nid="${escapeHtml(n.id)}" style="padding:8px 10px;border-bottom:1px solid var(--border);cursor:pointer;">
          <div style="font-weight:700;font-size:12px;color:#e9e7de;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${escapeHtml(n.title_en || n.id)}</div>
          <div style="font-size:11px;color:${n.node_kind === "condition" ? "#a9b287" : n.node_kind === "action" ? "#a9b287" : "#8ab8b8"};white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">[${escapeHtml(n.id)}] · ${escapeHtml(n.node_kind === "condition" || n.node_kind === "action" ? n.node_kind : (n.giver || "task"))}</div>
          <div style="font-size:11px;color:#a3a49b;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${escapeHtml(n.descr_en || "")}</div>
        </div>`;
        })
        .join("") + _showMoreHtml("quest", Math.min(_listNavState.questShown, _sortedNodes.length), _sortedNodes.length);
      _bindShowMore(listEl);
      listEl.querySelectorAll(".list-item").forEach((el) => {
        el.addEventListener("click", () => {
          const node = (currentGraph.nodes || []).find((x) => x.id === el.dataset.nid);
          if (node) selectBlueprintNode(node);
        });
      });
    } else if (activeSubTab === "dialogs") {
      const dlgs = (questsOverview?.dialogs || []).filter(
        (d) => !q || d.id.toLowerCase().includes(q) || (d.preview || d.sample_en || "").toLowerCase().includes(q)
      );
      if (!dlgs.length) {
        listEl.innerHTML = q
          ? questEmptyStateHtml("No dialogs match your search.", "Clear the search to see all dialogs.")
          : questEmptyStateHtml("No dialogs found.", NO_BASE_HINT);
        return;
      }
      const totalDlgs = questsOverview?.total_dialogs ?? dlgs.length;
      const _prefixOf = (d) => (d.id.split("_")[0] || "dialog") + "_…";
      const _sortedDlgs = [...dlgs].sort((a, b) =>
        _prefixOf(a).localeCompare(_prefixOf(b)) || a.id.localeCompare(b.id));
      const _dCounts = _groupHeads(_sortedDlgs, _prefixOf);
      let _lastPrefix = "";
      listEl.innerHTML = _sortedDlgs.slice(0, _listNavState.dialogShown)
        .map((d) => {
          const prefix = _prefixOf(d);
          const head = prefix !== _lastPrefix ? _headHtml(prefix, _dCounts[prefix]) : "";
          _lastPrefix = prefix;
          return head + `
        <div class="list-item" data-did="${escapeHtml(d.id)}" style="padding:8px 10px;border-bottom:1px solid var(--border);cursor:pointer;">
          <div style="font-weight:700;font-size:12px;color:#a9b287;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${escapeHtml(d.id)} <span style="color:#a3a49b;font-weight:400;">(${d.phrase_count} phrases)</span></div>
          <div style="font-size:11px;color:#a3a49b;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${escapeHtml(d.preview || d.sample_en || d.file)}</div>
        </div>`;
        })
        .join("") + _showMoreHtml("dialog", Math.min(_listNavState.dialogShown, _sortedDlgs.length), _sortedDlgs.length) +
        (!q && totalDlgs > dlgs.length
          ? questEmptyStateHtml(
              `Showing first ${dlgs.length} of ${totalDlgs} dialogs.`,
              "Use the search above to find a specific dialog ID."
            )
          : "");
      _bindShowMore(listEl);
      listEl.querySelectorAll(".list-item").forEach((el) => {
        el.addEventListener("click", async () => {
          await window.flushQuestGraphPersistence?.();
          const prevIdentity = { ..._graphIdentity };
          beginGraphLoad("dialog", el.dataset.did);
          try {
            if (await restorePersistedGraph("dialog", el.dataset.did)) return;
            await loadFreshDialogGraph(el.dataset.did);
          } catch (e) {
            // Paket AL: was an unhandled rejection with the old
            // graph shown under the dialog identity, disarmed.
            console.error("Failed to load dialog graph:", e);
            _graphIdentity = prevIdentity;
            armGraphPersistenceBaseline();
            renderQuestSidebarList();
            renderBlueprintGraph();
            (window.showStudioToast || console.error)(
              `Dialog '${el.dataset.did}' could not be loaded ` +
              `(${(e && e.message) || e}) -- previous graph kept, ` +
              "nothing was overwritten.", true);
          }
        });
      });
    } else if (activeSubTab === "tips") {
      const tips = loadscreenTips.filter(
        (t) =>
          !q ||
          t.id.toLowerCase().includes(q) ||
          (t.eng || "").toLowerCase().includes(q) ||
          (t.rus || "").toLowerCase().includes(q)
      );
      if (!tips.length) {
        listEl.innerHTML = q
          ? questEmptyStateHtml("No tips match your search.", "Clear the search to see all loadscreen tips.")
          : questEmptyStateHtml("No loadscreen tips found.", NO_BASE_HINT);
        return;
      }
      listEl.innerHTML = tips.slice(0, _listNavState.tipShown)
        .map(
          (t) => `
        <div class="list-item" data-tid="${escapeHtml(t.id)}" style="padding:8px 10px;border-bottom:1px solid var(--border);cursor:pointer;">
          <div style="font-weight:700;font-size:12px;color:#a9b287;">${escapeHtml(t.id)}</div>
          <div style="font-size:11px;color:#e9e7de;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${escapeHtml(t.eng)}</div>
        </div>`
        )
        .join("");
      listEl.querySelectorAll(".list-item").forEach((el) => {
        el.addEventListener("click", () => {
          const tip = loadscreenTips.find((x) => x.id === el.dataset.tid);
          if (tip) inspectLoadscreenTip(tip);
        });
      });
    }
  }


  let currentLayoutMode = "serpentine"; // "serpentine" (screen-fit S-curve) | "tree" (full L->R tree)
  const GRAPH_GRID_SIZE = 24;

  function snapCoordToGrid(val) {
    const snapOn = document.getElementById("chkSnapGraphGrid")?.checked !== false;
    if (!snapOn) return Math.round(val);
    return Math.max(GRAPH_GRID_SIZE, Math.round(val / GRAPH_GRID_SIZE) * GRAPH_GRID_SIZE);
  }

  // Graph edits record into the ONE studio history (kind "graph"), in
  // order with spawn/placed/visual edits. No parallel graph stacks.
  function syncGraphUndoButtons() {
    window.syncStudioHistoryButtons?.();
  }

  function snapshotCurrentGraph() {
    return {
      layoutMode: currentLayoutMode,
      nodes: (currentGraph.nodes || []).map((n) => ({ ...n })),
      edges: (currentGraph.edges || []).map((e) => ({ ...e })),
      selectedId: selectedQuestNode ? selectedQuestNode.id : null,
    };
  }

  function restoreGraphSnapshot(snap) {
    currentLayoutMode = snap.layoutMode || currentLayoutMode;
    currentGraph.nodes = snap.nodes || [];
    currentGraph.edges = snap.edges || [];
    selectedQuestNode = (currentGraph.nodes || []).find((x) => x.id === snap.selectedId) || currentGraph.nodes[0] || null;
    renderBlueprintGraph();
    if (selectedQuestNode) selectBlueprintNode(selectedQuestNode);
    // Paket L: undo/redo is a graph edit like any other -- the
    // restored state is what a reload must show.
    scheduleGraphPersistence();
  }

  function pushGraphUndoState(actionLabel = "Graph edit") {
    if (!window.studioHistory || !currentGraph) return;
    const before = snapshotCurrentGraph();
    window.studioHistory.recordSnapshot({
      kind: "graph",
      label: actionLabel,
      before,
      // Dedupe on graph content only (selection/layout churn is not an edit).
      dedupeKey: JSON.stringify([before.nodes, before.edges]),
      capture: snapshotCurrentGraph,
      restore: restoreGraphSnapshot,
    });
  }



  // ---- Paket L: whole-graph persistence ---------------------------
  function graphPersistPayload() {
    return {
      kind: _graphIdentity.kind,
      graph_id: _graphIdentity.graph_id,
      label: currentGraph.label || "",
      layout_mode: currentLayoutMode,
      selected_id: selectedQuestNode ? selectedQuestNode.id : null,
      nodes: (currentGraph.nodes || []).map((n) => {
        const copy = { ...n };
        delete copy.pins; // derived on load, would go stale
        return copy;
      }),
      edges: (currentGraph.edges || []).map((e) => ({ ...e })),
    };
  }

  function graphPersistSignature() {
    return JSON.stringify(graphPersistPayload());
  }

  function beginGraphLoad(kind, graphId) {
    _graphIdentity = { kind, graph_id: graphId };
    _graphPersistReady = false;
    clearTimeout(_graphPersistTimer);
  }

  function armGraphPersistenceBaseline() {
    // The just-loaded/restored graph is the baseline: rendering it
    // must not re-save (and never overwrite a corrupt entry or the
    // fresh config graph) until the author actually edits.
    _graphPersistSignature = graphPersistSignature();
    _graphPersistReady = !_graphPersistDisabled;
  }

  function scheduleGraphPersistence() {
    if (!_graphPersistReady || _graphPersistDisabled) return;
    if (graphPersistSignature() === _graphPersistSignature) return;
    clearTimeout(_graphPersistTimer);
    _graphPersistTimer = setTimeout(() => {
      persistGraphNow().catch(() => {});
    }, 500);
  }
  window.scheduleQuestGraphPersistence = scheduleGraphPersistence;

  function persistGraphNow() {
    // Serialize saves: a slow earlier save must never land after a
    // newer one and resurrect an older graph.
    _graphPersistChain = _graphPersistChain.then(async () => {
      if (!_graphPersistReady || _graphPersistDisabled) return null;
      const payload = graphPersistPayload();
      const signature = JSON.stringify(payload);
      if (signature === _graphPersistSignature) return null;
      // Paket AK: a network throw here used to reject the chain
      // itself, so every later autosave silently never ran again
      // (the debounce caller swallows rejections).  Catch it,
      // report once per graph state like an HTTP failure, keep
      // the signature dirty so the next edit/flush retries, and
      // resolve so the chain stays alive.
      let res;
      try {
        res = await fetch("/api/quests/graph", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
      } catch (e) {
        const msg = `Graph not saved (${payload.kind}:${payload.graph_id}): `
          + `${(e && e.message) || e} — autosave will retry on the next edit.`;
        console.error(msg, e);
        if (_graphPersistErrorSignature !== signature) {
          _graphPersistErrorSignature = signature;
          (window.showStudioToast || console.error)(msg, true);
        }
        return { ok: false, error: String((e && e.message) || e) };
      }
      const out = await res.json().catch(() => ({}));
      if (!res.ok || out.ok === false) {
        const msg = `Graph not saved (${payload.kind}:${payload.graph_id}): ` +
          (out.error || `HTTP ${res.status}`);
        console.error(msg, out);
        if (_graphPersistErrorSignature !== signature) {
          _graphPersistErrorSignature = signature;
          (window.showStudioToast || console.error)(msg, true);
        }
        return out;
      }
      _graphPersistSignature = signature;
      (out.warnings || []).forEach((w) =>
        (window.showStudioToast || console.log)(w, true));
      return out;
    });
    return _graphPersistChain;
  }

  // Last edit inside the debounce window still leaves on tab close.
  window.addEventListener("beforeunload", () => {
    if (!_graphPersistReady || _graphPersistDisabled) return;
    const payload = graphPersistPayload();
    if (JSON.stringify(payload) === _graphPersistSignature) return;
    try {
      navigator.sendBeacon(
        "/api/quests/graph",
        new Blob([JSON.stringify(payload)],
                 { type: "application/json" }));
    } catch (e) { /* debounced save already covers the normal path */ }
  });

  // Immediate save for project switch / QA / tests.
  window.flushQuestGraphPersistence = async function () {
    clearTimeout(_graphPersistTimer);
    return persistGraphNow();
  };
  window.getQuestGraphPersistenceState = function () {
    return {
      identity: { ..._graphIdentity },
      ready: _graphPersistReady,
      disabled: _graphPersistDisabled,
      dirty: graphPersistSignature() !== _graphPersistSignature,
      node_count: (currentGraph.nodes || []).length,
      edge_count: (currentGraph.edges || []).length,
    };
  };

  // Project switch: the canvas graph belongs to the old project.
  // Callers flush first; then drop it so no edit can persist the
  // old project's graph into the new one.  Next quest-tab open
  // reloads overview + the new project's persisted graph.
  window.resetQuestGraphForProjectSwitch = function () {
    clearTimeout(_graphPersistTimer);
    _graphPersistReady = false;
    _graphIdentity = { kind: "quest", graph_id: "custom" };
    _graphPersistSignature = "";
    currentGraph = { nodes: [], edges: [], campaign: "" };
    selectedQuestNode = null;
    questsOverview = null;
    _questsOverviewPromise = null;
    window.studioHistory?.clearKinds(["graph"]);
    renderBlueprintGraph();
    renderQuestSidebarList();
  };

  async function restorePersistedGraph(kind, graphId) {
    let out;
    try {
      const res = await fetch(
        "/api/quests/graph?kind=" + encodeURIComponent(kind) +
        "&graph_id=" + encodeURIComponent(graphId));
      out = await res.json().catch(() => ({}));
      if (!res.ok || out.ok === false) {
        // Corrupt persisted graph: say so, keep the file untouched,
        // fall back to the fresh graph (caller).  Only a real edit
        // replaces it, and the backend keeps the .bak backup.
        const msg = out.error ||
          `Persisted ${kind} graph '${graphId}' could not be loaded ` +
          `(HTTP ${res.status})`;
        console.error(msg, out);
        (window.showStudioToast || console.error)(msg, true);
        return false;
      }
    } catch (e) {
      // Paket AK: was console-only -- the author saw a fresh
      // graph with no hint that a saved one failed to load.
      console.error("Persisted graph load failed:", e);
      (window.showStudioToast || console.error)(
        `Saved ${kind} graph '${graphId}' could not be loaded `
        + `(${(e && e.message) || e}) — showing the fresh config `
        + "graph; the saved graph was not touched.", true);
      return false;
    }
    if (!out.found || !out.graph) return false;
    const entry = out.graph;
    window.studioHistory?.clearKinds(["graph"]);
    currentLayoutMode = entry.layout_mode || "serpentine";
    currentGraph = {
      nodes: entry.nodes || [],
      edges: entry.edges || [],
      label: entry.label || "",
      file: kind === "quest" ? graphId : undefined,
      campaign: kind === "quest" ? graphId : "",
      is_dialog: kind === "dialog",
      persisted_graph: true,
      persisted_updated_at: entry.updated_at || "",
    };
    (currentGraph.nodes || []).forEach((n) => {
      n.title_en = n.title_en || n.title_text || n.title || n.id;
      n.descr_en = n.descr_en || n.descr_text || n.subtitle || "";
      n.target_functor = n.target_functor || n.target || "";
    });
    // Positions are persisted; only nodes without one get layout.
    if ((currentGraph.nodes || []).some(
        (n) => typeof n.x !== "number" || typeof n.y !== "number")) {
      computeHierarchicalGraphLayout(
        currentGraph.nodes || [], currentGraph.edges || [],
        currentLayoutMode);
    }
    selectedQuestNode =
      (currentGraph.nodes || []).find((x) => x.id === entry.selected_id) ||
      (currentGraph.nodes && currentGraph.nodes[0]) || null;
    renderQuestSidebarList();
    renderBlueprintGraph();
    if (selectedQuestNode) await selectBlueprintNode(selectedQuestNode);
    armGraphPersistenceBaseline();
    const kinds = (out.summary && out.summary.node_kinds) || {};
    (window.showStudioToast || console.log)(
      `Restored saved ${kind} graph '${graphId}' from project ` +
      `'${out.project}': ${(currentGraph.nodes || []).length} nodes ` +
      `(${kinds.quest || 0} quest, ${kinds.condition || 0} condition, ` +
      `${kinds.action || 0} action), ` +
      `${(currentGraph.edges || []).length} wires` +
      (entry.updated_at ? ` (saved ${entry.updated_at})` : ""), false);
    return true;
  }

  // ---- Paket M: reset a persisted graph to the fresh config state --
  // The saved graph always wins on load (Paket L), so without this
  // there was no way back to the config state short of hand-editing
  // state_latest.json.  Flow: flush pending edits (they become part
  // of what is reset, and of the backup), ask the backend what is
  // actually saved (found / corrupt / none) and show exactly that in
  // the confirmation, then remove only this identity's entry
  // (confirm:true, .bak backup + backend undo) and load fresh with
  // persistence disarmed, so the old canvas cannot re-save itself.
  // Ctrl+Z afterwards restores the pre-reset canvas and re-persists
  // it -- reset is undoable, not destructive.  Individually saved
  // quest/dialog edits (overrides store) are NOT touched and the
  // confirmation says so.
  let _graphResetPending = null; // {kind, graph_id} while modal open

  function graphResetLabel(kind, graphId) {
    if (kind === "dialog") return `dialog '${graphId}'`;
    if (graphId === "custom") return "custom graph";
    return `campaign '${graphId}'`;
  }

  async function openGraphResetConfirm() {
    if (_graphPersistDisabled) {
      (window.showStudioToast || console.error)(
        "Graph reset is disabled in QA mode (nothing is persisted).", true);
      return;
    }
    await window.flushQuestGraphPersistence?.();
    const { kind, graph_id: graphId } = _graphIdentity;
    let statusText;
    try {
      const res = await fetch(
        "/api/quests/graph?kind=" + encodeURIComponent(kind) +
        "&graph_id=" + encodeURIComponent(graphId));
      const out = await res.json().catch(() => ({}));
      if (!res.ok || out.ok === false) {
        statusText = `The saved graph is <b>corrupt</b> and cannot be ` +
          `loaded: ${escapeHtml(out.error || `HTTP ${res.status}`)} ` +
          `Resetting removes that corrupt entry.`;
      } else if (out.found && out.summary) {
        const s = out.summary;
        statusText = `A saved graph for the ${escapeHtml(graphResetLabel(kind, graphId))} ` +
          `exists in project '${escapeHtml(out.project || "")}': ` +
          `${s.node_count} nodes, ${s.edge_count} wires` +
          (s.updated_at ? `, saved ${escapeHtml(s.updated_at)}` : "") +
          `. It currently wins over the fresh config graph on every load.`;
      } else {
        statusText = `No saved graph for the ${escapeHtml(graphResetLabel(kind, graphId))} ` +
          `exists in this project — the fresh config graph already ` +
          `loads. Resetting only reloads it.`;
      }
    } catch (e) {
      (window.showStudioToast || console.error)(
        `Graph reset check failed: ${e.message || e}`, true);
      return;
    }
    const freshText = kind === "quest" && graphId === "custom"
      ? "The canvas becomes empty (a custom graph has no config state to fall back to)."
      : "The canvas then shows the fresh graph built from the mounted configs.";
    const textEl = document.getElementById("qGraphResetText");
    if (textEl) {
      textEl.innerHTML =
        `<p style="margin:0 0 8px 0;">${statusText}</p>` +
        `<p style="margin:0 0 8px 0;">Reset removes <b>only this saved graph</b>. ` +
        `${freshText} Other graphs and individually saved quest/dialog ` +
        `edits stay untouched.</p>` +
        `<p style="margin:0;">Safety net: the previous autosave state is kept as ` +
        `<code>state_latest.json.bak</code>, and <b>Ctrl+Z</b> right after the reset ` +
        `restores this canvas (and re-saves it).</p>`;
    }
    _graphResetPending = { kind, graph_id: graphId };
    const modal = document.getElementById("qGraphResetModal");
    if (modal) modal.style.display = "flex";
  }
  window.openGraphResetConfirm = openGraphResetConfirm;

  function closeGraphResetConfirm() {
    _graphResetPending = null;
    const modal = document.getElementById("qGraphResetModal");
    if (modal) modal.style.display = "none";
  }

  async function confirmGraphReset() {
    const pending = _graphResetPending;
    closeGraphResetConfirm();
    if (!pending) return null;
    const { kind, graph_id: graphId } = pending;
    // Disarm persistence before the entry disappears: a debounced
    // save of the old canvas must never resurrect it after reset.
    clearTimeout(_graphPersistTimer);
    _graphPersistReady = false;
    const beforeReset = snapshotCurrentGraph();
    let out;
    try {
      const res = await fetch("/api/quests/graph/reset", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ kind, graph_id: graphId, confirm: true }),
      });
      out = await res.json().catch(() => ({}));
      if (!res.ok || out.ok === false) {
        throw new Error(out.error || `HTTP ${res.status}`);
      }
    } catch (e) {
      // Nothing was removed; re-arm on the unchanged canvas.
      armGraphPersistenceBaseline();
      (window.showStudioToast || console.error)(
        `Graph reset failed, nothing changed: ${e.message || e}`, true);
      return null;
    }
    beginGraphLoad(kind, graphId);
    try {
      if (kind === "dialog") {
        await loadFreshDialogGraph(graphId);
      } else if (graphId === "custom") {
        window.studioHistory?.clearKinds(["graph"]);
        currentLayoutMode = "serpentine";
        currentGraph = { nodes: [], edges: [], campaign: "custom" };
        selectedQuestNode = null;
        renderQuestSidebarList();
        renderBlueprintGraph();
        armGraphPersistenceBaseline();
      } else {
        await loadFreshCampaignGraph(graphId);
      }
    } catch (e) {
      console.error("Fresh graph load after reset failed:", e);
      (window.showStudioToast || console.error)(
        `Saved graph was reset, but loading the fresh graph failed: ` +
        `${e.message || e}`, true);
      return out;
    }
    // Undoable: record the pre-reset canvas as one graph-history
    // entry (fresh load cleared older graph entries).  Undoing
    // restores it and re-persists it through the normal save path.
    window.studioHistory?.recordSnapshot({
      kind: "graph",
      label: `Reset ${graphResetLabel(kind, graphId)}`,
      before: beforeReset,
      dedupeKey: "graph-reset:" + kind + ":" + graphId + ":" +
        JSON.stringify([beforeReset.nodes, beforeReset.edges]),
      capture: snapshotCurrentGraph,
      restore: restoreGraphSnapshot,
    });
    syncGraphUndoButtons();
    (out.warnings || []).forEach((w) =>
      (window.showStudioToast || console.log)(w, true));
    (window.showStudioToast || console.log)(
      out.reset
        ? `Reset ${graphResetLabel(kind, graphId)} to the fresh config ` +
          `state (backup: state_latest.json.bak, Ctrl+Z undoes).`
        : `No saved graph to reset; fresh config graph reloaded.`,
      false);
    return out;
  }
  window.confirmGraphReset = confirmGraphReset;

  // Rename keeps wires + provenance pointing at the node (Paket L:
  // a dangling wire would make the whole graph unpersistable).
  // Returns false (and toasts) on a duplicate/empty id.
  function renameGraphNode(node, newId) {
    newId = String(newId || "").trim();
    if (!newId || newId === node.id) return true;
    if ((currentGraph.nodes || []).some(
        (x) => x !== node && x.id === newId)) {
      (window.showStudioToast || console.error)(
        `Node id '${newId}' already exists in this graph; rename refused`,
        true);
      return false;
    }
    const oldId = node.id;
    (currentGraph.edges || []).forEach((e) => {
      if (e.from === oldId) e.from = newId;
      if (e.to === oldId) e.to = newId;
    });
    (currentGraph.nodes || []).forEach((x) => {
      (x.compiled_into || []).forEach((rec) => {
        if (rec.node_id === oldId) rec.node_id = newId;
      });
    });
    node.id = newId;
    return true;
  }

  // Paket G: live validation. The backend validator used to run only
  // from the debug console/selftest, so softlocks/orphans/broken
  // condlists were invisible while wiring. Now every graph change
  // re-validates (debounced, signature-guarded against render loops),
  // issues mark their node card, and the panel lists them click-to-
  // select plus the simulation play order. Placed objects + current
  // level spawns go along as the reference registry so a quest node
  // bound to a deleted object errors immediately; functor refs to
  // base-game NPCs stay unresolved-but-not-errors (partial registry).
  let lastGraphValidation = null;
  let _validationTimer = null;
  let _validationSignature = "";
  let _validationPanelOpen = false;
  // Paket I: simulation playthrough assumption toggle. External
  // info-portions (no producer in graph) block strictly by default;
  // assuming them granted is an explicit, labelled assumption.
  let _simAssumeExternal = false;

  function graphValidationSignature() {
    const nodes = (currentGraph && currentGraph.nodes) || [];
    const edges = (currentGraph && currentGraph.edges) || [];
    return JSON.stringify([
      nodes.map((n) => [n.id, n.node_kind || "", n.condition_expr || "",
        n.action_expr || "", n.target_functor || n.target || "",
        n.cond_0 || n.cond || "", n.on_init || "", n.on_complete || "",
        n.bound_object_id || "", n.target_smart || "", n.giver_id || "",
        n.item_section || ""]),
      edges.map((e) => [e.from, e.to, e.pin_type || "", e.from_pin || "", e.to_pin || ""]),
      (window.placedStudioObjects || []).map((o) => o.id),
      _simAssumeExternal,
    ]);
  }

  function scheduleLiveGraphValidation() {
    if (!document.getElementById("qValidationBadge")) return;
    if (graphValidationSignature() === _validationSignature) return;
    clearTimeout(_validationTimer);
    _validationTimer = setTimeout(() => {
      window.validateCurrentStudioGraph().catch(() => {});
    }, 500);
  }
  window.scheduleLiveGraphValidation = scheduleLiveGraphValidation;

  function renderGraphValidation(result) {
    lastGraphValidation = result;
    const badge = document.getElementById("qValidationBadge");
    const panel = document.getElementById("qValidationPanel");
    if (!badge || !panel || !result) return;
    const errs = result.error_count || 0;
    const warns = result.warn_count || 0;
    const infos = result.info_count || 0;
    const simBlocked = ((result.simulation || {}).blocked || []).length;
    badge.textContent = (errs
      ? `Validation: ${errs} error(s), ${warns} warning(s)`
      : warns
        ? `Validation: OK, ${warns} warning(s)`
        : "Validation: OK") +
      (simBlocked ? ` · Sim: ${simBlocked} blocked` : "");
    badge.style.color = errs ? "#d29a86" : warns ? "#d6a055" : "#a9b287";
    badge.style.borderColor = errs ? "#5b332a" : warns ? "#c58a3a" : "#51583b";
    const issues = (result.issues || []).filter((i) => i.severity !== "INFO");
    const sim = result.simulation || {};
    // Paket I: step-by-step info-portion playthrough (backend
    // fixpoint). Fired nodes show what they grant; blocked nodes show
    // exactly which info-portions they wait for and who should grant
    // them; external infos (no producer in graph) are labelled as
    // such instead of silently assumed.
    const play = sim.playthrough || [];
    const simLine = play.length
      ? `<div style="margin-top:6px;border-top:1px solid #303438;padding-top:5px;">` +
        `<div style="color:#bdbcb2;font-weight:700;">Simulation playthrough (info-portions): ` +
        `${(sim.fired || []).length} fire, ${(sim.blocked || []).length} blocked` +
        `${sim.complete ? (sim.proven_complete ? " — complete (proven)" : " — complete on info-portions only") : ""}` +
        ((sim.functor_gates && Object.keys(sim.functor_gates).length)
          ? ` <span style="color:#d6a055;">functor gates not evaluated (${Object.values(sim.functor_gates).flat().length})</span>` : "") +
        ((sim.external_task_starts || []).length
          ? ` <span style="color:#a3a49b;">give_task → ${sim.external_task_starts.map((t) => escapeHtml(t.task) + (t.resolved ? "" : " (unresolved)")).join(", ")}</span>` : "") +
        `${(sim.cycle_nodes || []).length ? ` <span style="color:#d29a86;">(wire cycle: ${sim.cycle_nodes.map(escapeHtml).join(", ")})</span>` : ""}</div>` +
        `<label style="display:flex;gap:5px;align-items:center;color:#a3a49b;cursor:pointer;margin:3px 0;">` +
        `<input type="checkbox" id="qSimAssumeExternal" ${_simAssumeExternal ? "checked" : ""}> ` +
        `Assume external info-portions granted (${(sim.external_infos || []).length} without producer in graph${_simAssumeExternal ? " — assumed, not proven" : ""})</label>` +
        `<div style="max-height:180px;overflow:auto;">` +
        play.slice(0, 80).map((s) => {
          if (s.status === "fires") {
            return `<div style="padding:1px 0;color:#bdbcb2;"><span style="color:#a9b287;">▶ ${s.step}.</span> ` +
              `<span class="q-sim-node" data-nid="${escapeHtml(s.node_id)}" style="font-family:monospace;cursor:pointer;text-decoration:underline dotted;">${escapeHtml(s.node_id)}</span>` +
              `${(s.waits_for || []).length ? ` <span style="color:#a3a49b;">waits {+${s.waits_for.map(escapeHtml).join(", +")}}</span>` : ""}` +
              `${(s.produces || []).length ? ` <span style="color:#d6a055;">grants +${s.produces.map(escapeHtml).join(", +")}</span>` : ""}</div>`;
          }
          const ext = s.status === "blocked_external";
          const waitTxt = (s.waiting_for || []).map((info) => {
            const prod = (s.waiting_producers || {})[info];
            const extProd = (sim.external_infos_with_producer || []).includes(info);
            return `+${escapeHtml(info)}${prod && prod.length ? ` (from ${prod.map(escapeHtml).join("/")}, blocked)` : extProd ? " (external, granted by mounted config/dialog)" : " (external, no producer found)"}`;
          }).join(", ");
          const taskTxt = (s.waiting_task_givers || []).length
            ? ` waiting for give_task from ${s.waiting_task_givers.map(escapeHtml).join("/")}` : "";
          const nodeTxt = (s.waiting_for_nodes || []).length
            ? ` waiting for node ${s.waiting_for_nodes.map(escapeHtml).join("/")}` : "";
          const negTxt = (s.blocked_by_negative || []).length
            ? ` {-${s.blocked_by_negative.map(escapeHtml).join(", -")}} already granted` : "";
          return `<div style="padding:1px 0;color:${ext ? "#d6a055" : "#d29a86"};">${ext ? "[external]" : "[blocked]"} ` +
            `<span class="q-sim-node" data-nid="${escapeHtml(s.node_id)}" style="font-family:monospace;cursor:pointer;text-decoration:underline dotted;">${escapeHtml(s.node_id)}</span>` +
            ` blocked${waitTxt ? ` waiting for ${waitTxt}` : ""}${taskTxt}${nodeTxt}${negTxt}</div>`;
        }).join("") +
        (play.length > 80 ? `<div style="color:#a3a49b;">… +${play.length - 80} more nodes</div>` : "") +
        `</div></div>`
      : "";
    const reg = result.reference_registry;
    const cfg = reg && reg.config_index;
    const cfgLine = cfg
      ? (cfg.available
          ? ` Config index: ${cfg.files_read} files, ` +
            `${(cfg.counts || {}).npc || 0} NPC / ${(cfg.counts || {}).item || 0} item / ` +
            `${(cfg.counts || {}).squad || 0} squad / ${(cfg.counts || {}).task || 0} task / ` +
            `${(cfg.counts || {}).dialog || 0} dialog / ${(cfg.counts || {}).string || 0} string ids` +
            ((cfg.refs_complete_kinds || []).length
              ? ` (complete for ${cfg.refs_complete_kinds.join(" + ")})`
              : ` (addon/partial mount — resolves what it contains, proves nothing complete; missing vanilla refs are not errors)`) + `.`
          : ` Config index unavailable.`)
      : "";
    const regLine = reg
      ? (reg.available
          ? `<div style="margin-top:5px;color:#a3a49b;">Reference registry: all.spawn ` +
            `${reg.entity_count} entities, ${reg.level_count} levels (all levels) — ` +
            (reg.complete
              ? `complete for ${(result.refs_complete_kinds || reg.refs_complete_kinds || []).join(" + ") || "nothing"}.`
              : `incomplete: ${(reg.incomplete_reasons || []).join("; ")}`) +
            cfgLine + `</div>`
          : `<div style="margin-top:5px;color:#d6a055;">Reference registry unavailable (${escapeHtml(reg.code || "no all.spawn")}): only placed objects + current level spawns are checked.${cfgLine}</div>`)
      : "";
    const mig = result.pin_migration;
    const pinLine = mig && mig.legacy_edges_migrated
      ? `<div style="margin-top:3px;color:#a3a49b;">Typed pins schema v2: ${mig.legacy_edges_migrated} legacy wire(s) migrated (Event/Action), no data lost.</div>`
      : "";
    const nk = result.node_kinds || {};
    const kindLine = (nk.condition || nk.action)
      ? `<div style="margin-top:3px;color:#a3a49b;">Node kinds: ${nk.quest || 0} quest, <span style="color:#a9b287;">${nk.condition || 0} condition</span>, <span style="color:#a9b287;">${nk.action || 0} action</span> — kind nodes compile into quest cond_0/on_complete/on_init (${(result.kind_compiles || []).length} compiled token(s)), never into task sections.</div>`
      : "";
    panel.innerHTML =
      (issues.length
        ? issues.map((i) =>
            `<div class="q-validation-issue" data-nid="${escapeHtml(i.node_id || "")}" title="Click to select node" style="cursor:${i.node_id ? "pointer" : "default"};padding:2px 0;color:${i.severity === "ERROR" ? "#d29a86" : "#d6a055"};">` +
            `${i.severity === "ERROR" ? "[ERROR]" : "[WARN]"} [${escapeHtml(i.code)}] ${escapeHtml(i.message_en || "")}</div>`).join("")
        : `<div style="color:#a9b287;">No errors or warnings${infos ? ` (${infos} standalone/info)` : ""}. References: ${result.reference_count || 0} (${result.unresolved_reference_count || 0} not in registry — config-defined NPC/item/squad refs are fine).</div>`) +
      regLine + pinLine + kindLine + simLine;
    panel.style.display = _validationPanelOpen || errs || warns ? "block" : "none";
    panel.querySelectorAll(".q-validation-issue").forEach((el) => {
      el.addEventListener("click", () => {
        const node = (currentGraph.nodes || []).find((x) => x.id === el.dataset.nid);
        if (node) {
          selectBlueprintNode(node);
          document.querySelector(`#bpNodesContainer .bp-node[data-nid="${CSS.escape(node.id)}"]`)
            ?.scrollIntoView({ behavior: "smooth", block: "nearest", inline: "nearest" });
        }
      });
    });
    panel.querySelectorAll(".q-sim-node").forEach((el) => {
      el.addEventListener("click", () => {
        const node = (currentGraph.nodes || []).find((x) => x.id === el.dataset.nid);
        if (node) selectBlueprintNode(node);
      });
    });
    panel.querySelector("#qSimAssumeExternal")?.addEventListener("change", (ev) => {
      _simAssumeExternal = Boolean(ev.target.checked);
      _validationPanelOpen = true;
      window.validateCurrentStudioGraph().catch(() => {});
    });
    // Mark node cards in place (no full re-render -> no validation loop).
    const worst = {};
    (result.issues || []).forEach((i) => {
      if (!i.node_id || i.severity === "INFO") return;
      if (i.severity === "ERROR" || worst[i.node_id] !== "ERROR") {
        worst[i.node_id] = i.severity;
      }
    });
    document.querySelectorAll("#bpNodesContainer .bp-node").forEach((el) => {
      const sev = worst[el.dataset.nid];
      el.dataset.validation = sev || "";
      if (sev === "ERROR") {
        el.style.borderColor = "#b96a55";
        el.style.boxShadow = "0 0 0 2px rgba(239,68,68,0.45), 0 8px 20px rgba(0,0,0,0.6)";
      } else if (sev === "WARN" && !(selectedQuestNode && selectedQuestNode.id === el.dataset.nid)) {
        el.style.borderColor = "#c58a3a";
      }
      let mark = el.querySelector(".bp-validation-mark");
      if (sev && !mark) {
        mark = document.createElement("span");
        mark.className = "bp-validation-mark";
        mark.style.cssText = "font-size:10px;font-weight:800;padding:1px 6px;border-radius:4px;white-space:nowrap;";
        el.querySelector(".bp-node-header")?.appendChild(mark);
      }
      if (mark) {
        mark.textContent = sev === "ERROR" ? "ERROR" : sev === "WARN" ? "WARN" : "";
        mark.style.display = sev ? "" : "none";
        mark.style.background = sev === "ERROR" ? "#5b332a" : "#c58a3a";
        mark.style.color = sev === "ERROR" ? "#d29a86" : "#d6a055";
      }
    });
  }
  window.renderGraphValidation = renderGraphValidation;

  window.validateCurrentStudioGraph = async function () {
    const signature = graphValidationSignature();
    _validationSignature = signature;
    const placed = (window.placedStudioObjects || []).map((o) => ({
      id: o.id, name: o.name, section: o.section,
      story_id: o.story_id, level: o.level,
    }));
    // Paket AE: no silent slice -- validation used to see only
    // the first 2000 spawns, so a reference to spawn 2001+
    // looked unresolved.  All spawns of the level are sent
    // (name/section/story_id only, a few thousand at most).
    const spawns = (typeof currentSpawns !== "undefined" && Array.isArray(currentSpawns)
      ? currentSpawns : []).map((sp) => ({
        name: sp.entity_name || sp.name, section: sp.section_name || sp.section,
        story_id: sp.story_id,
      }));
    // Paket AK: a network/JSON failure used to throw into
    // callers that swallow it, leaving the previous "Validation:
    // OK" badge standing for a graph that was never checked --
    // and the pre-set signature blocked any retry of the same
    // graph.  Now the badge/panel say unavailable, the signature
    // is cleared so the next schedule retries, and callers get
    // an honest {ok:false} instead of a stale result.
    let result;
    try {
      const res = await fetch("/api/quests/validate_graph", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          id: (currentGraph && (currentGraph.id || currentGraph.campaign)) || "active_graph",
          nodes: (currentGraph && currentGraph.nodes) || [],
          edges: (currentGraph && currentGraph.edges) || [],
          placed_objects: placed,
          spawn_refs: spawns,
          simulation_assume_external: _simAssumeExternal,
        }),
      });
      result = await res.json().catch(() => null);
      if (!res.ok || !result || typeof result.error_count !== "number") {
        throw new Error((result && result.error) || `HTTP ${res.status}`);
      }
    } catch (e) {
      if (_validationSignature === signature) _validationSignature = "";
      const msg = String((e && e.message) || e);
      const badge = document.getElementById("qValidationBadge");
      const panel = document.getElementById("qValidationPanel");
      if (badge) {
        badge.textContent = "Validation: unavailable";
        badge.style.color = "#d29a86";
        badge.style.borderColor = "#5b332a";
      }
      if (panel) {
        panel.textContent = `Validation could not run (${msg}). `
          + "The graph was not checked — this is not an OK result. "
          + "It retries on the next edit.";
        panel.style.display = "block";
      }
      console.error("Graph validation failed:", e);
      return { ok: false, error: msg };
    }
    renderGraphValidation(result);
    return result;
  };

  // Kept for the QA suite / older callers: undoes/redoes the unified
  // history top entry. Snapshot restores apply synchronously, so the
  // graph is already restored when this returns the promise.
  window.undoQuestOrDialogGraph = function () {
    return window.triggerStudioUndo ? window.triggerStudioUndo() : Promise.resolve({ ok: false });
  };

  window.redoQuestOrDialogGraph = function () {
    return window.triggerStudioRedo ? window.triggerStudioRedo() : Promise.resolve({ ok: false });
  };

  function computeHierarchicalGraphLayout(nodes, edges, mode = "serpentine") {
    if (!nodes || !nodes.length) return;
    const xStart = 48;
    const yStart = 48;
    const xStep = 312; // 13 * 24px grid (card width is 264px -> 48px horizontal gap)
    const yStep = 168; // 7 * 24px grid (generous vertical spacing so cards never crowd)

    const nodeById = {};
    const outAdj = {};
    const inAdj = {};
    const undirAdj = {};
    nodes.forEach((n) => {
      nodeById[n.id] = n;
      outAdj[n.id] = [];
      inAdj[n.id] = [];
      undirAdj[n.id] = new Set();
    });

    const validEdges = [];
    (edges || []).forEach((e) => {
      if (nodeById[e.from] && nodeById[e.to] && e.from !== e.to) {
        if (!outAdj[e.from].includes(e.to)) outAdj[e.from].push(e.to);
        if (!inAdj[e.to].includes(e.from)) inAdj[e.to].push(e.from);
        undirAdj[e.from].add(e.to);
        undirAdj[e.to].add(e.from);
        validEdges.push(e);
      }
    });

    // Separate nodes into:
    //  (A) Connected multi-node components (Quest Chains / Dialog Trees)
    //  (B) Standalone single nodes (unconnected side tasks)
    const visited = new Set();
    const chainComponents = [];
    const standaloneNodes = [];

    nodes.forEach((n) => {
      if (visited.has(n.id)) return;
      const comp = [];
      const q = [n.id];
      visited.add(n.id);
      while (q.length) {
        const cur = q.shift();
        comp.push(nodeById[cur]);
        undirAdj[cur].forEach((nb) => {
          if (!visited.has(nb)) {
            visited.add(nb);
            q.push(nb);
          }
        });
      }
      if (comp.length > 1) {
        chainComponents.push(comp);
      } else {
        standaloneNodes.push(comp[0]);
      }
    });

    // Sort chain components so largest / main storyline chains appear at the top
    chainComponents.sort((a, b) => b.length - a.length);

    let currentTopY = yStart;
    const maxColsPerRow = mode === "tree" ? 6 : 4;

    // Layout each connected Quest Chain / Dialog Tree cleanly from Left (Root) -> Right (Steps)
    chainComponents.forEach((comp) => {
      const compSet = new Set(comp.map((x) => x.id));
      let roots = comp.filter(
        (x) => x.id === "phr_0" || x.id === "0" || inAdj[x.id].filter((p) => compSet.has(p)).length === 0
      );
      if (!roots.length) roots = [comp[0]];

      const depth = {};
      const bfs = [];
      roots.forEach((r) => {
        depth[r.id] = 0;
        bfs.push(r.id);
      });
      let head = 0;
      while (head < bfs.length) {
        const u = bfs[head++];
        const d = depth[u];
        (outAdj[u] || []).forEach((v) => {
          if (!compSet.has(v)) return;
          if (depth[v] === undefined) {
            depth[v] = d + 1;
            bfs.push(v);
          }
        });
      }
      // Any remaining cycle nodes in this component
      comp.forEach((x) => {
        if (depth[x.id] === undefined) depth[x.id] = 0;
      });

      const cols = {};
      comp.forEach((x) => {
        const d = depth[x.id];
        x.depth_col = d;
        if (!cols[d]) cols[d] = [];
        cols[d].push(x);
      });

      const colKeys = Object.keys(cols).map(Number).sort((a, b) => a - b);
      for (let bandStart = 0; bandStart < colKeys.length; bandStart += maxColsPerRow) {
        const bandCols = colKeys.slice(bandStart, bandStart + maxColsPerRow);
        const maxRows = Math.max(1, ...bandCols.map((d) => cols[d].length));
        const bandH = maxRows * yStep;
        bandCols.forEach((d, cIdx) => {
          const colNodes = cols[d];
          const colH = colNodes.length * yStep;
          const topOff = currentTopY + Math.round((bandH - colH) / 2);
          colNodes.forEach((nodeObj, rIdx) => {
            nodeObj.x = snapCoordToGrid(xStart + cIdx * xStep);
            nodeObj.y = snapCoordToGrid(topOff + rIdx * yStep);
          });
        });
        currentTopY = snapCoordToGrid(currentTopY + bandH + 48);
      }
      currentTopY = snapCoordToGrid(currentTopY + 24);
    });

    // Layout standalone (unconnected) tasks in a clean grid below connected chains
    if (standaloneNodes.length > 0) {
      const gridCols = mode === "tree" ? 4 : 3;
      standaloneNodes.forEach((n, idx) => {
        n.depth_col = idx % gridCols;
        n.x = snapCoordToGrid(xStart + (idx % gridCols) * xStep);
        n.y = snapCoordToGrid(currentTopY + Math.floor(idx / gridCols) * yStep);
      });
    }
  }
  window.computeHierarchicalGraphLayout = computeHierarchicalGraphLayout;

  // Paket H: typed quest pins (mirror of backend/quest_pin_schema.py).
  // Event = info-portion signal (+id_done / {+id_done}, the legacy
  // IN/OUT wiring), Condition = condlist gate, Action = effect
  // (give_task). Only same-type pins connect; incompatible wires are
  // prevented here and rejected by the backend validator.
  const QUEST_PIN_TYPES = {
    event: { label: "Event", short: "Ev", color: "#c58a3a",
             inLabel: "Wait info", outLabel: "Done +info" },
    condition: { label: "Condition", short: "Co", color: "#a9b287",
                 inLabel: "Gate", outLabel: "Check" },
    action: { label: "Action", short: "Ac", color: "#a9b287",
              inLabel: "Started by", outLabel: "Effects" },
  };
  function pinsCompatible(fromPinType, toPinType) {
    return Boolean(QUEST_PIN_TYPES[fromPinType]) &&
      fromPinType === toPinType;
  }
  window.questPinsCompatible = pinsCompatible;
  function edgePinType(e) {
    if (e && QUEST_PIN_TYPES[e.pin_type]) return e.pin_type;
    if (e && e.label === "give_task") return "action";
    return "event";
  }
  function toastIncompatiblePins(fromType, toType) {
    const msg = `Incompatible pins: ${QUEST_PIN_TYPES[fromType]?.label || fromType} ` +
      `output cannot connect to ${QUEST_PIN_TYPES[toType]?.label || toType} input ` +
      `(only same-type pins connect: Event->Event, Condition->Condition, Action->Action)`;
    (window.showStudioToast || console.log)(msg, true);
  }

  let pendingWireFromId = null;
  let wireDragState = null; // { nodeId, dir: 'out'|'in', startClientX, startClientY, curX, curY, moved, hoveredTargetId, twoClick }
  let lastConnectedEdge = null; // { from, to }
  let activeNodeMap = {};

  function getCanvasCoordsFromClient(clientX, clientY) {
    const svg = document.getElementById("bpSvgEdges");
    const vp = document.getElementById("bpViewport");
    if (svg) {
      const r = svg.getBoundingClientRect();
      return {
        x: Math.max(0, Math.round(clientX - r.left)),
        y: Math.max(0, Math.round(clientY - r.top)),
      };
    }
    if (vp) {
      const r = vp.getBoundingClientRect();
      return {
        x: Math.max(0, Math.round(clientX - r.left + vp.scrollLeft)),
        y: Math.max(0, Math.round(clientY - r.top + vp.scrollTop)),
      };
    }
    return { x: clientX, y: clientY };
  }

  function findTargetNodeForWire(clientX, clientY, canvasX, canvasY, sourceNodeId, sourceDir) {
    // 1. Check DOM element directly under cursor first
    const elUnder = document.elementFromPoint(clientX, clientY);
    if (wireDragState) wireDragState.hoveredPin = null;
    if (elUnder) {
      const chip = elUnder.closest(".bp-pin-chip");
      if (chip && wireDragState) {
        wireDragState.hoveredPin = {
          nid: chip.dataset.nid, pinType: chip.dataset.pinType,
          dir: chip.dataset.pinDir,
        };
      }
      const pinIn = elUnder.closest(".bp-pin-hit-in");
      const pinOut = elUnder.closest(".bp-pin-hit-out");
      const nodeCard = elUnder.closest(".bp-node");
      if (pinIn && pinIn.dataset.nid && pinIn.dataset.nid !== sourceNodeId) {
        return pinIn.dataset.nid;
      }
      if (pinOut && pinOut.dataset.nid && pinOut.dataset.nid !== sourceNodeId) {
        return pinOut.dataset.nid;
      }
      if (nodeCard && nodeCard.dataset.nid && nodeCard.dataset.nid !== sourceNodeId) {
        return nodeCard.dataset.nid;
      }
    }
    // 2. Magnetic proximity check (within 32px of target pin or inside target node bounding box)
    const nodes = currentGraph.nodes || [];
    let bestId = null;
    let bestDist = 36;
    for (const n of nodes) {
      if (!n || n.id === sourceNodeId) continue;
      const nx = typeof n.x === "number" ? n.x : 48;
      const ny = typeof n.y === "number" ? n.y : 48;
      // Target pin coordinates: IN pin is at (nx + 18, ny + 84), OUT pin is at (nx + 246, ny + 84)
      const targetPinX = sourceDir === "out" ? nx + 18 : nx + 246;
      const targetPinY = ny + 84;
      const dPin = Math.hypot(canvasX - targetPinX, canvasY - targetPinY);
      if (dPin < bestDist) {
        bestDist = dPin;
        bestId = n.id;
      } else if (canvasX >= nx - 8 && canvasX <= nx + 272 && canvasY >= ny - 8 && canvasY <= ny + 114) {
        if (!bestId) bestId = n.id;
      }
    }
    return bestId;
  }

  function updateWireVisualHighlights() {
    const activeSrcId = wireDragState ? wireDragState.nodeId : null;
    const activeDir = wireDragState ? wireDragState.dir : "out";
    const hoveredId = wireDragState ? wireDragState.hoveredTargetId : null;

    document.querySelectorAll("#bpNodesContainer .bp-node").forEach((nodeEl) => {
      const nid = nodeEl.dataset.nid;
      const isSelected = selectedQuestNode && selectedQuestNode.id === nid;
      const isHoveredTarget = Boolean(activeSrcId && hoveredId === nid && nid !== activeSrcId);
      const isSource = activeSrcId === nid;

      if (isHoveredTarget) {
        nodeEl.style.borderColor = "#7d8a5f";
        nodeEl.style.boxShadow = "0 0 0 3px rgba(16,185,129,0.42), 0 8px 20px rgba(0,0,0,0.65)";
      } else if (isSource) {
        nodeEl.style.borderColor = "#8ab8b8";
        nodeEl.style.boxShadow = "0 0 0 2px rgba(138,184,184,0.45), 0 8px 20px rgba(0,0,0,0.6)";
      } else {
        nodeEl.style.borderColor = isSelected ? "#8ab8b8" : "#303438";
        nodeEl.style.boxShadow = isSelected
          ? "0 0 0 2px rgba(138,184,184,0.28), 0 8px 20px rgba(0,0,0,0.6)"
          : "0 4px 12px rgba(0,0,0,0.45)";
      }

      // Paket H: while wiring, only same-type opposite-direction
      // chips are valid targets (type color); incompatible chips dim.
      const activePinType = wireDragState ? (wireDragState.pinType || "event") : null;
      nodeEl.querySelectorAll(".bp-pin-chip").forEach((chip) => {
        const type = chip.dataset.pinType;
        const dir = chip.dataset.pinDir;
        const color = QUEST_PIN_TYPES[type]?.color || "#a3a49b";
        const isActiveChip = isSource && dir === activeDir && type === activePinType;
        const isValidTarget = Boolean(activeSrcId && nid !== activeSrcId &&
          dir !== activeDir && pinsCompatible(activePinType, type));
        const isSnap = isHoveredTarget && isValidTarget;
        chip.style.borderColor = isSnap ? "#7d8a5f" : (isActiveChip || isValidTarget) ? color : "#3b4044";
        chip.style.background = isSnap ? "rgba(16,185,129,0.35)"
          : (isActiveChip || isValidTarget) ? "rgba(255,255,255,0.10)" : "rgba(255,255,255,0.03)";
        chip.style.color = (isActiveChip || isValidTarget) ? color : "#a3a49b";
        chip.style.opacity = activeSrcId && nid !== activeSrcId && !isValidTarget ? "0.45" : "1";
      });
    });
  }

  function clearActiveWireDrag() {
    if (!wireDragState && !pendingWireFromId) return;
    if (wireDragState && wireDragState._onMove) {
      window.removeEventListener("mousemove", wireDragState._onMove);
    }
    if (wireDragState && wireDragState._onUp) {
      window.removeEventListener("mouseup", wireDragState._onUp);
    }
    wireDragState = null;
    pendingWireFromId = null;
    updateWireVisualHighlights();
    drawSvgEdges(activeNodeMap);
  }

  function startWireConnectionGesture(nodeId, dir, ev, pinType = "event") {
    ev.stopPropagation();
    ev.preventDefault();

    // If already in 2-click mode and user clicks a second node/pin:
    if (wireDragState && wireDragState.nodeId) {
      if (wireDragState.nodeId === nodeId) {
        clearActiveWireDrag();
        return;
      }
      const firstType = wireDragState.pinType || "event";
      // Second click on a pin of the wrong direction/type: prevent.
      if (dir === wireDragState.dir || !pinsCompatible(firstType, pinType)) {
        toastIncompatiblePins(
          wireDragState.dir === "out" ? firstType : pinType,
          wireDragState.dir === "out" ? pinType : firstType);
        clearActiveWireDrag();
        return;
      }
      const fromId = wireDragState.dir === "out" ? wireDragState.nodeId : nodeId;
      const toId = wireDragState.dir === "out" ? nodeId : wireDragState.nodeId;
      clearActiveWireDrag();
      connectBlueprintNodes(fromId, toId, firstType);
      return;
    }

    const pt = getCanvasCoordsFromClient(ev.clientX, ev.clientY);
    pendingWireFromId = dir === "out" ? nodeId : null;
    wireDragState = {
      nodeId,
      dir,
      pinType,
      startClientX: ev.clientX,
      startClientY: ev.clientY,
      curX: pt.x,
      curY: pt.y,
      moved: false,
      hoveredTargetId: null,
      twoClick: false,
      _onMove: null,
      _onUp: null,
    };

    const onMove = (me) => {
      if (!wireDragState) return;
      const dist = Math.hypot(me.clientX - wireDragState.startClientX, me.clientY - wireDragState.startClientY);
      if (dist > 4) wireDragState.moved = true;
      const cur = getCanvasCoordsFromClient(me.clientX, me.clientY);
      wireDragState.curX = cur.x;
      wireDragState.curY = cur.y;
      wireDragState.hoveredTargetId = findTargetNodeForWire(
        me.clientX,
        me.clientY,
        cur.x,
        cur.y,
        wireDragState.nodeId,
        wireDragState.dir
      );
      updateWireVisualHighlights();
      drawSvgEdges(activeNodeMap);
    };

    const onUp = (ue) => {
      if (!wireDragState) return;
      const cur = getCanvasCoordsFromClient(ue.clientX, ue.clientY);
      const targetId =
        findTargetNodeForWire(ue.clientX, ue.clientY, cur.x, cur.y, wireDragState.nodeId, wireDragState.dir) ||
        wireDragState.hoveredTargetId;

      if (targetId && targetId !== wireDragState.nodeId) {
        const fromId = wireDragState.dir === "out" ? wireDragState.nodeId : targetId;
        const toId = wireDragState.dir === "out" ? targetId : wireDragState.nodeId;
        const firstType = wireDragState.pinType || "event";
        const hovered = wireDragState.hoveredPin;
        // Dropped exactly on a pin chip: it must be the opposite
        // direction and the same type, otherwise prevent the wire.
        if (hovered && hovered.nid === targetId &&
            (hovered.dir === wireDragState.dir ||
             !pinsCompatible(firstType, hovered.pinType))) {
          toastIncompatiblePins(
            wireDragState.dir === "out" ? firstType : hovered.pinType,
            wireDragState.dir === "out" ? hovered.pinType : firstType);
          clearActiveWireDrag();
          return;
        }
        clearActiveWireDrag();
        connectBlueprintNodes(fromId, toId, firstType);
        return;
      }

      // If user clicked and released on the starting pin without dragging (>5px), enter 2-Click Mode!
      if (!wireDragState.moved && !wireDragState.twoClick) {
        wireDragState.twoClick = true;
        window.removeEventListener("mouseup", onUp);
        wireDragState._onUp = null;
        updateWireVisualHighlights();
        drawSvgEdges(activeNodeMap);
        return;
      }

      // Otherwise user dragged and dropped onto empty space -> cancel wire cleanly
      clearActiveWireDrag();
    };

    wireDragState._onMove = onMove;
    wireDragState._onUp = onUp;
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
    updateWireVisualHighlights();
    drawSvgEdges(activeNodeMap);
  }

  window.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape" && (wireDragState || pendingWireFromId)) {
      clearActiveWireDrag();
    }
  });

  window.connectBlueprintNodes = connectBlueprintNodes;
  window.disconnectBlueprintEdge = disconnectBlueprintEdge;

  function connectBlueprintNodes(fromId, toId, pinType = "event") {
    if (!fromId || !toId || fromId === toId) return false;
    if (!QUEST_PIN_TYPES[pinType]) {
      toastIncompatiblePins(pinType, pinType);
      return false;
    }
    const nodes = currentGraph.nodes || [];
    const srcNode = nodes.find((x) => x.id === fromId);
    const dstNode = nodes.find((x) => x.id === toId);
    const isDialog = activeSubTab === "dialogs" || String(fromId).startsWith("phr_");
    // Dialog XML has no condlist/on_complete to compile Condition or
    // Action wires into; only Event (next phrase) is honest there.
    if (isDialog && pinType !== "event") {
      (window.showStudioToast || console.log)(
        `Incompatible pins: dialog phrases only carry Event pins (next phrase), not ${QUEST_PIN_TYPES[pinType].label}`, true);
      return false;
    }
    // Condition wires copy the source {...} gate into the target
    // condlist; without a source condition there is nothing honest
    // to compile, so refuse instead of drawing a fake wire. The
    // compile itself (Paket I) lives in studio_quest_wire.js and
    // records token provenance on the edge so disconnect can retract
    // exactly what this wire added -- and nothing the author typed.
    const wire = window.StudioQuestWire;
    // Paket K: pins must exist on the endpoint node kinds (a
    // Condition node has no Action pins, an Action node no
    // Condition pins, dialog phrases Event only), and a kind node
    // with an invalid expression compiles nothing -- refuse the
    // wire instead of drawing a fake one.
    const kindInvolved = Boolean(wire && ((srcNode && wire.isKindNode(srcNode)) ||
                                         (dstNode && wire.isKindNode(dstNode))));
    if (wire && srcNode && !wire.kindAllowsPin(srcNode, pinType, "out")) {
      (window.showStudioToast || console.log)(
        `Incompatible pins: ${wire.nodeKind(srcNode)} node "${fromId}" has no ${QUEST_PIN_TYPES[pinType].label} OUT pin`, true);
      return false;
    }
    if (wire && dstNode && !wire.kindAllowsPin(dstNode, pinType, "in")) {
      (window.showStudioToast || console.log)(
        `Incompatible pins: ${wire.nodeKind(dstNode)} node "${toId}" has no ${QUEST_PIN_TYPES[pinType].label} IN pin`, true);
      return false;
    }
    for (const kn of [srcNode, dstNode]) {
      if (!wire || !kn || !wire.isKindNode(kn)) continue;
      const kind = wire.nodeKind(kn);
      const check = kind === "condition"
        ? wire.normalizeConditionExpr(kn.condition_expr)
        : wire.normalizeActionExpr(kn.action_expr);
      if (!check.ok) {
        (window.showStudioToast || console.log)(
          `${kind} node "${kn.id}": ${check.error} — fix the expression in its inspector first`, true);
        return false;
      }
    }
    if (!isDialog && pinType === "condition" &&
        !(srcNode && wire && wire.nodeKind(srcNode) === "condition")) {
      const srcCond = String((srcNode && (srcNode.cond_0 || srcNode.cond)) || "");
      if (!(srcCond.match(/\{[^}]*\}/g) || []).length) {
        (window.showStudioToast || console.log)(
          `Condition pin: "${fromId}" has no {...} condition in cond_0 to gate "${toId}" with — add one first`, true);
        return false;
      }
    }
    pushGraphUndoState(`Connect ${fromId} -> ${toId} (${pinType})`);
    currentGraph.edges = currentGraph.edges || [];
    const exists = currentGraph.edges.some(
      (e) => e.from === fromId && e.to === toId && edgePinType(e) === pinType);
    let compiled = null;
    let kindSync = null;
    if (!exists) {
      currentGraph.edges.push({
        from: fromId, to: toId, pin_type: pinType,
        from_pin: `${pinType}_out`, to_pin: `${pinType}_in`,
      });
    }
    if (kindInvolved && wire) {
      // Kind wiring compiles through syncKindCompiles (provenance
      // on the kind nodes), never via +<kind>_done tokens.
      kindSync = wire.syncKindCompiles(nodes, currentGraph.edges);
    } else if (!isDialog && wire) {
      const res = wire.compileWire(nodes, fromId, toId, pinType);
      if (res.ok) compiled = res.compiled;
    }
    if (!exists && compiled) {
      const edge = currentGraph.edges[currentGraph.edges.length - 1];
      if (edge) edge.compiled = compiled;
    } else if (exists && compiled) {
      // Reconnecting an existing wire re-adds tokens the author may
      // have deleted by hand; merge that provenance into the edge so
      // a later disconnect still retracts exactly what wiring added.
      const edge = currentGraph.edges.find(
        (e) => e.from === fromId && e.to === toId &&
               edgePinType(e) === pinType);
      if (edge) {
        const prev = edge.compiled || {};
        edge.compiled = {
          ...prev, ...compiled,
          done_token_added: Boolean(prev.done_token_added ||
                                    compiled.done_token_added),
          req_token_added: Boolean(prev.req_token_added ||
                                   compiled.req_token_added),
          give_token_added: Boolean(prev.give_token_added ||
                                    compiled.give_token_added),
          condition_groups_added: Array.from(new Set([
            ...(prev.condition_groups_added || []),
            ...(compiled.condition_groups_added || []),
          ])),
          condition_groups: Array.from(new Set([
            ...(prev.condition_groups || []),
            ...(compiled.condition_groups || []),
          ])),
        };
      }
    }
    lastConnectedEdge = { from: fromId, to: toId, pin_type: pinType };
    clearActiveWireDrag();
    renderBlueprintGraph();
    if (selectedQuestNode) selectBlueprintNode(selectedQuestNode);
    const typeLabel = QUEST_PIN_TYPES[pinType].label;
    const msg = (exists
      ? `Link "${fromId}" (${typeLabel} OUT) -> "${toId}" (${typeLabel} IN) active`
      : `Connected "${fromId}" (${typeLabel} OUT) -> "${toId}" (${typeLabel} IN)`) +
      (kindSync
        ? (kindSync.added.length
            ? ` (compiled into quest fields: ${kindSync.added.join(", ")})`
            : " (no token compiled yet — the chain must reach a quest node)")
        : "");
    (window.showStudioToast || console.log)(msg, false);
    // Paket AO: route through appendStudioLog (Paket AN honesty)
    // instead of a silent raw fetch -- an unrecorded wire entry
    // must be named, not vanish.
    if (window.appendStudioLog) {
      window.appendStudioLog("INFO", msg,
        `Связь узлов: "${fromId}" (${typeLabel} OUT) -> "${toId}" (${typeLabel} IN)`,
        "graph");
    }
    return true;
  }

  // Paket I: remove edges AND retract the tokens those wires had
  // compiled (provenance on edge.compiled; legacy/hand-typed tokens
  // stay). Caller pushes the undo snapshot first, so edge + tokens
  // undo as one step. Returns retracted token strings.
  function removeBlueprintEdges(removed) {
    const removedSet = new Set(removed);
    currentGraph.edges = (currentGraph.edges || [])
      .filter((e) => !removedSet.has(e));
    let retracted = [];
    if (window.StudioQuestWire) {
      retracted = window.StudioQuestWire.retractWires(
        currentGraph.nodes || [], currentGraph.edges, removed);
      // Paket K: kind-node tokens retract through the compile sync
      // (desired set recomputed without the removed wires).
      const sync = window.StudioQuestWire.syncKindCompiles(
        currentGraph.nodes || [], currentGraph.edges);
      retracted = Array.from(new Set([...retracted, ...sync.removed]));
    }
    if (lastConnectedEdge &&
        removed.some((e) => e.from === lastConnectedEdge.from &&
                            e.to === lastConnectedEdge.to)) {
      lastConnectedEdge = null;
    }
    return retracted;
  }

  function disconnectBlueprintEdge(fromId, toId, pinType = null) {
    if (!fromId || !toId) return false;
    const matches = (e) => e.from === fromId && e.to === toId &&
      (!pinType || edgePinType(e) === pinType);
    const removed = (currentGraph.edges || []).filter(matches);
    if (!removed.length) return false;
    pushGraphUndoState(`Disconnect ${fromId} -> ${toId}${pinType ? ` (${pinType})` : ""}`);
    const retracted = removeBlueprintEdges(removed);
    renderBlueprintGraph();
    if (selectedQuestNode) selectBlueprintNode(selectedQuestNode);
    const legacy = removed.some((e) => !e.compiled &&
      !(window.StudioQuestWire &&
        [e.from, e.to].some((id) => {
          const n = (currentGraph.nodes || []).find((x) => x.id === id);
          return n && window.StudioQuestWire.isKindNode(n);
        })));
    const msg = `Disconnected "${fromId}" -> "${toId}"` +
      (retracted.length
        ? ` (retracted compiled token(s): ${retracted.join(", ")})`
        : legacy
          ? " (legacy wire: compiled tokens left untouched — no provenance recorded)"
          : "");
    (window.showStudioToast || console.log)(msg, false);
    if (window.appendStudioLog) {
      window.appendStudioLog("INFO", msg,
        `Удалена связь "${fromId}" -> "${toId}"`, "graph");
    }
    scheduleLiveGraphValidation();
    return true;
  }

  // Paket I: one binding core for the quest inspector picker AND the
  // 3D inspector ("bind quest to this object"). Sets bound_object_id/
  // bound_ref and fills the guided field matching the object type
  // (smart terrain -> target_smart, item -> item_section, else
  // giver_id). Condlist regeneration stays with the quest inspector
  // (guided builder closure); binding from 3D therefore reports that
  // the quest inspector regenerates target/condlist on open/edit --
  // it must not silently claim the condlist already matches.
  function applyQuestBinding(n, kind, refId, obj) {
    if (!n) return null;
    if (!refId) {
      delete n.bound_object_id;
      delete n.bound_ref;
      return { bound: false };
    }
    n.bound_object_id = refId;
    if (kind === "placed") {
      n.bound_ref = obj
        ? { kind: "placed_object", id: obj.id, name: obj.name || obj.id,
            section: obj.section || "", level: obj.level || "" }
        : { kind: "placed_object", id: refId, name: refId };
    } else {
      n.bound_ref = { kind: "spawn", id: refId, name: refId,
        section: (obj && (obj.section_name || obj.section)) || "",
        level: window.currentLevel || "" };
    }
    const section = String(n.bound_ref.section || "");
    const category = String((obj && obj.category) || "");
    let guidedField = "giver_id";
    if (section.includes("smart_terrain")) {
      n.target_smart = n.bound_ref.name;
      guidedField = "target_smart";
    } else if (category === "item" || section.includes("quest_")) {
      n.item_section = section || n.bound_ref.name;
      guidedField = "item_section";
    } else {
      n.giver_id = (obj && obj.story_id) || n.bound_ref.name;
    }
    return { bound: true, guidedField, boundRef: n.bound_ref };
  }

  // 3D-inspector API: which quest nodes are bound to this object,
  // bind a node directly, or jump to a node in the quest tab.
  window.questNodesBoundTo = function (refIds) {
    const nodes = (currentGraph && currentGraph.nodes) || [];
    const bound = window.StudioQuestWire
      ? window.StudioQuestWire.boundQuestNodes(nodes, refIds)
      : [];
    return bound.map((n) => ({
      id: n.id,
      title: n.title_en || n.title_text || n.title || n.id,
      bound_object_id: n.bound_object_id || "",
    }));
  };
  window.questNodesForBinding = function () {
    return ((currentGraph && currentGraph.nodes) || [])
      .filter((n) => n && n.id && !String(n.id).startsWith("phr_") &&
        !(window.StudioQuestWire &&
          window.StudioQuestWire.isKindNode(n)))
      .map((n) => ({
        id: n.id,
        title: n.title_en || n.title_text || n.title || n.id,
        bound_object_id: n.bound_object_id || "",
      }));
  };
  window.bindQuestNodeToObject = function (nodeId, kind, refId, obj) {
    const n = ((currentGraph && currentGraph.nodes) || [])
      .find((x) => x.id === nodeId);
    if (!n || !refId) return { ok: false, error: "node_or_ref_missing" };
    if (window.StudioQuestWire &&
        window.StudioQuestWire.isKindNode(n)) {
      return { ok: false, error: "kind_node_not_bindable" };
    }
    pushGraphUndoState(`Bind ${nodeId} to ${refId} (from 3D inspector)`);
    const res = applyQuestBinding(n, kind, refId, obj || null);
    renderBlueprintGraph();
    scheduleLiveGraphValidation();
    return { ok: true, node_id: nodeId, ...res };
  };
  window.openQuestNodeInQuestTab = function (nodeId) {
    const n = ((currentGraph && currentGraph.nodes) || [])
      .find((x) => x.id === nodeId);
    if (!n) return false;
    if (typeof window.switchTab === "function") window.switchTab("quests");
    selectBlueprintNode(n);
    document.querySelector(
      `#bpNodesContainer .bp-node[data-nid="${CSS.escape(n.id)}"]`)
      ?.scrollIntoView({ behavior: "smooth", block: "nearest",
                         inline: "nearest" });
    return true;
  };

  function renderBlueprintGraph() {
    const container = document.getElementById("bpNodesContainer");
    const svg = document.getElementById("bpSvgEdges");
    const vp = document.getElementById("bpViewport");
    if (!container || !svg) return;

    container.style.pointerEvents = "none";
    if (vp && !vp._wireBgBound) {
      vp._wireBgBound = true;
      vp.addEventListener("mousedown", (ev) => {
        if (ev.target === vp || ev.target === svg || ev.target === container) {
          if (wireDragState || pendingWireFromId) {
            clearActiveWireDrag();
          }
        }
      });
    }

    container.innerHTML = "";
    const nodes = currentGraph.nodes || [];
    const nodeMap = {};
    activeNodeMap = nodeMap;

    nodes.forEach((n, idx) => {
      if (typeof n.x !== "number") n.x = 48 + (idx % 3) * 312;
      if (typeof n.y !== "number") n.y = 48 + Math.floor(idx / 3) * 144;
      nodeMap[n.id] = n;

      const isSelected = selectedQuestNode && selectedQuestNode.id === n.id;
      const div = document.createElement("div");
      div.className = "bp-node" + (isSelected ? " selected" : "");
      div.style.cssText = `left:${n.x}px;top:${n.y}px;width:264px;border-radius:6px;background:#202326;border:1.5px solid ${isSelected ? "#8ab8b8" : "#303438"};box-shadow:${isSelected ? "0 0 0 2px rgba(138,184,184,0.28), 0 8px 20px rgba(0,0,0,0.6)" : "0 4px 12px rgba(0,0,0,0.45)"};overflow:hidden;position:absolute;z-index:${isSelected ? 35 : 10};user-select:none;pointer-events:auto;transition:box-shadow 0.12s, border-color 0.12s;`;
      div.dataset.nid = n.id;
      const nodeKind = window.StudioQuestWire
        ? window.StudioQuestWire.nodeKind(n) : "quest";
      div.dataset.nodeKind = nodeKind;
      div.classList.add(`bp-node-kind-${nodeKind}`);

      const isDialogNode = activeSubTab === "dialogs" || String(n.id).startsWith("phr_");
      const depthCol = typeof n.depth_col === "number" ? n.depth_col : idx;
      const rawTextEn = (n.descr_text || n.descr_en || n.text_en || n.title_text || "").trim();
      const rawTextRu = (n.descr_ru || n.title_ru || "").trim();
      const displayBody = window.currentLang === "ru" ? (rawTextRu || rawTextEn) : (rawTextEn || rawTextRu);

      let hdrBg = "linear-gradient(90deg,#174b50,#202326)";
      let hdrBorder = "#174b50";
      let badgeLabel = `Task #${idx + 1}`;
      let headerTitle = (window.currentLang === "ru" ? (n.title_ru || n.title || n.title_text) : (n.title_en || n.title_text || n.title)) || n.id;

      if (isDialogNode) {
        const phrNum = String(n.id).replace(/^phr_/, "");
        const isEntry = phrNum === "0";
        const isActor = isEntry || depthCol % 2 === 1;
        if (isEntry) {
          hdrBg = "linear-gradient(90deg,#174b50,#202326)";
          hdrBorder = "#8ab8b8";
          badgeLabel = "Entry";
          headerTitle = `Phrase #0 (Start)`;
        } else if (isActor) {
          hdrBg = "linear-gradient(90deg,#3e4630,#202326)";
          hdrBorder = "#7d8a5f";
          badgeLabel = "Actor";
          headerTitle = `Phrase #${phrNum}`;
        } else {
          hdrBg = "linear-gradient(90deg,#8ab8b8,#202326)";
          hdrBorder = "#a9c8c4";
          badgeLabel = "NPC";
          headerTitle = `Phrase #${phrNum}`;
        }
      } else if (nodeKind === "condition") {
        hdrBg = "linear-gradient(90deg,#2e3527,#202326)";
        hdrBorder = "#a9b287";
        badgeLabel = "CONDITION";
      } else if (nodeKind === "action") {
        hdrBg = "linear-gradient(90deg,#51583b,#202326)";
        hdrBorder = "#a9b287";
        badgeLabel = "ACTION";
      } else if (n.storyline || (n.id && n.id.includes("lttz"))) {
        hdrBg = "linear-gradient(90deg,#51583b,#202326)";
        hdrBorder = "#51583b";
        badgeLabel = `Story #${idx + 1}`;
      }

      const kindExpr = nodeKind === "condition" ? (n.condition_expr || "")
        : nodeKind === "action" ? (n.action_expr || "") : "";
      const bodyTextFormatted = kindExpr
        ? `<code style="font-family:monospace;font-size:11px;color:${nodeKind === "condition" ? "#a9b287" : "#a9b287"};">${escapeHtml(kindExpr.slice(0, 135))}${kindExpr.length > 135 ? "…" : ""}</code>` +
          (displayBody ? `<div style="color:#a3a49b;font-size:10.5px;">${escapeHtml(displayBody.slice(0, 80))}</div>` : "")
        : displayBody && displayBody !== n.title_id
          ? escapeHtml(displayBody.slice(0, 135)) + (displayBody.length > 135 ? "…" : "")
          : `<span style="color:#777873;font-style:italic;">[Dialog Entry / Condition Gate]</span>`;

      // Paket H typed pin chips: Event/Condition/Action on both
      // sides (dialog phrases only Event -- dialog XML cannot carry
      // condlist/effect wires). Event chips keep the legacy
      // bp-pin-hit-in/out classes for QA/selftest compatibility.
      const pinChip = (type, dir) => {
        const spec = QUEST_PIN_TYPES[type];
        const legacyCls = type === "event" ? (dir === "in" ? " bp-pin-hit-in" : " bp-pin-hit-out") : "";
        const dot = `<span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:${spec.color};flex:none;"></span>`;
        const label = dir === "in" ? `${dot}${spec.short}` : `${spec.short}${dot}`;
        return `<span class="bp-pin-chip${legacyCls}" data-nid="${escapeHtml(n.id)}" data-pin-type="${type}" data-pin-dir="${dir}" title="${spec.label} ${dir === "in" ? "IN" : "OUT"} (${dir === "in" ? spec.inLabel : spec.outLabel}) — drag or click to connect ${spec.label}->${spec.label} only (right-click disconnects ${spec.label} ${dir === "in" ? "incoming" : "outgoing"})" style="cursor:crosshair;font-size:9.5px;font-weight:700;color:#a3a49b;padding:3px 4px;border-radius:4px;background:rgba(255,255,255,0.03);border:1px solid #3b4044;display:inline-flex;align-items:center;gap:3px;">${label}</span>`;
      };
      // Paket K: chips follow the node kind's pins (condition:
      // Ev in/out + Co out; action: Ev + Ac in/out; dialog Ev).
      const kindPins = (window.StudioQuestWire &&
        window.StudioQuestWire.KIND_PINS[nodeKind]) ||
        ["event_in", "condition_in", "action_in",
         "event_out", "condition_out", "action_out"];
      const inChips = ["event", "condition", "action"]
        .filter((t) => kindPins.includes(`${t}_in`))
        .map((t) => pinChip(t, "in")).join("");
      const outChips = ["event", "condition", "action"]
        .filter((t) => kindPins.includes(`${t}_out`))
        .map((t) => pinChip(t, "out")).join("");

      div.innerHTML = `
        <div class="bp-node-header" style="background:${hdrBg};border-left:3px solid ${hdrBorder};padding:6px 10px;display:flex;align-items:center;justify-content:space-between;gap:6px;border-bottom:1px solid rgba(255,255,255,0.08);cursor:grab;">
          <span style="font-size:11.5px;font-weight:700;color:#f0eee6;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escapeHtml(headerTitle)}</span>
          <span style="font-size:10px;font-weight:600;padding:1px 6px;border-radius:4px;background:rgba(0,0,0,0.4);color:#bdbcb2;white-space:nowrap;">${badgeLabel}</span>
        </div>
        <div class="bp-node-body" style="padding:8px 10px;display:flex;flex-direction:column;gap:6px;">
          <div style="font-size:11.5px;line-height:1.38;color:#e9e7de;min-height:32px;max-height:50px;overflow:hidden;">${bodyTextFormatted}</div>
          ${n.bound_object_id ? `<div class="bp-bound-chip" title="Bound to placed object ${escapeHtml(n.bound_object_id)}" style="font-size:10.5px;font-weight:700;color:#d6a055;background:rgba(197,138,58,0.14);border:1px solid #c58a3a;padding:2px 7px;border-radius:4px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">Bound: ${escapeHtml((n.bound_ref && (n.bound_ref.name || n.bound_ref.id)) || n.bound_object_id)}</div>` : ""}
          <div class="bp-pin-row" style="display:flex;align-items:center;justify-content:space-between;gap:4px;padding-top:4px;border-top:1px solid #303438;user-select:none;">
            <span style="display:inline-flex;gap:3px;">${inChips}</span>
            <span class="bp-node-id" style="font-size:8.5px;color:#777873;font-family:monospace;max-width:76px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="${escapeHtml(n.id)} (${n.x},${n.y})">${escapeHtml(n.id)}</span>
            <span style="display:inline-flex;gap:3px;">${outChips}</span>
          </div>
        </div>
      `;

      div.querySelectorAll(".bp-pin-chip").forEach((chip) => {
        const pinType = chip.dataset.pinType;
        const dir = chip.dataset.pinDir;
        chip.addEventListener("mousedown", (ev) => {
          if (ev.button !== 0) return;
          startWireConnectionGesture(n.id, dir, ev, pinType);
        });
        // Right-click disconnects wires of this pin type/direction.
        chip.addEventListener("contextmenu", (ev) => {
          ev.preventDefault();
          ev.stopPropagation();
          const mine = (currentGraph.edges || []).filter(
            (e) => (dir === "out" ? e.from === n.id : e.to === n.id) &&
              edgePinType(e) === pinType);
          if (mine.length) {
            pushGraphUndoState(`Disconnect ${pinType} ${dir} ${n.id}`);
            const retracted = removeBlueprintEdges(mine);
            renderBlueprintGraph();
            if (selectedQuestNode) selectBlueprintNode(selectedQuestNode);
            (window.showStudioToast || console.log)(
              `Removed ${mine.length} ${QUEST_PIN_TYPES[pinType].label} ${dir === "out" ? "outgoing" : "incoming"} link(s) ${dir === "out" ? "from" : "to"} "${n.id}"` +
              (retracted.length ? ` (retracted: ${retracted.join(", ")})` : ""), false);
            scheduleLiveGraphValidation();
          }
        });
      });

      // Dropping an active wire anywhere on the node card completes
      // it with the wire's pin type (dropping on a specific chip is
      // compatibility-checked in the wire gesture itself).
      div.addEventListener("mouseup", (ev) => {
        if (wireDragState && wireDragState.nodeId && wireDragState.nodeId !== n.id &&
            !ev.target.closest(".bp-pin-chip")) {
          ev.stopPropagation();
          const fromId = wireDragState.dir === "out" ? wireDragState.nodeId : n.id;
          const toId = wireDragState.dir === "out" ? n.id : wireDragState.nodeId;
          const pinType = wireDragState.pinType || "event";
          clearActiveWireDrag();
          connectBlueprintNodes(fromId, toId, pinType);
        }
      });

      let dragging = false, startX = 0, startY = 0, origX = 0, origY = 0;
      div.addEventListener("click", (ev) => {
        if (ev.target.closest(".bp-pin-chip")) return;
        selectBlueprintNode(n);
      });
      div.addEventListener("mousedown", (ev) => {
        if (ev.button !== 0) return;
        if (ev.target.closest(".bp-pin-chip")) return;
        ev.stopPropagation();
        // If 2-click wire mode is active, clicking anywhere on another node bubble connects it!
        if (wireDragState && wireDragState.nodeId && wireDragState.nodeId !== n.id) {
          const fromId = wireDragState.dir === "out" ? wireDragState.nodeId : n.id;
          const toId = wireDragState.dir === "out" ? n.id : wireDragState.nodeId;
          const pinType = wireDragState.pinType || "event";
          clearActiveWireDrag();
          connectBlueprintNodes(fromId, toId, pinType);
          return;
        }
        selectBlueprintNode(n);
        dragging = true;
        let _dragUndoPushed = false;
        startX = ev.clientX;
        startY = ev.clientY;
        origX = n.x;
        origY = n.y;
        let _edgeRaf = 0;
        const onMove = (me) => {
          if (!dragging) return;
          if (!_dragUndoPushed && (Math.abs(me.clientX - startX) > 3 || Math.abs(me.clientY - startY) > 3)) {
            const savedX = n.x, savedY = n.y;
            n.x = origX;
            n.y = origY;
            pushGraphUndoState(`Move ${n.id}`);
            n.x = savedX;
            n.y = savedY;
            _dragUndoPushed = true;
          }
          n.x = snapCoordToGrid(Math.max(12, origX + (me.clientX - startX)));
          n.y = snapCoordToGrid(Math.max(12, origY + (me.clientY - startY)));
          div.style.left = n.x + "px";
          div.style.top = n.y + "px";
          const coordLabel = div.querySelector(".bp-node-id");
          if (coordLabel) coordLabel.textContent = `${n.id}`;
          if (!_edgeRaf) {
            _edgeRaf = requestAnimationFrame(() => {
              _edgeRaf = 0;
              drawSvgEdges(nodeMap);
            });
          }
        };
        const onUp = () => {
          dragging = false;
          window.removeEventListener("mousemove", onMove);
          window.removeEventListener("mouseup", onUp);
          scheduleGraphPersistence(); // Paket L: persist position
        };
        window.addEventListener("mousemove", onMove);
        window.addEventListener("mouseup", onUp);
      });

      container.appendChild(div);
    });

    updateWireVisualHighlights();
    drawSvgEdges(nodeMap);
    syncGraphUndoButtons();
    if (lastGraphValidation) renderGraphValidation(lastGraphValidation);
    scheduleLiveGraphValidation();
    if (nodes.length && !selectedQuestNode) selectBlueprintNode(nodes[0]);
    // Paket L: every graph mutation path renders; the signature
    // guard keeps pure re-renders/selection from re-saving.
    scheduleGraphPersistence();
  }

  function computeBezierPathBetweenCoords(x1, y1, x2, y2, srcNode, dstNode) {
    const NODE_W = 264;
    const NODE_H = 104;
    if (srcNode && dstNode) {
      const sameCol = Math.abs(dstNode.x - srcNode.x) < 40;
      const goingRight = dstNode.x >= srcNode.x + 40;
      if (goingRight) {
        const dx = Math.max(45, Math.abs(x2 - x1) * 0.45);
        return `M ${x1} ${y1} C ${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}`;
      } else if (sameCol && dstNode.y > srcNode.y) {
        const sx = srcNode.x + NODE_W * 0.5;
        const sy = srcNode.y + NODE_H;
        const tx = dstNode.x + NODE_W * 0.5;
        const ty = dstNode.y;
        const dy = Math.max(24, (ty - sy) * 0.45);
        return `M ${sx} ${sy} C ${sx} ${sy + dy}, ${tx} ${ty - dy}, ${tx} ${ty}`;
      } else if (!goingRight && Math.abs(dstNode.y - srcNode.y) < 55) {
        const sx = srcNode.x;
        const sy = srcNode.y + 84;
        const tx = dstNode.x + NODE_W;
        const ty = dstNode.y + 84;
        const dx = Math.max(45, Math.abs(sx - tx) * 0.45);
        return `M ${sx} ${sy} C ${sx - dx} ${sy}, ${tx + dx} ${ty}, ${tx} ${ty}`;
      } else {
        const midY = srcNode.y < dstNode.y ? srcNode.y + NODE_H + 28 : srcNode.y - 28;
        return `M ${x1} ${y1} C ${x1 + 36} ${y1}, ${x1 + 36} ${midY}, ${(x1 + x2) * 0.5} ${midY} S ${x2 - 36} ${y2}, ${x2} ${y2}`;
      }
    }
    const dx = Math.max(48, Math.abs(x2 - x1) * 0.45);
    return `M ${x1} ${y1} C ${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}`;
  }

  function drawSvgEdges(nodeMap) {
    const svg = document.getElementById("bpSvgEdges");
    if (!svg) return;
    svg.style.pointerEvents = "none";
    const edges = currentGraph.edges || [];
    const NODE_W = 264;
    const PIN_Y_OFFSET = 84;

    let html = `<defs>
      <marker id="bpArrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
        <path d="M 0 1.5 L 9 5 L 0 8.5 z" fill="#8ab8b8"/>
      </marker>
      <marker id="bpArrowActive" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
        <path d="M 0 1.5 L 9 5 L 0 8.5 z" fill="#7d8a5f"/>
      </marker>
      <marker id="bpArrowDanger" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
        <path d="M 0 1.5 L 9 5 L 0 8.5 z" fill="#d29a86"/>
      </marker>
      ${Object.entries(QUEST_PIN_TYPES).map(([t, spec]) =>
        `<marker id="bpArrow-${t}" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M 0 1.5 L 9 5 L 0 8.5 z" fill="${spec.color}"/></marker>`).join("")}
    </defs>`;

    edges.forEach((e) => {
      const src = nodeMap[e.from];
      const dst = nodeMap[e.to];
      if (!src || !dst) return;

      // Parallel typed wires between the same nodes get a small
      // vertical offset per pin type so Event/Condition/Action
      // lines do not paint over each other.
      const pinTypeForOffset = edgePinType(e);
      const yOff = pinTypeForOffset === "event" ? -7
        : pinTypeForOffset === "action" ? 7 : 0;
      const x1 = src.x + NODE_W;
      const y1 = src.y + PIN_Y_OFFSET + yOff;
      const x2 = dst.x;
      const y2 = dst.y + PIN_Y_OFFSET + yOff;
      const path = computeBezierPathBetweenCoords(x1, y1, x2, y2, src, dst);
      const pinType = edgePinType(e);
      const isRecent = lastConnectedEdge && lastConnectedEdge.from === e.from && lastConnectedEdge.to === e.to &&
        (!lastConnectedEdge.pin_type || lastConnectedEdge.pin_type === pinType);
      // Recent wire stays in its pin-type color (thicker), so the
      // type is never hidden by the "just connected" highlight.
      const strokeColor = QUEST_PIN_TYPES[pinType].color;
      const markerUrl = `url(#bpArrow-${pinType})`;
      const strokeW = isRecent ? "3.2" : "2.2";

      html += `<g class="bp-edge-group" data-from="${escapeHtml(e.from)}" data-to="${escapeHtml(e.to)}" data-pin-type="${pinType}">
        <path class="bp-edge-hit" data-from="${escapeHtml(e.from)}" data-to="${escapeHtml(e.to)}" data-pin-type="${pinType}" d="${path}" stroke="transparent" stroke-width="14" fill="none" style="pointer-events:stroke;cursor:pointer;"><title>${QUEST_PIN_TYPES[pinType].label} wire — click to disconnect: ${escapeHtml(e.from)} -> ${escapeHtml(e.to)}</title></path>
        <path class="bp-edge-line" data-from="${escapeHtml(e.from)}" data-to="${escapeHtml(e.to)}" data-pin-type="${pinType}" d="${path}" stroke="${strokeColor}" stroke-width="${strokeW}" fill="none" marker-end="${markerUrl}" opacity="0.92" style="pointer-events:none;transition:stroke 0.12s, stroke-width 0.12s;"></path>
      </g>`;
    });

    // Render live rubber-band wire while dragging or in 2-click connection mode
    if (wireDragState && wireDragState.nodeId && nodeMap[wireDragState.nodeId]) {
      const srcNode = nodeMap[wireDragState.nodeId];
      const hoveredNode = wireDragState.hoveredTargetId ? nodeMap[wireDragState.hoveredTargetId] : null;
      let x1, y1, x2, y2;
      if (wireDragState.dir === "out") {
        x1 = srcNode.x + NODE_W;
        y1 = srcNode.y + PIN_Y_OFFSET;
        x2 = hoveredNode ? hoveredNode.x : wireDragState.curX;
        y2 = hoveredNode ? hoveredNode.y + PIN_Y_OFFSET : wireDragState.curY;
      } else {
        x1 = hoveredNode ? hoveredNode.x + NODE_W : wireDragState.curX;
        y1 = hoveredNode ? hoveredNode.y + PIN_Y_OFFSET : wireDragState.curY;
        x2 = srcNode.x;
        y2 = srcNode.y + PIN_Y_OFFSET;
      }
      const livePath = computeBezierPathBetweenCoords(x1, y1, x2, y2, null, null);
      const liveType = wireDragState.pinType || "event";
      const hoveredPin = wireDragState.hoveredPin;
      const liveBad = hoveredPin && hoveredPin.nid !== wireDragState.nodeId &&
        (hoveredPin.dir === wireDragState.dir || !pinsCompatible(liveType, hoveredPin.pinType));
      const liveColor = liveBad ? "#d29a86" : QUEST_PIN_TYPES[liveType].color;
      html += `<path id="bpLiveDragWire" d="${livePath}" stroke="${liveColor}" stroke-width="2.8" stroke-dasharray="6,4" fill="none" marker-end="url(#bpArrowActive)" style="pointer-events:none;opacity:0.98;"/>`;
    }

    svg.innerHTML = html;
    svg.querySelectorAll(".bp-edge-hit").forEach((hitEl) => {
      const grp = hitEl.parentElement;
      const visibleLine = grp?.querySelector(".bp-edge-line");
      hitEl.addEventListener("mouseenter", () => {
        if (visibleLine) {
          visibleLine.setAttribute("stroke", "#d29a86");
          visibleLine.setAttribute("stroke-width", "3.2");
          visibleLine.setAttribute("marker-end", "url(#bpArrowDanger)");
        }
      });
      hitEl.addEventListener("mouseleave", () => {
        if (visibleLine) {
          const isRecent =
            lastConnectedEdge &&
            lastConnectedEdge.from === hitEl.dataset.from &&
            lastConnectedEdge.to === hitEl.dataset.to;
          const pinType = hitEl.dataset.pinType || "event";
          visibleLine.setAttribute("stroke", QUEST_PIN_TYPES[pinType]?.color || "#8ab8b8");
          visibleLine.setAttribute("stroke-width", isRecent ? "3.2" : "2.2");
          visibleLine.setAttribute("marker-end", `url(#bpArrow-${pinType})`);
        }
      });
      hitEl.addEventListener("click", (ev) => {
        ev.stopPropagation();
        disconnectBlueprintEdge(hitEl.dataset.from, hitEl.dataset.to, hitEl.dataset.pinType || null);
      });
    });
  }

  const EMPTY_QUEST_PRESETS = { templates: [], npcs: [], locations: [], items: [] };
  let cachedQuestPresets = null;
  let _questPresetsPromise = null;
  async function ensureQuestPresetsLoaded() {
    if (cachedQuestPresets) return cachedQuestPresets;
    if (!_questPresetsPromise) {
      _questPresetsPromise = fetch("/api/quests/campaign_templates")
        .then(async (r) => {
          const d = await r.json().catch(() => null);
          if (!r.ok || !d || d.ok === false) {
            throw new Error(window.studioBackendError(d, r.status));
          }
          if (d.custom_templates_warning) {
            (window.showStudioToast || console.error)(
              String(d.custom_templates_warning), true);
          }
          cachedQuestPresets = {
            templates: Array.isArray(d.templates) ? d.templates : [],
            npcs: Array.isArray(d.npcs) ? d.npcs : [],
            locations: Array.isArray(d.locations) ? d.locations : [],
            items: Array.isArray(d.items) ? d.items : [],
          };
          return cachedQuestPresets;
        })
        .catch((err) => {
          // Fehler nicht cachen: naechster Aufruf darf es erneut versuchen.
          // Paket AM: was silent -- the inspector showed empty
          // template/NPC/item dropdowns as if none existed.
          _questPresetsPromise = null;
          (window.showStudioToast || console.error)(
            "Quest presets could not be loaded (" +
            String((err && err.message) || err) +
            ") -- template/NPC/location/item lists are empty for now; reopen the node to retry.",
            true);
          return EMPTY_QUEST_PRESETS;
        });
    }
    return _questPresetsPromise;
  }

  // Paket K: Condition/Action inspector. Kind nodes compile into
  // neighbouring quest fields (syncKindCompiles provenance shown
  // below); saving persists node_kind + expression only, never a
  // task section.
  function renderKindNodeInspector(n, body) {
    const wire = window.StudioQuestWire;
    const kind = wire ? wire.nodeKind(n) : n.node_kind;
    const isCondition = kind === "condition";
    const exprField = isCondition ? "condition_expr" : "action_expr";
    const color = isCondition ? "#a9b287" : "#a9b287";
    const label = isCondition ? "Condition" : "Action";
    const outgoing = (currentGraph.edges || []).filter((e) => e.from === n.id);
    const incoming = (currentGraph.edges || []).filter((e) => e.to === n.id);
    const compiledInto = Array.isArray(n.compiled_into) ? n.compiled_into : [];
    const outPinTypes = ["event", "condition", "action"].filter(
      (t) => !wire || wire.kindAllowsPin(n, t, "out"));
    body.innerHTML = `
      <div style="font-size:11px;font-weight:700;color:${color};text-transform:uppercase;letter-spacing:0.05em;">
        ${label} Node Inspector (compiles into quest fields, not a task)
      </div>
      <label style="font-size:12px;">Node ID:
        <input type="text" id="qiNodeId" class="search-box" value="${escapeHtml(n.id || "")}" style="margin-top:3px;font-family:monospace;">
      </label>
      <label style="font-size:12px;">Title (EN):
        <input type="text" id="qiTitleEn" class="search-box" value="${escapeHtml(n.title_en || n.title || "")}" style="margin-top:3px;">
      </label>
      <label style="font-size:12px;">${isCondition
        ? "Condition expression (<code>condition_expr</code> — condlist gate, e.g. <code>{=actor_has_item(medkit)}</code>, <code>{+info}</code>, <code>{-info}</code>)"
        : "Action expression (<code>action_expr</code> — effects, e.g. <code>%=give_task(custom_quest_2)%</code>, <code>+info</code>, <code>%=reward_random_money(1000:2000)%</code>)"}:
        <textarea id="qiKindExpr" class="search-box" rows="2" style="margin-top:3px;font-family:monospace;font-size:11px;">${escapeHtml(n[exprField] || "")}</textarea>
      </label>
      <div id="qiKindExprStatus" style="font-size:11px;color:#a3a49b;"></div>
      <div style="background:#1d2123;border:1px solid #174b50;border-radius:6px;padding:8px;display:flex;flex-direction:column;gap:5px;">
        <div style="font-size:11px;font-weight:700;color:${color};">Compiled into quest fields</div>
        <div id="qiKindCompiled" style="font-size:11px;color:#bdbcb2;font-family:monospace;">${
          compiledInto.length
            ? compiledInto.map((r) => `${escapeHtml(r.token)} → ${escapeHtml(r.node_id)}.${escapeHtml(r.field)}`).join("<br>")
            : (isCondition
                ? "Nothing yet — wire Condition OUT (or Event OUT) into a quest node."
                : "Nothing yet — wire Action OUT into a quest, quest Action OUT into this node, or Event flow through it.")}
        </div>
        <div style="font-size:10.5px;color:#a3a49b;">${isCondition
          ? "Event flow quest → Condition → quest compiles {+quest_done} + this gate into the target cond_0. Disconnecting retracts exactly these tokens."
          : "Event flow quest → Action → quest compiles these effects into the first quest on_complete and {+quest_done} into the target cond_0. Without a predecessor quest, effects go to the target on_init."}</div>
      </div>
      <div style="background:#1d2123;border:1px solid #174b50;border-radius:6px;padding:8px;display:flex;flex-direction:column;gap:5px;">
        <div style="font-size:11px;font-weight:700;color:#8ab8b8;">Wires</div>
        <div style="font-size:11px;color:#bdbcb2;">In: ${incoming.length ? incoming.map((e) => escapeHtml(e.from)).join(", ") : "None"} · Out: ${
          outgoing.length ? outgoing.map((e) => { const pt = edgePinType(e); return `<span class="bp-unlink-pill" data-target="${escapeHtml(e.to)}" data-pin-type="${pt}" title="Click to disconnect ${pt} wire ${escapeHtml(n.id)} -> ${escapeHtml(e.to)}" style="display:inline-flex;align-items:center;gap:4px;background:#303438;border:1px solid #3b4044;padding:2px 6px;border-radius:4px;margin-right:4px;cursor:pointer;color:#e9e7de;font-family:monospace;font-size:11px;"><span style="display:inline-block;width:7px;height:7px;border-radius:50%;background:${QUEST_PIN_TYPES[pt].color};"></span>${escapeHtml(e.to)} <b style="color:#d29a86;">x</b></span>`; }).join("") : "None"}</div>
        <div style="display:flex;gap:5px;">
          <select id="qiNextQuestSelect" class="search-box" style="flex:1;font-size:11px;padding:4px;">
            <option value="">-- Connect OUT to node (IN) --</option>
            ${(currentGraph.nodes || []).filter((x) => x.id !== n.id).map((x) => `<option value="${escapeHtml(x.id)}">${escapeHtml(x.id)} — ${escapeHtml(x.title_en || x.title || "")}</option>`).join("")}
          </select>
          <select id="qiLinkPinType" class="search-box" title="Pin type for the new wire" style="width:104px;font-size:11px;padding:4px;">
            ${outPinTypes.map((t) => `<option value="${t}">${QUEST_PIN_TYPES[t].short} ${QUEST_PIN_TYPES[t].label}</option>`).join("")}
          </select>
          <button class="btn" id="btnLinkNextQuest" style="padding:4px 9px;font-size:11px;border-color:#8ab8b8;color:#8ab8b8;white-space:nowrap;">Link</button>
        </div>
      </div>
      <button class="btn primary" id="btnSaveKindNode" style="padding:8px;font-weight:700;">Save ${label} Node (kind + expression)</button>
      <div id="qiSaveMsg" style="font-size:12px;color:#a9b287;"></div>
    `;
    const exprEl = document.getElementById("qiKindExpr");
    const statusEl = document.getElementById("qiKindExprStatus");
    const showExprStatus = () => {
      if (!wire || !statusEl) return;
      const check = isCondition
        ? wire.normalizeConditionExpr(n[exprField])
        : wire.normalizeActionExpr(n[exprField]);
      statusEl.style.color = check.ok ? "#a9b287" : "#d29a86";
      statusEl.textContent = check.ok
        ? `Valid — canonical: ${check.canonical}`
        : `Invalid: ${check.error} (compiled tokens retracted until fixed)`;
    };
    showExprStatus();
    exprEl?.addEventListener("focus", () => {
      pushGraphUndoState(`Edit ${n.id} ${exprField}`);
    });
    exprEl?.addEventListener("input", () => {
      n[exprField] = exprEl.value;
      if (wire) wire.syncKindCompiles(currentGraph.nodes || [],
                                     currentGraph.edges || []);
      showExprStatus();
      renderBlueprintGraph();
      scheduleLiveGraphValidation();
    });
    body.querySelectorAll(".bp-unlink-pill").forEach((pill) =>
      pill.addEventListener("click", () =>
        disconnectBlueprintEdge(n.id, pill.dataset.target,
                                pill.dataset.pinType)));
    document.getElementById("btnLinkNextQuest")?.addEventListener("click", () => {
      const targetId = document.getElementById("qiNextQuestSelect")?.value;
      const pinType = document.getElementById("qiLinkPinType")?.value || "event";
      if (targetId) connectBlueprintNodes(n.id, targetId, pinType);
    });
    document.getElementById("btnSaveKindNode")?.addEventListener("click", async () => {
      const msgEl = document.getElementById("qiSaveMsg");
      const check = wire ? (isCondition
        ? wire.normalizeConditionExpr(exprEl?.value)
        : wire.normalizeActionExpr(exprEl?.value)) : { ok: true };
      if (!check.ok) {
        if (msgEl) {
          msgEl.style.color = "#d29a86";
          msgEl.textContent = `Not saved: ${check.error}`;
        }
        return;
      }
      pushGraphUndoState(`Save ${n.id}`);
      if (!renameGraphNode(
          n, document.getElementById("qiNodeId").value.trim() || n.id)) {
        return;
      }
      n.title_en = document.getElementById("qiTitleEn").value;
      n.title = n.title_en;
      n[exprField] = check.canonical || exprEl.value;
      if (exprEl) exprEl.value = n[exprField];
      if (wire) wire.syncKindCompiles(currentGraph.nodes || [],
                                     currentGraph.edges || []);
      renderBlueprintGraph();
      renderQuestSidebarList();
      scheduleLiveGraphValidation();
      try {
        const res = await fetch("/api/quests/save_node", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            quest_id: n.id,
            node_kind: kind,
            [exprField]: n[exprField],
            title_en: n.title_en,
            custom: true,
          }),
        });
        const out = await res.json().catch(() => ({}));
        if (!res.ok || out.ok === false) {
          throw new Error(out.error || `HTTP ${res.status}`);
        }
        if (msgEl) {
          msgEl.style.color = "#a9b287";
          msgEl.textContent =
            `Saved ${label} node (kind + expression; no task section). ` +
            `Compiled tokens live in the wired quest fields — save those quests too.`;
        }
      } catch (err) {
        if (msgEl) {
          msgEl.style.color = "#d29a86";
          msgEl.textContent = `Save failed: ${err.message || err}`;
        }
      }
    });
  }

  async function selectBlueprintNode(n) {
    selectedQuestNode = n;
    scheduleGraphPersistence(); // Paket L: selection survives reload
    document.querySelectorAll("#bpNodesContainer .bp-node").forEach((el) => {
      const isSel = el.dataset.nid === n.id;
      el.classList.toggle("selected", isSel);
      el.style.zIndex = isSel ? "35" : "10";
      el.style.borderColor = isSel ? "#8ab8b8" : "#303438";
      el.style.boxShadow = isSel
        ? "0 0 0 2px rgba(138,184,184,0.28), 0 8px 20px rgba(0,0,0,0.6)"
        : "0 4px 12px rgba(0,0,0,0.45)";
    });
    const body = document.getElementById("qInspectorBody");
    if (!body) return;

    const isDialogNode = activeSubTab === "dialogs" || String(n.id).startsWith("phr_");

    if (isDialogNode) {
      const phrNum = String(n.id).replace(/^phr_/, "");
      const outgoing = (currentGraph.edges || []).filter((e) => e.from === n.id).map((e) => e.to);
      body.innerHTML = `
        <div style="font-size:11px;font-weight:700;color:#8ab8b8;text-transform:uppercase;letter-spacing:0.05em;">
          Dialog Phrase Inspector (${escapeHtml(n.file || "dialogs.xml")})
        </div>
        <div style="background:#202326;border:1px solid #8ab8b8;border-radius:6px;padding:9px;display:flex;flex-direction:column;gap:7px;">
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <span style="font-size:11.5px;font-weight:700;color:#e9e7de;">Phrase ID: <code>${escapeHtml(n.id)}</code> (#${escapeHtml(phrNum)})</span>
            <span style="font-size:10.5px;padding:2px 7px;border-radius:4px;background:#174b50;color:#a9b287;border:1px solid #8ab8b8;">${phrNum === "0" ? "Entry Phrase" : "Dialog Line"}</span>
          </div>
          <div style="font-size:11px;color:#a3a49b;">String Table ID: <code>${escapeHtml(n.title_id || "(inline)")}</code></div>
        </div>

        <label style="font-size:12px;">Dialog Text (EN):
          <textarea id="qiDescrEn" class="search-box" rows="4" placeholder="Enter English dialogue line..." style="margin-top:4px;font-family:inherit;">${escapeHtml(n.descr_text || n.descr_en || n.title_text || "")}</textarea>
        </label>
        <label style="font-size:12px;">Dialog Text (RU):
          <textarea id="qiDescrRu" class="search-box" rows="4" placeholder="Введите текст реплики на русском..." style="margin-top:4px;font-family:inherit;">${escapeHtml(n.descr_ru || n.title_ru || "")}</textarea>
        </label>

        <div style="background:#1d2123;border:1px solid #174b50;border-radius:6px;padding:9px;display:flex;flex-direction:column;gap:6px;">
          <div style="font-size:11px;font-weight:700;color:#8ab8b8;">Next Phrase Links (OUT -> IN)</div>
          <div style="font-size:11px;color:#bdbcb2;">
            Connected Next Phrases: ${outgoing.length ? outgoing.map((t) => `<span class="bp-unlink-pill" data-target="${escapeHtml(t)}" title="Click to disconnect ${escapeHtml(n.id)} -> ${escapeHtml(t)}" style="display:inline-flex;align-items:center;gap:4px;background:#303438;border:1px solid #3b4044;padding:2px 6px;border-radius:4px;margin-right:4px;cursor:pointer;color:#e9e7de;font-family:monospace;font-size:11px;">${escapeHtml(t)} <b style="color:#d29a86;">x</b></span>`).join("") : "<span style='color:#777873;'>None (End of branch)</span>"}
          </div>
          <div style="display:flex;gap:5px;">
            <select id="qiNextQuestSelect" class="search-box" style="flex:1;font-size:11px;padding:4px;">
              <option value="">-- Connect OUT to Phrase (IN) --</option>
              ${(currentGraph.nodes || []).filter((x) => x.id !== n.id).map((x) => `<option value="${escapeHtml(x.id)}">${escapeHtml(x.id)} — ${escapeHtml((x.descr_text || x.title || "").slice(0, 40))}</option>`).join("")}
            </select>
            <button class="btn" id="btnLinkNextQuest" style="padding:4px 9px;font-size:11px;border-color:#8ab8b8;color:#8ab8b8;white-space:nowrap;">Link</button>
          </div>
        </div>

        <label style="font-size:11.5px;color:#bdbcb2;">Precondition / Info Check (<code>&lt;has_info&gt;</code> / <code>&lt;precondition&gt;</code>):
          <input type="text" id="qiCond0" class="search-box" value="${escapeHtml(n.cond || n.cond_0 || "")}" placeholder="e.g. dialogs.actor_have_medkit" style="margin-top:3px;font-family:monospace;font-size:11px;">
        </label>
        <label style="font-size:11.5px;color:#bdbcb2;">Script Action / Give Info (<code>&lt;action&gt;</code> / <code>&lt;give_info&gt;</code>):
          <textarea id="qiOnComplete" class="search-box" rows="2" placeholder="e.g. dialogs.relocate_item_section_to_actor" style="margin-top:3px;font-family:monospace;font-size:11px;">${escapeHtml(n.on_complete || n.target || "")}</textarea>
        </label>

        <button class="btn primary" id="btnSaveQuestNode" style="padding:8px;font-weight:700;">Save Dialog Phrase & Strings (XML)</button>
        <div id="qiSaveMsg" style="font-size:12px;color:#a9b287;"></div>
      `;

      body.querySelectorAll(".bp-unlink-pill").forEach((pill) => pill.addEventListener("click", () => disconnectBlueprintEdge(n.id, pill.dataset.target)));
      document.getElementById("btnLinkNextQuest")?.addEventListener("click", () => {
        const targetId = document.getElementById("qiNextQuestSelect")?.value;
        if (!targetId) return;
        connectBlueprintNodes(n.id, targetId);
      });

      document.getElementById("btnSaveQuestNode")?.addEventListener("click", async () => {
        pushGraphUndoState(`Edit ${n.id}`);
        n.descr_text = document.getElementById("qiDescrEn")?.value || "";
        n.descr_en = n.descr_text;
        n.title_text = n.descr_text;
        n.descr_ru = document.getElementById("qiDescrRu")?.value || "";
        n.title_ru = n.descr_ru;
        n.cond = document.getElementById("qiCond0")?.value || "";
        n.on_complete = document.getElementById("qiOnComplete")?.value || "";
        renderBlueprintGraph();
        const msgEl = document.getElementById("qiSaveMsg");
        try {
          const res = await fetch("/api/quests/save", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(n),
          });
          const data = await res.json().catch(() => ({}));
          if (!res.ok || data.ok === false) {
            throw new Error(data.error || `HTTP ${res.status}`);
          }
          if (msgEl) {
            msgEl.style.color = "#a9b287";
            msgEl.textContent = "Saved dialog phrase & string table.";
          }
        } catch (err) {
          const message = `Save failed: ${err.message || err}`;
          if (msgEl) {
            msgEl.style.color = "#d29a86";
            msgEl.textContent = message;
          }
          (window.showStudioToast || console.error)(message, true);
        }
      });
      return;
    }

    // Paket K: Condition/Action nodes get their own inspector
    // (expression + compiled targets), never the quest builder --
    // the guided builder would invent target/condlist task fields.
    if (window.StudioQuestWire &&
        window.StudioQuestWire.isKindNode(n)) {
      renderKindNodeInspector(n, body);
      return;
    }

    const presets = await ensureQuestPresetsLoaded();
    const templates = presets.templates || [];
    const npcs = presets.npcs || [];
    const locs = presets.locations || [];
    const items = presets.items || [];

    const curGiver = n.giver_id || n.giver || "esc_2_12_stalker_wolf";
    const curTargetSmart = n.target_smart || "esc_smart_terrain_7_11";
    const curItem = n.item_section || "quest_case_01";
    const curArchetype = n.archetype || (String(n.target_functor || "").includes("actor_has_item") ? "fetch_return" : "fetch_return");
    const curMoney = n.reward_money || "4500:6000";
    const curFaction = n.reward_faction || "stalker";
    const curGoodwill = n.reward_goodwill ?? 50;
    const curStash = n.reward_stash !== false;
    // Paket G: bind this quest node to a placed object / level spawn.
    const boundPlaced = window.placedStudioObjects || [];
    const allBoundSpawns = (typeof currentSpawns !== "undefined" && Array.isArray(currentSpawns)
      ? currentSpawns : []);
    const boundSpawns = allBoundSpawns.slice(0, 400);
    // Paket AP: the 400 cap was silent -- a bound spawn past it
    // vanished from the dropdown (select showed "not bound").
    // Keep the bound spawn as an extra option and say the cap.
    const boundSpawnExtra = n.bound_object_id
      && !boundSpawns.some((sp) => (sp.entity_name || sp.name) === n.bound_object_id)
      ? allBoundSpawns.find((sp) => (sp.entity_name || sp.name) === n.bound_object_id)
      : null;
    if (boundSpawnExtra) boundSpawns.push(boundSpawnExtra);
    const boundSpawnNote = allBoundSpawns.length > 400
      ? ` Showing first 400 of ${allBoundSpawns.length} level spawns in the dropdown`
        + (boundSpawnExtra ? " (plus the currently bound spawn)." : ".")
      : "";
    const boundOptions =
      boundPlaced.map((o) =>
        `<option value="placed:${escapeHtml(o.id)}" ${n.bound_object_id === o.id ? "selected" : ""}>${escapeHtml(o.name || o.id)} [${escapeHtml(o.section || "")}${o.level ? " @ " + escapeHtml(o.level) : ""}]</option>`).join("") +
      boundSpawns.map((sp) => {
        const nm = sp.entity_name || sp.name || "";
        return nm ? `<option value="spawn:${escapeHtml(nm)}" ${n.bound_object_id === nm ? "selected" : ""}>${escapeHtml(nm)} [${escapeHtml(sp.section_name || sp.section || "")}]</option>` : "";
      }).join("");

    body.innerHTML = `
      <div style="font-size:11px;font-weight:700;color:#8ab8b8;text-transform:uppercase;letter-spacing:0.05em;">
        Quest / Campaign Node Inspector
      </div>

      <div style="background:#202326;border:1px solid #174b50;border-radius:6px;padding:8px;display:flex;flex-direction:column;gap:6px;">
        <div style="font-size:11px;font-weight:700;color:#8ab8b8;">1. Quest Template (Select or Save Own)</div>
        <div style="display:flex;gap:5px;">
          <select id="qiTemplateSelect" class="search-box" style="flex:1;font-size:11px;padding:4px 6px;">
            <option value="">-- Choose a Quest Template --</option>
            ${templates.map((t) => `<option value="${escapeHtml(t.id)}" ${n._appliedTplId === t.id ? "selected" : ""}>${escapeHtml(window.currentLang === "ru" ? (t.name_ru || t.label_ru || t.title_ru || t.name_en || t.label_en || t.id) : (t.name_en || t.label_en || t.title_en || t.id))}</option>`).join("")}
          </select>
          <button class="btn primary" id="btnApplyQuestTpl" style="padding:4px 9px;font-size:11px;white-space:nowrap;">Apply</button>
        </div>
        <div style="display:flex;gap:5px;">
          <input type="text" id="qiCustomTplName" class="search-box" placeholder="New Template Name (e.g. Wolf Carpark Box)..." style="flex:1;font-size:11px;padding:4px 6px;">
          <button class="btn" id="btnSaveCustomTpl" style="padding:4px 8px;font-size:11px;border-color:#8ab8b8;color:#8ab8b8;white-space:nowrap;">Save as Template</button>
        </div>
      </div>

      <div style="background:#202326;border:1px solid #3b4044;border-radius:6px;padding:8px;display:flex;flex-direction:column;gap:6px;">
        <div style="font-size:11px;font-weight:700;color:#51583b;">2. Visual Quest Builder (Pick from List OR Type Custom ID)</div>

        <label style="font-size:11px;color:#bdbcb2;">Quest Pattern / Type:
          <select id="qiArchetype" class="search-box" style="margin-top:2px;font-size:11px;padding:4px;">
            <option value="fetch_return" ${curArchetype === "fetch_return" ? "selected" : ""}>Fetch Item at Location & Return to NPC</option>
            <option value="clear_smart" ${curArchetype === "clear_smart" ? "selected" : ""}>Eliminate Squad / Clear Smart Terrain</option>
            <option value="recon_smart" ${curArchetype === "recon_smart" ? "selected" : ""}>Recon / Reach Smart Terrain</option>
            <option value="manual" ${curArchetype === "manual" ? "selected" : ""}>Manual X-Ray Condlist Only</option>
          </select>
        </label>

        <label style="font-size:11px;color:#bdbcb2;">Quest Giver / Return NPC (Select from list or type ID):
          <input type="text" id="qiGiverId" list="dlQuestGivers" class="search-box" value="${escapeHtml(curGiver)}" placeholder="e.g. esc_2_12_stalker_wolf" style="margin-top:2px;font-size:11px;font-family:monospace;">
          <datalist id="dlQuestGivers">
            ${npcs.map((x) => `<option value="${escapeHtml(x.id)}">${escapeHtml(x.label_en)}</option>`).join("")}
          </datalist>
        </label>

        <label style="font-size:11px;color:#bdbcb2;">Target Location / Smart Terrain (Select from list or type ID):
          <input type="text" id="qiTargetSmart" list="dlSmartTerrains" class="search-box" value="${escapeHtml(curTargetSmart)}" placeholder="e.g. esc_smart_terrain_7_11 (Carpark)" style="margin-top:2px;font-size:11px;font-family:monospace;">
          <datalist id="dlSmartTerrains">
            ${locs.map((x) => `<option value="${escapeHtml(x.id)}">${escapeHtml(x.label_en)} [${(x.coords || []).join(", ")}]</option>`).join("")}
          </datalist>
        </label>

        <div id="qiItemRow" style="display:${curArchetype === "fetch_return" ? "block" : "none"};">
          <label style="font-size:11px;color:#bdbcb2;">Quest Item / Box to Recover (Select from list or type ID):
            <div style="display:flex;gap:5px;margin-top:2px;">
              <input type="text" id="qiItemSec" list="dlQuestItems" class="search-box" value="${escapeHtml(curItem)}" placeholder="e.g. quest_case_01 or esc_wolf_carpark_box" style="flex:1;font-size:11px;font-family:monospace;">
              <button class="btn" id="btnPreviewQuestItemOgf" title="Inspect this Quest Item's 3D .ogf mesh in the 3D Asset & OGF Viewer" style="padding:4px 8px;font-size:11px;white-space:nowrap;border-color:#8ab8b8;color:#8ab8b8;">3D View</button>
            </div>
            <datalist id="dlQuestItems">
              ${items.map((x) => `<option value="${escapeHtml(x.id)}">${escapeHtml(x.label_en)}</option>`).join("")}
            </datalist>
          </label>
        </div>

        <div style="background:#202326;border:1px solid #174b50;border-radius:6px;padding:7px;display:flex;flex-direction:column;gap:5px;">
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <span style="font-size:10.5px;font-weight:700;color:#d6a055;">3D World Coordinates (X, Y, Z) & Spawn Placement</span>
            <span id="qiSpawnLvGvBadge" style="font-size:10px;font-family:monospace;color:#8ab8b8;">${n.spawn_lvid !== undefined ? `LVID ${n.spawn_lvid} | GVID ${n.spawn_gvid}` : "Auto C-Ray / AI Grid"}</span>
          </div>
          <div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:4px;">
            <label style="font-size:10px;color:#a3a49b;">X
              <input type="number" step="0.1" id="qiSpawnX" class="search-box" value="${escapeHtml(String(n.spawn_x ?? ((locs.find((l) => l.id === curTargetSmart)?.coords || [112.5, -7.2, -16.0])[0])))}" style="margin-top:1px;font-size:11px;padding:3px 5px;font-family:monospace;">
            </label>
            <label style="font-size:10px;color:#a3a49b;">Y (Height)
              <input type="number" step="0.1" id="qiSpawnY" class="search-box" value="${escapeHtml(String(n.spawn_y ?? ((locs.find((l) => l.id === curTargetSmart)?.coords || [112.5, -7.2, -16.0])[1])))}" style="margin-top:1px;font-size:11px;padding:3px 5px;font-family:monospace;">
            </label>
            <label style="font-size:10px;color:#a3a49b;">Z
              <input type="number" step="0.1" id="qiSpawnZ" class="search-box" value="${escapeHtml(String(n.spawn_z ?? ((locs.find((l) => l.id === curTargetSmart)?.coords || [112.5, -7.2, -16.0])[2])))}" style="margin-top:1px;font-size:11px;padding:3px 5px;font-family:monospace;">
            </label>
          </div>
          <div style="display:flex;gap:5px;margin-top:2px;">
            <button class="btn" id="btnSpawnQuestItem3D" title="Spawn this Quest Item at the exact X, Y, Z coordinates above (automatically snaps to CFORM ground & computes LVID/GVID)" style="flex:1;padding:5px 8px;font-size:11px;border-color:#c58a3a;color:#d6a055;font-weight:700;">Spawn at X,Y,Z in 3D</button>
            <button class="btn" id="btnPickQuestPos3D" title="Switch to the 3D World Editor and click anywhere on the terrain to pick X, Y, Z coordinates and spawn the object right there" style="flex:1;padding:5px 8px;font-size:11px;border-color:#8ab8b8;color:#8ab8b8;font-weight:700;">Pick Pos in 3D Editor</button>
          </div>
        </div>

        <div style="display:grid;grid-template-columns:1fr 1fr 70px;gap:5px;">
          <label style="font-size:11px;color:#bdbcb2;">Reward RU (min:max)
            <input type="text" id="qiRewardMoney" class="search-box" value="${escapeHtml(curMoney)}" placeholder="4500:6000" style="margin-top:2px;font-size:11px;font-family:monospace;">
          </label>
          <label style="font-size:11px;color:#bdbcb2;">Faction
            <input type="text" id="qiRewardFaction" list="dlFactions" class="search-box" value="${escapeHtml(curFaction)}" style="margin-top:2px;font-size:11px;font-family:monospace;">
            <datalist id="dlFactions">
              <option value="stalker">Free Stalkers (Loner)</option>
              <option value="dolg">Duty (Dolg)</option>
              <option value="freedom">Freedom</option>
              <option value="ecolog">Ecologists</option>
              <option value="csky">Clear Sky</option>
              <option value="killer">Mercenaries</option>
              <option value="bandit">Bandits</option>
              <option value="army">Military</option>
            </datalist>
          </label>
          <label style="font-size:11px;color:#bdbcb2;">Goodwill
            <input type="number" id="qiRewardGoodwill" class="search-box" value="${escapeHtml(String(curGoodwill))}" style="margin-top:2px;font-size:11px;">
          </label>
        </div>
        <label style="font-size:11px;color:#bdbcb2;display:flex;align-items:center;gap:6px;cursor:pointer;">
          <input type="checkbox" id="qiRewardStash" ${curStash ? "checked" : ""}> Grant random Stash Coordinates on completion (<code>reward_stash</code>)
        </label>
      </div>

      <label style="font-size:12px;">Section / Quest ID:
        <input type="text" id="qiNodeId" class="search-box" value="${escapeHtml(n.id || "")}" style="margin-top:3px;font-family:monospace;">
      </label>
      <label style="font-size:12px;">Title (EN <code>${escapeHtml(n.title_id || "")}</code>):
        <input type="text" id="qiTitleEn" class="search-box" value="${escapeHtml(n.title_text || n.title_en || n.text_en || n.title || "")}" style="margin-top:3px;">
      </label>
      <label style="font-size:12px;">Title (RU):
        <input type="text" id="qiTitleRu" class="search-box" value="${escapeHtml(n.title_ru || n.text_ru || "")}" style="margin-top:3px;">
      </label>
      <label style="font-size:12px;">Description / Briefing (EN):
        <textarea id="qiDescrEn" class="search-box" rows="3" style="margin-top:3px;font-family:inherit;">${escapeHtml(n.descr_text || n.descr_en || n.text_en || "")}</textarea>
      </label>
      <label style="font-size:12px;">Description / Briefing (RU):
        <textarea id="qiDescrRu" class="search-box" rows="3" style="margin-top:3px;font-family:inherit;">${escapeHtml(n.descr_ru || n.text_ru || "")}</textarea>
      </label>
      <label style="font-size:12px;">Target Functor / Condlist (Auto-generated or Manual):
        <input type="text" id="qiTarget" class="search-box" value="${escapeHtml(n.target_functor || "")}" style="margin-top:3px;font-family:monospace;font-size:11px;">
      </label>
      <label style="font-size:12px;">Task Stage / Completion Condlist (<code>cond_0</code>):
        <input type="text" id="qiCond0" class="search-box" value="${escapeHtml(n.cond_0 || "")}" style="margin-top:3px;font-family:monospace;font-size:11px;">
      </label>
      <label style="font-size:12px;">On Complete (Reward / Info Portion — Auto-generated or Manual):
        <textarea id="qiOnComplete" class="search-box" rows="2" style="margin-top:3px;font-family:monospace;font-size:11px;">${escapeHtml(n.on_complete || "")}</textarea>
      </label>
      <div style="background:#1d2123;border:1px solid #174b50;border-radius:6px;padding:8px;display:flex;flex-direction:column;gap:5px;">
        <div style="font-size:11px;font-weight:700;color:#8ab8b8;">Connect Quest Chain (typed pins)</div>
        <div style="font-size:10.5px;color:#a3a49b;">Drag pin to pin (or click, then click): <b style="color:#c58a3a;">Ev</b> Event = info-portion chain, <b style="color:#a9b287;">Co</b> Condition = condlist gate, <b style="color:#a9b287;">Ac</b> Action = give_task effect. Only same-type pins connect.</div>
        <div style="font-size:11px;color:#bdbcb2;">
          Connected: ${(currentGraph.edges || []).filter((e) => e.from === n.id).map((e) => { const pt = e.pin_type || (e.label === "give_task" ? "action" : "event"); return `<span class="bp-unlink-pill" data-target="${escapeHtml(e.to)}" data-pin-type="${pt}" title="Click to disconnect ${pt} wire ${escapeHtml(n.id)} -> ${escapeHtml(e.to)}" style="display:inline-flex;align-items:center;gap:4px;background:#303438;border:1px solid #3b4044;padding:2px 6px;border-radius:4px;margin-right:4px;cursor:pointer;color:#e9e7de;font-family:monospace;font-size:11px;"><span style="display:inline-block;width:7px;height:7px;border-radius:50%;background:${QUEST_PIN_TYPES[pt].color};"></span>${escapeHtml(e.to)} <b style="color:#d29a86;">x</b></span>`; }).join("") || "<span style='color:#777873;'>None</span>"}
        </div>
        <div style="display:flex;gap:5px;">
          <select id="qiNextQuestSelect" class="search-box" style="flex:1;font-size:11px;padding:4px;">
            <option value="">-- Connect OUT to Quest (IN) --</option>
            ${(currentGraph.nodes || []).filter((x) => x.id !== n.id).map((x) => `<option value="${escapeHtml(x.id)}" ${n.next_quest_id === x.id ? "selected" : ""}>${escapeHtml(x.id)} — ${escapeHtml(x.title_en || x.title || "")}</option>`).join("")}
          </select>
          <select id="qiLinkPinType" class="search-box" title="Pin type for the new wire" style="width:104px;font-size:11px;padding:4px;">
            <option value="event">Ev Event</option>
            <option value="condition">Co Condition</option>
            <option value="action">Ac Action</option>
          </select>
          <button class="btn" id="btnLinkNextQuest" style="padding:4px 9px;font-size:11px;border-color:#8ab8b8;color:#8ab8b8;white-space:nowrap;">Link</button>
        </div>
      </div>
      <div style="background:#1d2123;border:1px solid #c58a3a;border-radius:6px;padding:8px;display:flex;flex-direction:column;gap:5px;">
        <div style="font-size:11px;font-weight:700;color:#d6a055;">Bind to Placed Object / NPC / Place (3D Editor)</div>
        <div style="font-size:10.5px;color:#a3a49b;">Binding fills giver / smart terrain / item from the object and is live-validated: deleting the object flags this node immediately.${boundPlaced.length || boundSpawns.length ? "" : " No placed objects or level spawns loaded yet — place something in the 3D tab first."}${boundSpawnNote}</div>
        <select id="qiBoundObject" class="search-box" style="font-size:11px;padding:4px;">
          <option value="">-- Not bound --</option>
          ${boundOptions}
        </select>
        <div id="qiBoundStatus" style="font-size:11px;color:#d6a055;">${n.bound_object_id ? `Bound: ${escapeHtml((n.bound_ref && (n.bound_ref.name || n.bound_ref.id)) || n.bound_object_id)}` : ""}</div>
      </div>
      <div style="display:flex;flex-direction:column;gap:6px;">
        <button class="btn primary" id="btnSaveQuestNode" style="padding:8px;font-weight:700;">Save Quest & Strings (LTX + XML)</button>
        <div style="display:flex;gap:5px;">
          <button class="btn" id="btnExportThisQuestZip" title="Export ONLY this quest (+ strings + 3D spawns + MO2 meta.ini) as a ready-to-share Mod Organizer 2 / ModDB .zip file" style="flex:1;padding:6px 8px;font-size:11px;background:#a9c8c4;border-color:#174b50;color:#174b50;font-weight:700;">Export Quest as MO2 .zip</button>
          <button class="btn" id="btnOpenInspectorQuestGuide" title="Open X-Ray & Anomaly 1.5.3 Quest Logic, Section Fields & Condlist Command Guide" style="padding:6px 9px;font-size:11px;border-color:#51583b;color:#a9b287;font-weight:700;">? Logic Guide</button>
        </div>
      </div>
      <div id="qiSaveMsg" style="font-size:12px;color:#a9b287;"></div>
    `;

    function rebuildXrayExpressionsFromGuided() {
      const arch = document.getElementById("qiArchetype")?.value || "fetch_return";
      const itemRow = document.getElementById("qiItemRow");
      if (itemRow) itemRow.style.display = arch === "fetch_return" ? "block" : "none";
      if (arch === "manual") return;

      const giver = (document.getElementById("qiGiverId")?.value || "esc_2_12_stalker_wolf").trim();
      const smart = (document.getElementById("qiTargetSmart")?.value || "esc_smart_terrain_7_11").trim();
      const item = (document.getElementById("qiItemSec")?.value || "quest_case_01").trim();
      const money = (document.getElementById("qiRewardMoney")?.value || "4500:6000").trim();
      const fac = (document.getElementById("qiRewardFaction")?.value || "stalker").trim();
      const gw = parseInt(document.getElementById("qiRewardGoodwill")?.value || "50", 10) || 50;
      const stash = Boolean(document.getElementById("qiRewardStash")?.checked);
      const qid = (document.getElementById("qiNodeId")?.value || n.id || "custom_quest").trim();

      n.archetype = arch;
      n.giver_id = giver;
      n.target_smart = smart;
      n.item_section = item;
      n.reward_money = money;
      n.reward_faction = fac;
      n.reward_goodwill = gw;
      n.reward_stash = stash;

      let targetExpr = smart;
      let condExpr = `{=squad_exist(${smart})} nil, complete`;
      const effects = [];
      if (money) effects.push(`reward_random_money(${money})`);
      if (stash) effects.push(`reward_stash(true)`);
      if (fac && gw) effects.push(`inc_faction_goodwill_to_actor(${fac}:${gw})`);

      if (arch === "fetch_return") {
        targetExpr = `{=actor_has_item(${item})} ${giver}, ${smart}`;
        condExpr = `{=actor_has_item(${item}) =talking_to_actor(${giver})} complete`;
        if (item) effects.push(`remove_item(${item})`);
      } else if (arch === "clear_smart") {
        targetExpr = `{!squad_exist(${smart})} ${giver}, ${smart}`;
        condExpr = `{!squad_exist(${smart})} complete`;
      } else if (arch === "recon_smart") {
        targetExpr = `{=actor_on_level(l01_escape)} ${smart}, ${giver}`;
        condExpr = `{=dist_to_smart_terrain_le(${smart}:25)} complete`;
      }

      const onCompExpr = `%=${effects.join(" =")}% +${qid}_done`;
      const tEl = document.getElementById("qiTarget");
      const cEl = document.getElementById("qiCond0");
      const oEl = document.getElementById("qiOnComplete");
      if (tEl) tEl.value = targetExpr;
      if (cEl) cEl.value = condExpr;
      if (oEl) oEl.value = onCompExpr;
      n.target_functor = targetExpr;
      n.cond_0 = condExpr;
      n.on_complete = onCompExpr;
      // Paket K: the guided rebuild overwrites cond_0/on_complete;
      // re-sync so Condition/Action tokens compiled into this quest
      // survive instead of silently vanishing (stale compile).
      if (window.StudioQuestWire) {
        window.StudioQuestWire.syncKindCompiles(
          currentGraph.nodes || [], currentGraph.edges || []);
        if (cEl) cEl.value = n.cond_0;
        if (oEl) oEl.value = n.on_complete;
      }
      scheduleLiveGraphValidation();
      scheduleGraphPersistence();
    }

    if (!n.cond_0) rebuildXrayExpressionsFromGuided();

    document.getElementById("qiTargetSmart")?.addEventListener("change", (ev) => {
      const smartId = (ev.target?.value || "").trim();
      const locInfo = locs.find((l) => l.id === smartId);
      if (locInfo && Array.isArray(locInfo.coords) && locInfo.coords.length === 3) {
        const xEl = document.getElementById("qiSpawnX");
        const yEl = document.getElementById("qiSpawnY");
        const zEl = document.getElementById("qiSpawnZ");
        if (xEl) xEl.value = String(locInfo.coords[0]);
        if (yEl) yEl.value = String(locInfo.coords[1]);
        if (zEl) zEl.value = String(locInfo.coords[2]);
        n.spawn_x = locInfo.coords[0];
        n.spawn_y = locInfo.coords[1];
        n.spawn_z = locInfo.coords[2];
        n.spawn_level = locInfo.level || "l01_escape";
      }
    });
    ["qiArchetype", "qiGiverId", "qiTargetSmart", "qiItemSec", "qiRewardMoney", "qiRewardFaction", "qiRewardGoodwill", "qiRewardStash"].forEach((id) => {
      document.getElementById(id)?.addEventListener("input", rebuildXrayExpressionsFromGuided);
      document.getElementById(id)?.addEventListener("change", rebuildXrayExpressionsFromGuided);
    });

    function applyQuestTemplateById(selId) {
      if (!selId) return;
      const tpl = templates.find((t) => t.id === selId);
      if (!tpl) return;
      n._appliedTplId = tpl.id;
      n.archetype = tpl.archetype || "fetch_return";
      n.giver_id = tpl.giver_id || "esc_2_12_stalker_wolf";
      n.target_smart = tpl.target_smart || "esc_smart_terrain_7_11";
      n.item_section = tpl.item_section || "quest_case_01";
      n.item_mesh = tpl.item_mesh || n.item_mesh || "";
      n.reward_money = tpl.reward_money || "4500:6000";
      n.reward_faction = tpl.reward_faction || "stalker";
      n.reward_goodwill = tpl.reward_goodwill ?? 50;
      n.reward_stash = tpl.reward_stash !== undefined ? tpl.reward_stash : true;
      n.title_en = tpl.title_en || tpl.name_en || n.title_en;
      n.title_text = n.title_en;
      n.title = n.title_en;
      n.title_ru = tpl.title_ru || tpl.name_ru || n.title_ru;
      n.descr_en = tpl.descr_en || n.descr_en;
      n.descr_text = n.descr_en;
      n.descr_ru = tpl.descr_ru || n.descr_ru;
      n.cond_0 = "";
      renderBlueprintGraph();
      selectBlueprintNode(n);
      const msgEl = document.getElementById("qiSaveMsg");
      if (msgEl) msgEl.textContent = `Applied template: ${tpl.name_en || tpl.label_en || tpl.id}`;
    }

    document.getElementById("btnApplyQuestTpl")?.addEventListener("click", () => {
      const selId = document.getElementById("qiTemplateSelect")?.value;
      if (!selId) {
        const msgEl = document.getElementById("qiSaveMsg");
        if (msgEl) msgEl.textContent = "Please select a template from the dropdown first, then click Apply.";
        return;
      }
      pushGraphUndoState(`Apply Template ${selId}`);
      applyQuestTemplateById(selId);
    });

    document.getElementById("btnSaveCustomTpl")?.addEventListener("click", async () => {
      const customName = (document.getElementById("qiCustomTplName")?.value || document.getElementById("qiTitleEn")?.value || "Custom Template").trim();
      const payload = {
        name_en: customName,
        name_ru: document.getElementById("qiTitleRu")?.value || customName,
        archetype: document.getElementById("qiArchetype")?.value || "fetch_return",
        giver_id: document.getElementById("qiGiverId")?.value || "",
        target_smart: document.getElementById("qiTargetSmart")?.value || "",
        item_section: document.getElementById("qiItemSec")?.value || "",
        reward_money: document.getElementById("qiRewardMoney")?.value || "4500:6000",
        reward_faction: document.getElementById("qiRewardFaction")?.value || "stalker",
        reward_goodwill: parseInt(document.getElementById("qiRewardGoodwill")?.value || "50", 10) || 50,
        reward_stash: Boolean(document.getElementById("qiRewardStash")?.checked),
        title_en: document.getElementById("qiTitleEn")?.value || "",
        title_ru: document.getElementById("qiTitleRu")?.value || "",
        descr_en: document.getElementById("qiDescrEn")?.value || "",
        descr_ru: document.getElementById("qiDescrRu")?.value || "",
        target_functor: document.getElementById("qiTarget")?.value || "",
        cond: document.getElementById("qiCond0")?.value || "",
        on_complete: document.getElementById("qiOnComplete")?.value || "",
      };
      const msgEl = document.getElementById("qiSaveMsg");
      try {
        await window.studioFetchJson("/api/quests/save_template", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
      } catch (e) {
        // Paket AL: was silent on ok:false and an unhandled
        // rejection on network failure.
        if (msgEl) msgEl.textContent =
          `Template NOT saved: ${(e && e.message) || e}`;
        return;
      }
      cachedQuestPresets = null;
      _questPresetsPromise = null;
      await selectBlueprintNode(n);
      const msgEl2 = document.getElementById("qiSaveMsg");
      if (msgEl2) msgEl2.textContent = `Saved reusable template: "${customName}"!`;
    });

    document.getElementById("btnPreviewQuestItemOgf")?.addEventListener("click", async () => {
      const itemSec = (document.getElementById("qiItemSec")?.value || "quest_case_01").trim();
      const itemInfo = items.find((i) => i.id === itemSec);
      const ogfPath = (itemInfo?.mesh || n.item_mesh || "dynamics/equipments/quest/box_black.ogf").replace(/\\/g, "/");
      if (typeof window.switchTab === "function") window.switchTab("ogf");
      setTimeout(() => {
        if (typeof window.loadOgfModel === "function") window.loadOgfModel(ogfPath);
      }, 120);
    });

    document.getElementById("btnSpawnQuestItem3D")?.addEventListener("click", async () => {
      const smartId = (document.getElementById("qiTargetSmart")?.value || "esc_smart_terrain_7_11").trim();
      const itemSec = (document.getElementById("qiItemSec")?.value || "quest_case_01").trim();
      const locInfo = locs.find((l) => l.id === smartId) || { level: window.currentLevel || "l01_escape", coords: [112.5, -7.2, -16.0] };
      const itemInfo = items.find((i) => i.id === itemSec) || { mesh: n.item_mesh || "dynamics\\equipments\\quest\\box_black.ogf" };
      const sx = parseFloat(document.getElementById("qiSpawnX")?.value ?? String(locInfo.coords[0]));
      const sy = parseFloat(document.getElementById("qiSpawnY")?.value ?? String(locInfo.coords[1]));
      const sz = parseFloat(document.getElementById("qiSpawnZ")?.value ?? String(locInfo.coords[2]));
      const targetLevel = n.spawn_level || locInfo.level || window.currentLevel || "l01_escape";

      let d;
      try {
        d = await window.studioFetchJson("/api/placement/action", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          op: "place",
          level: targetLevel,
          section: itemSec,
          name: `${n.id || "quest"}_${itemSec}`,
          category: "item",
          x: Number.isFinite(sx) ? sx : 112.5,
          y: Number.isFinite(sy) ? sy : -7.2,
          z: Number.isFinite(sz) ? sz : -16.0,
          snap_to_ai_y: true,
          mesh: itemInfo.mesh,
        }),
        });
      } catch (e) {
        const msgEl = document.getElementById("qiSaveMsg");
        if (msgEl) msgEl.textContent =
          `Quest item NOT spawned: ${(e && e.message) || e}`;
        (window.showStudioToast || console.error)(
          `Quest item '${itemSec}' was not spawned: ` +
          `${(e && e.message) || e}`, true);
        return;
      }
      const msgEl = document.getElementById("qiSaveMsg");
      if (d && d.object) {
        n.spawn_x = d.object.x;
        n.spawn_y = d.object.y;
        n.spawn_z = d.object.z;
        n.spawn_lvid = d.object.lvid;
        n.spawn_gvid = d.object.gvid;
        n.spawn_level = d.object.level;
        const xEl = document.getElementById("qiSpawnX");
        const yEl = document.getElementById("qiSpawnY");
        const zEl = document.getElementById("qiSpawnZ");
        const bEl = document.getElementById("qiSpawnLvGvBadge");
        if (xEl) xEl.value = String(d.object.x);
        if (yEl) yEl.value = String(d.object.y);
        if (zEl) zEl.value = String(d.object.z);
        if (bEl) bEl.textContent = `LVID ${d.object.lvid} | GVID ${d.object.gvid}`;
        window.placedStudioObjects = d.objects || [];
        window.selectedStudioObjectId = d.object.id;
        window.recordPlacedObjectHistory?.(`Place quest item '${itemSec}'`);
        if (typeof window.renderPlaced3DObjectsOnMap === "function") window.renderPlaced3DObjectsOnMap();
        const notice = `Spawned "${itemSec}" on ${d.object.level} at (${d.object.x}, ${d.object.y}, ${d.object.z}) [LVID ${d.object.lvid}, GVID ${d.object.gvid}]!`;
        if (msgEl) msgEl.textContent = notice;
        (window.showStudioToast || console.log)(notice, false);
      } else if (msgEl) {
        msgEl.textContent =
          "Quest item NOT spawned: backend returned no object.";
      }
    });

    document.getElementById("btnPickQuestPos3D")?.addEventListener("click", () => {
      const itemSec = (document.getElementById("qiItemSec")?.value || "quest_case_01").trim();
      const itemInfo = items.find((i) => i.id === itemSec) || { mesh: n.item_mesh || "dynamics\\equipments\\quest\\box_black.ogf" };
      window.startQuest3DPickMode?.(n, itemSec, itemInfo.mesh);
    });

    document.getElementById("btnExportThisQuestZip")?.addEventListener("click", () => {
      window.exportSingleQuestMo2Zip?.(n);
    });

    document.getElementById("btnOpenInspectorQuestGuide")?.addEventListener("click", () => {
      window.toggleQuestLogicGuideModal?.();
    });

    body.querySelectorAll(".bp-unlink-pill").forEach((pill) => pill.addEventListener("click", () => disconnectBlueprintEdge(n.id, pill.dataset.target, pill.dataset.pinType || null)));
    document.getElementById("btnLinkNextQuest")?.addEventListener("click", () => {
      const targetId = document.getElementById("qiNextQuestSelect")?.value;
      const pinType = document.getElementById("qiLinkPinType")?.value || "event";
      if (targetId) connectBlueprintNodes(n.id, targetId, pinType);
    });

    document.getElementById("qiBoundObject")?.addEventListener("change", (ev) => {
      const val = ev.target.value || "";
      pushGraphUndoState(val ? `Bind ${n.id} to ${val}` : `Unbind ${n.id}`);
      if (!val) {
        applyQuestBinding(n, null, null, null);
      } else {
        const [kind, ...rest] = val.split(":");
        const refId = rest.join(":");
        const obj = kind === "placed"
          ? (window.placedStudioObjects || []).find((o) => o.id === refId) || null
          : (typeof currentSpawns !== "undefined" ? currentSpawns : [])
              .find((sp) => (sp.entity_name || sp.name) === refId) || null;
        // Fill the guided field that matches the object type, then
        // regenerate target/condlist from it (single source of truth).
        const res = applyQuestBinding(n, kind, refId, obj);
        const elId = { target_smart: "qiTargetSmart",
                       item_section: "qiItemSec",
                       giver_id: "qiGiverId" }[res.guidedField];
        const el = elId && document.getElementById(elId);
        if (el) el.value = n[res.guidedField];
        rebuildXrayExpressionsFromGuided();
      }
      const st = document.getElementById("qiBoundStatus");
      if (st) st.textContent = n.bound_object_id
        ? `Bound: ${(n.bound_ref && (n.bound_ref.name || n.bound_ref.id)) || n.bound_object_id}`
        : "";
      renderBlueprintGraph();
      scheduleLiveGraphValidation();
    });

    ["qiTarget", "qiCond0", "qiOnComplete"].forEach((id) => {
      document.getElementById(id)?.addEventListener("input", () => {
        n.target_functor = document.getElementById("qiTarget")?.value || "";
        n.cond_0 = document.getElementById("qiCond0")?.value || "";
        n.on_complete = document.getElementById("qiOnComplete")?.value || "";
        scheduleLiveGraphValidation();
        scheduleGraphPersistence();
      });
    });

    document.getElementById("btnSaveQuestNode")?.addEventListener("click", async () => {
      if (!renameGraphNode(
          n, document.getElementById("qiNodeId").value.trim())) {
        return;
      }
      n.title_en = document.getElementById("qiTitleEn").value;
      n.title_ru = document.getElementById("qiTitleRu").value;
      n.descr_en = document.getElementById("qiDescrEn").value;
      n.descr_ru = document.getElementById("qiDescrRu").value;
      n.target_functor = document.getElementById("qiTarget").value;
      n.cond_0 = document.getElementById("qiCond0")?.value || "";
      n.on_complete = document.getElementById("qiOnComplete").value;

      const ltxBlock = `[${n.id}]\nicon = ${n.icon || "ui_inGame2_Put_v_pripyat"}\nstoryline = ${n.storyline ? "true" : "false"}\nprior = ${n.prior || 20}\ntitle = ${n.title_id || "st_" + n.id + "_title"}\ndescr = ${n.descr_id || "st_" + n.id + "_descr"}\ntarget = ${n.target_functor || "esc_smart_terrain_7_11"}\ncondlist_0 = ${n.cond_0 || "complete"}\non_complete = ${n.on_complete || "%=inc_faction_goodwill_to_actor(stalker:50)%"}\n`;

      let out;
      try {
        out = await window.studioFetchJson("/api/quests/save_node", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          quest_id: n.id,
          bound_object_id: n.bound_object_id || "",
          bound_ref: n.bound_ref || null,
          archetype: n.archetype || "",
          giver_id: n.giver_id || "",
          target_smart: n.target_smart || "",
          item_section: n.item_section || "",
          compiled_ltx: ltxBlock,
          strings_en: {
            [n.title_id || "st_" + n.id + "_title"]: n.title_en,
            [n.descr_id || "st_" + n.id + "_descr"]: n.descr_en,
          },
          strings_ru: {
            [n.title_id || "st_" + n.id + "_title"]: n.title_ru,
            [n.descr_id || "st_" + n.id + "_descr"]: n.descr_ru,
          },
        }),
        });
      } catch (e) {
        // Paket AL: was a bare "Error" (no reason) on ok:false
        // and an unhandled rejection on network failure.
        const msgEl = document.getElementById("qiSaveMsg");
        if (msgEl) msgEl.textContent =
          `Quest node NOT saved to LTX/XML: ${(e && e.message) || e} ` +
          "(canvas edits stay; graph autosave is separate)";
        return;
      }
      const msgEl = document.getElementById("qiSaveMsg");
      if (msgEl) msgEl.textContent = "Saved to LTX & String-Table XML!";
      renderBlueprintGraph();
      renderQuestSidebarList();
    });
  }

  function renderLoadscreenTipsList() {
    const grid = document.getElementById("loadscreenTipsGrid");
    if (!grid) return;
    const q = (document.getElementById("qSearchInput")?.value || "").toLowerCase();
    const filtered = loadscreenTips.filter(
      (t) =>
        !q ||
        t.id.toLowerCase().includes(q) ||
        (t.eng || "").toLowerCase().includes(q) ||
        (t.rus || "").toLowerCase().includes(q)
    );
    grid.innerHTML = filtered
      .map(
        (t) => `
      <div class="tip-card" data-tid="${escapeHtml(t.id)}" style="background:#202326;border:1px solid #292d30;border-radius:6px;padding:10px 14px;cursor:pointer;display:flex;justify-content:space-between;align-items:center;gap:12px;">
        <div style="flex:1;">
          <div style="font-weight:700;font-size:12px;color:#a9b287;margin-bottom:3px;">${escapeHtml(t.id)}</div>
          <div style="font-size:13px;color:#e9e7de;">${escapeHtml(t.eng)}</div>
          <div style="font-size:11px;color:#a3a49b;margin-top:2px;">RU: ${escapeHtml(t.rus)}</div>
        </div>
        <button class="btn" style="font-size:11px;padding:5px 10px;">Edit</button>
      </div>`
      )
      .join("");

    grid.querySelectorAll(".tip-card").forEach((el) => {
      el.addEventListener("click", () => {
        const tip = loadscreenTips.find((x) => x.id === el.dataset.tid);
        if (tip) inspectLoadscreenTip(tip);
      });
    });
  }

  function inspectLoadscreenTip(tip) {
    selectedTip = tip;
    const body = document.getElementById("qInspectorBody");
    if (!body) return;
    body.innerHTML = `
      <div style="font-size:11px;color:#a9b287;font-weight:700;">EDIT LOADSCREEN TIP (ui_st_loadscreen.xml)</div>
      <label style="font-size:12px;">String-ID (in <code>ui_st_loadscreen.xml</code>):
        <input type="text" id="lsTipId" class="search-box" value="${escapeHtml(tip.id)}" style="margin-top:4px;font-family:monospace;">
      </label>
      <label style="font-size:12px;">Loadscreen Text (ENG):
        <textarea id="lsTipEng" class="search-box" rows="5" style="margin-top:4px;font-family:inherit;">${escapeHtml(tip.eng)}</textarea>
      </label>
      <label style="font-size:12px;">Loadscreen Text (RUS):
        <textarea id="lsTipRus" class="search-box" rows="5" style="margin-top:4px;font-family:inherit;">${escapeHtml(tip.rus)}</textarea>
      </label>
      <button class="btn primary" id="btnSaveLsTip" style="padding:8px;font-weight:700;">Save Loadscreen Tip</button>
      <div id="lsSaveStatus" style="font-size:12px;color:#a9b287;"></div>
    `;

    document.getElementById("btnSaveLsTip")?.addEventListener("click", async () => {
      const idVal = document.getElementById("lsTipId").value.trim();
      const engVal = document.getElementById("lsTipEng").value.trim();
      const rusVal = document.getElementById("lsTipRus").value.trim();
      try {
        await window.studioFetchJson("/api/save_loadscreen_tip", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id: idVal, eng: engVal, rus: rusVal }),
        });
      } catch (e) {
        // Paket AL: silent on ok:false, unhandled on network.
        const st = document.getElementById("lsSaveStatus");
        if (st) {
          st.style.color = "#d29a86";
          st.textContent =
            `Tip NOT saved: ${(e && e.message) || e}`;
        }
        return;
      }
      {
        tip.id = idVal;
        tip.eng = engVal;
        tip.rus = rusVal;
        if (!loadscreenTips.find((x) => x.id === idVal)) loadscreenTips.push(tip);
        renderLoadscreenTipsList();
        renderQuestSidebarList();
        const st = document.getElementById("lsSaveStatus");
        if (st) st.textContent = `Saved directly to ui_st_loadscreen.xml (${idVal})!`;
      }
    });
  }

  function wireQuestTabEvents() {
    const subStory = document.getElementById("qSubTabStory");
    const subDlgs = document.getElementById("qSubTabDialogs");
    const subTips = document.getElementById("qSubTabTips");
    const bpView = document.getElementById("bpViewport");
    const lsPanel = document.getElementById("loadscreenTipsPanel");
    const campBox = document.getElementById("qCampaignBox");

    function setSubMode(mode) {
      activeSubTab = mode;
      [subStory, subDlgs, subTips].forEach((b) => b?.classList.remove("primary"));
      if (mode === "story") subStory?.classList.add("primary");
      if (mode === "dialogs") subDlgs?.classList.add("primary");
      if (mode === "tips") subTips?.classList.add("primary");

      if (bpView) bpView.style.display = mode === "tips" ? "none" : "block";
      if (lsPanel) lsPanel.style.display = mode === "tips" ? "block" : "none";
      if (campBox) campBox.style.display = mode === "story" ? "block" : "none";
      renderQuestSidebarList();
      if (mode === "tips") renderLoadscreenTipsList();
      if (mode === "story") {
        if (currentGraph && currentGraph.is_dialog) {
          const cVal = document.getElementById("qCampaignSelect")?.value || "custom";
          if (cVal === "custom") loadCustomGraph();
          else loadCampaignGraph(cVal);
        } else if (selectedQuestNode) {
          selectBlueprintNode(selectedQuestNode);
        } else if (currentGraph && Array.isArray(currentGraph.nodes) && currentGraph.nodes.length) {
          selectBlueprintNode(currentGraph.nodes[0]);
        }
      }
    }

    subStory?.addEventListener("click", () => setSubMode("story"));
    subDlgs?.addEventListener("click", () => setSubMode("dialogs"));
    subTips?.addEventListener("click", () => setSubMode("tips"));

    document.getElementById("qCampaignSelect")?.addEventListener("change", (e) => {
      // Paket M: "custom" is the author's own graph, not a campaign file.
      if (e.target.value === "custom") loadCustomGraph();
      else if (e.target.value) loadCampaignGraph(e.target.value);
    });

    document.getElementById("btnResetGraph")?.addEventListener("click", () => {
      openGraphResetConfirm();
    });
    document.getElementById("btnGraphResetCancel")?.addEventListener("click", () => {
      closeGraphResetConfirm();
    });
    document.getElementById("btnGraphResetConfirm")?.addEventListener("click", () => {
      confirmGraphReset();
    });
    document.getElementById("qGraphResetModal")?.addEventListener("click", (e) => {
      if (e.target.id === "qGraphResetModal") closeGraphResetConfirm();
    });

    document.getElementById("qSearchInput")?.addEventListener("input", () => {
      renderQuestSidebarList();
      if (activeSubTab === "tips") renderLoadscreenTipsList();
    });

    document.getElementById("btnNewLoadscreenTip")?.addEventListener("click", () => {
      const nextNum = loadscreenTips.filter((t) => t.id.startsWith("ls_tip_")).length + 1;
      inspectLoadscreenTip({
        id: `ls_tip_${nextNum}`,
        eng: "New Stalker survival tip for Anomaly 1.5.3...",
        rus: "Новый совет для выживания в Зоне...",
      });
    });

    document.getElementById("qValidationBadge")?.addEventListener("click", () => {
      _validationPanelOpen = !_validationPanelOpen;
      const panel = document.getElementById("qValidationPanel");
      if (panel) panel.style.display = _validationPanelOpen ? "block" : "none";
      if (_validationPanelOpen) window.validateCurrentStudioGraph().catch(() => {});
    });

    // Paket K: one creation path for quest/condition/action nodes
    // (same collision-free placement, same undo snapshot).
    async function addBlueprintNode(kind = "quest") {
      if (!["quest", "condition", "action"].includes(kind)) return null;
      if (activeSubTab !== "story") {
        activeSubTab = "story";
        document.getElementById("qSubTabStory")?.click();
      }
      const kindLabel = kind === "quest" ? "Quest"
        : kind === "condition" ? "Condition" : "Action";
      pushGraphUndoState(`Add ${kindLabel} Node`);
      currentGraph.nodes = currentGraph.nodes || [];
      const idPrefix = `custom_${kind}_`;
      let suffix = currentGraph.nodes.length + 1;
      while (currentGraph.nodes.some((x) => x.id === idPrefix + suffix)) suffix++;
      const newId = idPrefix + suffix;

      // Find guaranteed collision-free (x, y) on the 24px grid near current viewport or selected node
      const vp = document.getElementById("bpViewport");
      let baseX = snapCoordToGrid((vp ? vp.scrollLeft : 0) + 48);
      let baseY = snapCoordToGrid((vp ? vp.scrollTop : 0) + 48);
      if (selectedQuestNode && typeof selectedQuestNode.x === "number" && typeof selectedQuestNode.y === "number") {
        baseX = snapCoordToGrid(selectedQuestNode.x + 312);
        baseY = snapCoordToGrid(selectedQuestNode.y);
      }
      const overlapsExisting = (tx, ty) =>
        (currentGraph.nodes || []).some(
          (existing) => Math.abs((existing.x || 0) - tx) < 276 && Math.abs((existing.y || 0) - ty) < 126
        );
      let candX = baseX;
      let candY = baseY;
      let step = 0;
      while (overlapsExisting(candX, candY) && step < 400) {
        step++;
        const col = step % 4;
        const row = Math.floor(step / 4);
        candX = snapCoordToGrid(48 + col * 312);
        candY = snapCoordToGrid(baseY + row * 144);
      }
      if (overlapsExisting(candX, candY)) {
        const maxY = Math.max(0, ...(currentGraph.nodes || []).map((n) => n.y || 0));
        candX = 48;
        candY = snapCoordToGrid(maxY + 144);
      }

      const newNode = kind === "condition" ? {
        id: newId,
        node_kind: "condition",
        condition_expr: "{=actor_has_item(medkit)}",
        title_en: "Condition (" + newId + ")",
        title: "Condition (" + newId + ")",
        descr_en: "Condlist gate — compiles into the wired quest cond_0.",
        custom: true,
        compiled_into: [],
        x: candX,
        y: candY,
      } : kind === "action" ? {
        id: newId,
        node_kind: "action",
        action_expr: "%=reward_random_money(1000:2000)%",
        title_en: "Action (" + newId + ")",
        title: "Action (" + newId + ")",
        descr_en: "Effect list — compiles into the wired quest on_complete/on_init.",
        custom: true,
        compiled_into: [],
        x: candX,
        y: candY,
      } : {
        id: newId,
        title_id: "st_" + newId + "_title",
        descr_id: "st_" + newId + "_descr",
        title_en: "New Custom Anomaly Task (" + newId + ")",
        descr_en: "Retrieve the target item or complete the objective in the Zone.",
        title_ru: "Новое задание в Зоне (" + newId + ")",
        descr_ru: "Выполните поручение в Зоне.",
        storyline: false,
        custom: true,
        prior: 25,
        target_functor: "general_fetch_task",
        on_complete: "%=inc_faction_goodwill_to_actor(stalker:50)%",
        x: candX,
        y: candY,
      };
      currentGraph.nodes.push(newNode);
      renderBlueprintGraph();
      renderQuestSidebarList();
      await selectBlueprintNode(newNode);
      const createdEl = document.querySelector(`#bpNodesContainer .bp-node[data-nid="${newId}"]`);
      if (createdEl && typeof createdEl.scrollIntoView === "function") {
        createdEl.scrollIntoView({ behavior: "smooth", block: "nearest", inline: "nearest" });
      }
      (window.showStudioToast || console.log)(`Created new ${kindLabel} Node "${newId}" at (${candX}, ${candY})`, false);
      return newNode;
    }
    window.addBlueprintNode = addBlueprintNode;
    window.getCurrentQuestGraph = () => currentGraph;
    document.getElementById("btnAddQuestNode")?.addEventListener("click", () => addBlueprintNode("quest"));
    document.getElementById("btnAddConditionNode")?.addEventListener("click", () => addBlueprintNode("condition"));
    document.getElementById("btnAddActionNode")?.addEventListener("click", () => addBlueprintNode("action"));

    document.getElementById("btnAutoLayoutGraph")?.addEventListener("click", () => {
      const nextMode = currentLayoutMode === "serpentine" ? "tree" : "serpentine";
      pushGraphUndoState(`Auto-Layout (${currentLayoutMode === "serpentine" ? "S-Curve Flow" : "Left->Right Tree"})`);
      currentLayoutMode = nextMode;
      computeHierarchicalGraphLayout(currentGraph.nodes || [], currentGraph.edges || [], currentLayoutMode);
      renderBlueprintGraph();
      syncGraphUndoButtons();
      (window.showStudioToast || console.log)(
        currentLayoutMode === "tree"
          ? "Applied Left->Right Tree Layout (Ctrl+Z or Undo to revert)"
          : "Applied Compact S-Curve Flow Layout (Ctrl+Z or Undo to revert)"
      );
    });

    document.getElementById("btnSnapAllNodesToGrid")?.addEventListener("click", () => {
      pushGraphUndoState("Align Nodes to 24px Grid");
      (currentGraph.nodes || []).forEach((n) => {
        n.x = Math.max(24, Math.round((n.x || 48) / GRAPH_GRID_SIZE) * GRAPH_GRID_SIZE);
        n.y = Math.max(24, Math.round((n.y || 48) / GRAPH_GRID_SIZE) * GRAPH_GRID_SIZE);
      });
      renderBlueprintGraph();
      syncGraphUndoButtons();
      (window.showStudioToast || console.log)("All node bubbles aligned to 24px grid (Ctrl+Z to undo)");
    });

    document.getElementById("btnGraphUndo")?.addEventListener("click", () => {
      window.triggerStudioUndo?.();
    });
    document.getElementById("btnGraphRedo")?.addEventListener("click", () => {
      window.triggerStudioRedo?.();
    });

    window.exportSingleQuestMo2Zip = async function (questNode) {
      const qn = questNode || selectedQuestNode || (currentGraph.nodes && currentGraph.nodes[0]);
      if (!qn) {
        (window.showStudioToast || console.log)("Please select a quest node first.", true);
        return null;
      }
      if (window.StudioQuestWire &&
          window.StudioQuestWire.isKindNode(qn)) {
        (window.showStudioToast || console.log)(
          `"${qn.id}" is a ${window.StudioQuestWire.nodeKind(qn)} node — it compiles into quest fields and has no task to export. Select the wired quest instead.`, true);
        return null;
      }
      // Read live Inspector inputs if currently open for this node
      const liveId = (document.getElementById("qiNodeId")?.value || qn.id || "custom_quest").trim();
      const liveTitleEn = document.getElementById("qiTitleEn")?.value ?? (qn.title_en || qn.title_text || qn.title || liveId);
      const liveTitleRu = document.getElementById("qiTitleRu")?.value ?? (qn.title_ru || liveTitleEn);
      const liveDescrEn = document.getElementById("qiDescrEn")?.value ?? (qn.descr_en || qn.descr_text || "");
      const liveDescrRu = document.getElementById("qiDescrRu")?.value ?? (qn.descr_ru || liveDescrEn);
      const liveTarget = document.getElementById("qiTarget")?.value ?? (qn.target_functor || "esc_smart_terrain_7_11");
      const liveCond0 = document.getElementById("qiCond0")?.value ?? (qn.cond_0 || "complete");
      const liveOnComp = document.getElementById("qiOnComplete")?.value ?? (qn.on_complete || "%=reward_random_money(4500:6000)%");

      const safeModName = `MO2_Quest_${liveId.replace(/[^A-Za-z0-9_\-]+/g, "_")}`;
      const buildPayload = (v) => ({
        mod_name: v.modName,
        version: v.version,
        author: v.author,
        description: `Standalone S.T.A.L.K.E.R. Anomaly 1.5.3 Quest Addon: ${liveTitleEn} (${liveId})`,
        single_quest_id: liveId,
        single_quest_node: {
          id: liveId,
          title: qn.title_id || `st_${liveId}_title`,
          title_text: liveTitleEn,
          title_ru: liveTitleRu,
          descr: qn.descr_id || `st_${liveId}_descr`,
          descr_text: liveDescrEn,
          descr_ru: liveDescrRu,
          icon: qn.icon || "ui_inGame2_Put_v_pripyat",
          prior: qn.prior || 25,
          storyline: Boolean(qn.storyline),
          target_functor: liveTarget,
          status_functor: qn.status_functor || "fetch_task_Need_return",
          condlist_0: liveCond0,
          on_init: qn.on_init || "",
          on_complete: liveOnComp,
          on_fail: qn.on_fail || "",
        },
      });
      const onExported = (out, warnings) => {
        const msg = `Exported MO2/ModDB .zip: ${out.zip_filename} (${out.size_bytes} bytes, saved in exports/${out.zip_filename})`
          + (warnings.length ? ` Warnings: ${warnings.join("; ")}` : "");
        const msgEl = document.getElementById("qiSaveMsg");
        if (msgEl) msgEl.textContent = msg;
      };
      // Paket AJ: name/version/author editable in the shared
      // mod-archive panel (live filename preview + validation)
      // instead of hardcoded 1.0.0/EternalPain. QA automation
      // keeps the direct path with the previous defaults.
      if (!new URLSearchParams(window.location.search).get("qa_auto")
          && typeof window.openSingleQuestExportPanel === "function") {
        window.openSingleQuestExportPanel({
          questId: liveId, modName: safeModName,
          buildPayload, onExported,
        });
        return { ok: true, panel: true };
      }
      let out;
      try {
        const res = await fetch("/api/quests/export_mod", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(buildPayload({
            modName: safeModName, version: "1.0.0",
            author: "EternalPain",
          })),
        });
        out = await res.json().catch(() => ({}));
        if (!res.ok || !out.ok || !out.download_url) {
          throw new Error(out.error || `HTTP ${res.status}`);
        }
      } catch (err) {
        const msg = `Single-quest export failed: ${err.message || err}. `
          + "Nothing was downloaded.";
        const msgEl = document.getElementById("qiSaveMsg");
        if (msgEl) msgEl.textContent = msg;
        (window.showStudioToast || console.error)(msg, true);
        return { ok: false, error: String(err.message || err) };
      }
      const warnings = Array.isArray(out.warnings) ? out.warnings : [];
      onExported(out, warnings);
      (window.showStudioToast || console.log)(
        `Exported MO2/ModDB .zip: ${out.zip_filename}`,
        warnings.length > 0);
      return out;
    };

    window.startQuest3DPickMode = function (questNode, itemSection, itemMesh) {
      const qn = questNode || selectedQuestNode;
      if (!qn) return;
      window.quest3DPickState = {
        active: true,
        questNode: qn,
        questId: qn.id || "custom_quest",
        itemSection: itemSection || qn.item_section || "quest_case_01",
        itemMesh: itemMesh || qn.item_mesh || "dynamics\\equipments\\quest\\box_black.ogf",
      };
      if (typeof window.switchTab === "function") window.switchTab("map");

      let banner = document.getElementById("quest3DPickBanner");
      if (!banner) {
        banner = document.createElement("div");
        banner.id = "quest3DPickBanner";
        banner.style.cssText =
          "position:fixed;top:52px;left:50%;transform:translateX(-50%);z-index:9500;background:#202326;border:2px solid #d6a055;border-radius:8px;padding:8px 16px;color:#d6a055;font-size:12px;font-weight:700;display:flex;align-items:center;gap:12px;box-shadow:0 10px 30px rgba(0,0,0,0.85);";
        document.body.appendChild(banner);
      }
      banner.style.display = "flex";
      banner.innerHTML = `
        <span>QUEST TARGET PICK MODE: Click anywhere on the 3D Terrain to spawn <code>${escapeHtml(window.quest3DPickState.itemSection)}</code> &amp; capture X, Y, Z, LVID, GVID for Quest <code>${escapeHtml(window.quest3DPickState.questId)}</code></span>
        <button class="btn" id="btnCancelQuest3DPick" style="padding:3px 9px;font-size:11px;border-color:#d29a86;color:#d29a86;">Cancel (Esc)</button>
      `;
      document.getElementById("btnCancelQuest3DPick")?.addEventListener("click", () => {
        window.quest3DPickState = null;
        banner.style.display = "none";
      });
    };

    window.completeQuest3DPickAtPoint = async function (pt) {
      const st = window.quest3DPickState;
      if (!st || !st.active || !pt) return false;
      const lvl = window.currentLevel || "l01_escape";
      let r;
      try {
        r = await fetch("/api/placement/action", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          op: "place",
          level: lvl,
          section: st.itemSection,
          name: `${st.questId}_${st.itemSection}`,
          category: "item",
          x: Number(pt.x.toFixed(2)),
          y: Number(pt.y.toFixed(2)),
          z: Number(pt.z.toFixed(2)),
          snap_to_ai_y: true,
          mesh: st.itemMesh,
          }),
        });
      } catch (e) {
        // Paket AO: network failure was an unhandled rejection --
        // the banner kept saying "click terrain" with no error and
        // no hint the pick never happened.  Pick stays active so
        // the next terrain click retries (same as the ok:false path).
        const bannerErr = document.getElementById("quest3DPickBanner");
        if (bannerErr) {
          bannerErr.innerHTML = `
            <span style="color:#d29a86;">Pick failed: ${escapeHtml(String((e && e.message) || e))} — nothing was placed; click terrain to retry.</span>
            <button class="btn" id="btnCancelQuest3DPickErr" style="padding:3px 9px;font-size:11px;border-color:#d29a86;color:#d29a86;">Cancel (Esc)</button>
          `;
          document.getElementById("btnCancelQuest3DPickErr")?.addEventListener("click", () => {
            window.quest3DPickState = null;
            bannerErr.style.display = "none";
          });
        }
        window.showStudioToast?.(
          `Quest 3D pick failed: ${(e && e.message) || e}`
          + " -- nothing was placed.", true);
        return false;
      }
      const d = await r.json().catch(() => null);
      if (!(r.ok && d && d.ok && d.object)) {
        const bannerErr = document.getElementById("quest3DPickBanner");
        if (bannerErr) {
          bannerErr.innerHTML = `
            <span style="color:#d29a86;">Pick failed: ${escapeHtml(window.studioBackendError(d, r.status))} — click terrain to retry.</span>
            <button class="btn" id="btnCancelQuest3DPickErr" style="padding:3px 9px;font-size:11px;border-color:#d29a86;color:#d29a86;">Cancel (Esc)</button>
          `;
          document.getElementById("btnCancelQuest3DPickErr")?.addEventListener("click", () => {
            window.quest3DPickState = null;
            bannerErr.style.display = "none";
          });
        }
        window.showStudioToast?.(`Quest 3D pick failed: ${window.studioBackendError(d, r.status)}`, true);
        return false;
      }
      if (d && d.ok && d.object) {
        st.questNode.spawn_x = d.object.x;
        st.questNode.spawn_y = d.object.y;
        st.questNode.spawn_z = d.object.z;
        st.questNode.spawn_lvid = d.object.lvid;
        st.questNode.spawn_gvid = d.object.gvid;
        st.questNode.spawn_level = d.object.level;
        window.placedStudioObjects = d.objects || [];
        window.selectedStudioObjectId = d.object.id;
        window.recordPlacedObjectHistory?.(`Place quest item '${st.itemSection}'`);
        if (typeof window.renderPlaced3DObjectsOnMap === "function") window.renderPlaced3DObjectsOnMap();
      }
      const banner = document.getElementById("quest3DPickBanner");
      if (banner) {
        banner.innerHTML = `
          <span style="color:#a9b287;">Picked 3D Position (${d?.object?.x ?? pt.x.toFixed(2)}, ${d?.object?.y ?? pt.y.toFixed(2)}, ${d?.object?.z ?? pt.z.toFixed(2)}) [LVID ${d?.object?.lvid ?? 0} | GVID ${d?.object?.gvid ?? 0}] for <code>${escapeHtml(st.questId)}</code>!</span>
          <button class="btn primary" id="btnReturnToQuestFrom3D" style="padding:4px 10px;font-size:11px;">Return to Quest Builder</button>
        `;
        document.getElementById("btnReturnToQuestFrom3D")?.addEventListener("click", () => {
          banner.style.display = "none";
          window.quest3DPickState = null;
          if (typeof window.switchTab === "function") window.switchTab("quests");
          if (st.questNode) selectBlueprintNode(st.questNode);
        });
      }
      if (st.questNode && selectedQuestNode && selectedQuestNode.id === st.questNode.id) {
        const xEl = document.getElementById("qiSpawnX");
        const yEl = document.getElementById("qiSpawnY");
        const zEl = document.getElementById("qiSpawnZ");
        const bEl = document.getElementById("qiSpawnLvGvBadge");
        if (xEl && d?.object) xEl.value = String(d.object.x);
        if (yEl && d?.object) yEl.value = String(d.object.y);
        if (zEl && d?.object) zEl.value = String(d.object.z);
        if (bEl && d?.object) bEl.textContent = `LVID ${d.object.lvid} | GVID ${d.object.gvid}`;
      }
      window.quest3DPickState = null;
      if (typeof window.hideStudio3DGhostPreview === 'function') window.hideStudio3DGhostPreview();
      return true;
    };

    window.toggleQuestLogicGuideModal = function () {
      let gm = document.getElementById("questLogicGuideModal");
      if (!gm) {
        gm = document.createElement("div");
        gm.id = "questLogicGuideModal";
        gm.style.cssText =
          "display:none;position:fixed;inset:0;z-index:9800;background:rgba(4,8,16,0.86);align-items:center;justify-content:center;padding:24px;";
        gm.innerHTML = `
          <div style="background:#202326;border:1.5px solid #51583b;border-radius:10px;max-width:960px;width:100%;max-height:88vh;display:flex;flex-direction:column;color:#e9e7de;box-shadow:0 24px 60px rgba(0,0,0,0.9);">
            <div style="display:flex;justify-content:space-between;align-items:center;padding:14px 20px;border-bottom:1px solid #303438;background:#1d2123;border-radius:10px 10px 0 0;">
              <div>
                <h3 style="margin:0;color:#a9b287;font-size:16px;">S.T.A.L.K.E.R. Anomaly 1.5.3 — Quest Logic, Section Fields &amp; Condlist Command Guide</h3>
                <div style="font-size:11px;color:#a3a49b;margin-top:2px;">Complete reference for Task Sections (tm_*.ltx), Condlist Syntax, Preconditions (=func), Effects (%=func%), and Console Commands</div>
              </div>
              <div style="display:flex;gap:8px;align-items:center;">
                <input type="text" id="inpQuestGuideFilter" class="search-box" placeholder="Filter commands (e.g. reward, item, squad, smart, condlist)..." style="width:260px;font-size:11.5px;padding:5px 9px;">
                <button class="btn" id="btnCloseQuestLogicGuide" style="padding:5px 12px;font-weight:700;">Close (Esc)</button>
              </div>
            </div>
            <div id="questGuideContentBody" style="padding:18px 22px;overflow-y:auto;display:flex;flex-direction:column;gap:16px;font-size:12px;line-height:1.55;">
              <div class="qguide-sec" style="background:#1d2123;border:1px solid #303438;border-radius:8px;padding:12px 14px;">
                <h4 style="margin:0 0 8px 0;color:#8ab8b8;font-size:13.5px;">1. Anatomy of an Anomaly 1.5.3 Task Section (<code>gamedata/configs/misc/task/tm_*.ltx</code>)</h4>
                <pre style="background:#202326;border:1px solid #303438;padding:10px;border-radius:6px;color:#a9c8c4;font-size:11px;overflow-x:auto;margin:0 0 8px 0;">[esc_wolf_carpark_box_task]
icon                  = ui_inGame2_Put_v_pripyat       ; PDA task icon from ui_ingame2_common.xml
storyline             = false                          ; true = Golden Main Storyline Quest, false = Side / Task Quest
prior                 = 25                             ; PDA sorting priority (higher priority appears first)
title                 = st_esc_wolf_carpark_box_title  ; String ID in configs/text/eng/*.xml (or functor)
descr                 = st_esc_wolf_carpark_box_descr  ; Briefing description String ID in configs/text/eng/*.xml
target                = {=actor_has_item(quest_case_01)} esc_2_12_stalker_wolf, esc_smart_terrain_7_11
condlist_0            = {=actor_has_item(quest_case_01) =talking_to_actor(esc_2_12_stalker_wolf)} complete
on_init               = %=create_squad(esc_bandit_carpark_squad:esc_smart_terrain_7_11)%
on_complete           = %=remove_item(quest_case_01) =reward_random_money(4500:6000) =reward_stash(true) =inc_faction_goodwill_to_actor(stalker:50)% +esc_wolf_carpark_box_task_done
on_fail               = %-esc_wolf_carpark_box_task_active%</pre>
                <div style="color:#bdbcb2;font-size:11.5px;">
                  <b>How <code>target</code> works:</b> Dynamic condlist evaluated every frame for the yellow PDA map marker. In the example above, while the player does <i>not</i> yet have <code>quest_case_01</code>, the PDA marker points to <code>esc_smart_terrain_7_11</code> (Carpark). As soon as the player picks up <code>quest_case_01</code>, <code>{=actor_has_item(quest_case_01)}</code> becomes true and the PDA marker automatically switches to Wolf (<code>esc_2_12_stalker_wolf</code>)!
                </div>
              </div>

              <div class="qguide-sec" style="background:#1d2123;border:1px solid #303438;border-radius:8px;padding:12px 14px;">
                <h4 style="margin:0 0 8px 0;color:#c58a3a;font-size:13.5px;">2. X-Ray Condlist Syntax Rules (Conditions vs. Effects)</h4>
                <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;">
                  <div style="background:#1a1e20;border:1px solid #303438;border-radius:6px;padding:9px;">
                    <div style="font-weight:700;color:#a9b287;margin-bottom:4px;">Curly Braces <code>{ ... }</code> = Preconditions (Checks)</div>
                    <div>• <code>{+info_id}</code> : True if Info Portion <code>info_id</code> is active</div>
                    <div>• <code>{-info_id}</code> : True if Info Portion <code>info_id</code> is NOT active</div>
                    <div>• <code>{=func(arg1:arg2)}</code> : True if Lua function in <code>xr_conditions.script</code> returns <code>true</code></div>
                    <div>• <code>{!func(arg1:arg2)}</code> : True if Lua function returns <code>false</code> (negated)</div>
                  </div>
                  <div style="background:#1a1e20;border:1px solid #303438;border-radius:6px;padding:9px;">
                    <div style="font-weight:700;color:#8ab8b8;margin-bottom:4px;">Percent Signs <code>% ... %</code> = Effects (Actions)</div>
                    <div>• <code>%+info_id%</code> or <code>+info_id</code> : Grants Info Portion <code>info_id</code> (unlocks next quests/dialogs)</div>
                    <div>• <code>%-info_id%</code> : Removes / disables Info Portion <code>info_id</code></div>
                    <div>• <code>%=func(arg1:arg2)%</code> : Executes Lua action in <code>xr_effects.script</code></div>
                    <div>• Outcomes in <code>condlist_0</code>: <code>complete</code>, <code>fail</code>, <code>reversed</code>, or <code>nil</code></div>
                  </div>
                </div>
              </div>

              <div class="qguide-sec" style="background:#1d2123;border:1px solid #303438;border-radius:8px;padding:12px 14px;">
                <h4 style="margin:0 0 8px 0;color:#a9b287;font-size:13.5px;">3. Essential Preconditions (<code>xr_conditions.script</code> — use inside <code>{ ... }</code>) — Click any Snippet to Copy</h4>
                <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;">
                  <div class="qguide-cmd" data-snippet="{=actor_has_item(quest_case_01)}" style="cursor:pointer;background:#1a1e20;border:1px solid #3b4044;border-radius:5px;padding:7px;">
                    <code style="color:#a9b287;font-weight:700;">=actor_has_item(section)</code>
                    <div style="font-size:11px;color:#a3a49b;">True when the player carries the specified item section in their inventory.</div>
                  </div>
                  <div class="qguide-cmd" data-snippet="{=talking_to_actor(esc_2_12_stalker_wolf)}" style="cursor:pointer;background:#1a1e20;border:1px solid #3b4044;border-radius:5px;padding:7px;">
                    <code style="color:#a9b287;font-weight:700;">=talking_to_actor(story_id)</code>
                    <div style="font-size:11px;color:#a3a49b;">True while the player is in dialogue with the NPC matching <code>story_id</code>.</div>
                  </div>
                  <div class="qguide-cmd" data-snippet="{!squad_exist(esc_smart_terrain_7_11)}" style="cursor:pointer;background:#1a1e20;border:1px solid #3b4044;border-radius:5px;padding:7px;">
                    <code style="color:#a9b287;font-weight:700;">!squad_exist(smart_or_squad_id)</code>
                    <div style="font-size:11px;color:#a3a49b;">True when the target squad or smart terrain population has been eliminated.</div>
                  </div>
                  <div class="qguide-cmd" data-snippet="{=dist_to_smart_terrain_le(esc_smart_terrain_7_11:25)}" style="cursor:pointer;background:#1a1e20;border:1px solid #3b4044;border-radius:5px;padding:7px;">
                    <code style="color:#a9b287;font-weight:700;">=dist_to_smart_terrain_le(smart:meters)</code>
                    <div style="font-size:11px;color:#a3a49b;">True when the player is within <code>meters</code> of the Smart Terrain center (Recon tasks).</div>
                  </div>
                  <div class="qguide-cmd" data-snippet="{=actor_on_level(l01_escape)}" style="cursor:pointer;background:#1a1e20;border:1px solid #3b4044;border-radius:5px;padding:7px;">
                    <code style="color:#a9b287;font-weight:700;">=actor_on_level(level_name)</code>
                    <div style="font-size:11px;color:#a3a49b;">True when the player is currently on the specified level (e.g. <code>l01_escape</code>).</div>
                  </div>
                  <div class="qguide-cmd" data-snippet="{+my_previous_quest_done}" style="cursor:pointer;background:#1a1e20;border:1px solid #3b4044;border-radius:5px;padding:7px;">
                    <code style="color:#a9b287;font-weight:700;">+info_portion_id</code>
                    <div style="font-size:11px;color:#a3a49b;">True when the specified Info Portion has been granted (used for OUT-&gt;IN quest chains).</div>
                  </div>
                </div>
              </div>

              <div class="qguide-sec" style="background:#1d2123;border:1px solid #303438;border-radius:8px;padding:12px 14px;">
                <h4 style="margin:0 0 8px 0;color:#a9b287;font-size:13.5px;">4. Essential Effects &amp; Rewards (<code>xr_effects.script</code> — use inside <code>%= ... %</code> in <code>on_init</code> / <code>on_complete</code>)</h4>
                <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;">
                  <div class="qguide-cmd" data-snippet="%=reward_random_money(4500:6000)%" style="cursor:pointer;background:#1a1e20;border:1px solid #3b4044;border-radius:5px;padding:7px;">
                    <code style="color:#a9b287;font-weight:700;">=reward_random_money(min:max)</code>
                    <div style="font-size:11px;color:#a3a49b;">Transfers a random Ruble reward between <code>min</code> and <code>max</code> to the player with PDA notification.</div>
                  </div>
                  <div class="qguide-cmd" data-snippet="%=reward_item(medkit_army)%" style="cursor:pointer;background:#1a1e20;border:1px solid #3b4044;border-radius:5px;padding:7px;">
                    <code style="color:#a9b287;font-weight:700;">=reward_item(section)</code>
                    <div style="font-size:11px;color:#a3a49b;">Spawns the given item section directly into the player's inventory as a reward.</div>
                  </div>
                  <div class="qguide-cmd" data-snippet="%=remove_item(quest_case_01)%" style="cursor:pointer;background:#1a1e20;border:1px solid #3b4044;border-radius:5px;padding:7px;">
                    <code style="color:#a9b287;font-weight:700;">=remove_item(section)</code>
                    <div style="font-size:11px;color:#a3a49b;">Removes the quest item from the player's inventory when handing it over to the Quest Giver.</div>
                  </div>
                  <div class="qguide-cmd" data-snippet="%=reward_stash(true)%" style="cursor:pointer;background:#1a1e20;border:1px solid #3b4044;border-radius:5px;padding:7px;">
                    <code style="color:#a9b287;font-weight:700;">=reward_stash(true)</code>
                    <div style="font-size:11px;color:#a3a49b;">Reveals a random loot stash on the player's PDA map via <code>treasure_manager</code>.</div>
                  </div>
                  <div class="qguide-cmd" data-snippet="%=inc_faction_goodwill_to_actor(stalker:50)%" style="cursor:pointer;background:#1a1e20;border:1px solid #3b4044;border-radius:5px;padding:7px;">
                    <code style="color:#a9b287;font-weight:700;">=inc_faction_goodwill_to_actor(faction:delta)</code>
                    <div style="font-size:11px;color:#a3a49b;">Increases reputation with <code>stalker</code>, <code>dolg</code>, <code>freedom</code>, <code>ecolog</code>, <code>csky</code>, <code>killer</code>, <code>army</code>, or <code>bandit</code>.</div>
                  </div>
                  <div class="qguide-cmd" data-snippet="%=create_squad(esc_bandit_carpark_squad:esc_smart_terrain_7_11)%" style="cursor:pointer;background:#1a1e20;border:1px solid #3b4044;border-radius:5px;padding:7px;">
                    <code style="color:#a9b287;font-weight:700;">=create_squad(squad_sec:smart_terrain)</code>
                    <div style="font-size:11px;color:#a3a49b;">Spawns an A-Life NPC/mutant squad at the target Smart Terrain (ideal in <code>on_init</code>).</div>
                  </div>
                </div>
              </div>

              <div class="qguide-sec" style="background:#1d2123;border:1px solid #303438;border-radius:8px;padding:12px 14px;">
                <h4 style="margin:0 0 8px 0;color:#8ab8b8;font-size:13.5px;">5. Studio <code>SDK&gt;</code> Bottom Console Commands &amp; Sharing as MO2 / ModDB <code>.zip</code></h4>
                <div style="font-size:11.5px;color:#bdbcb2;display:flex;flex-direction:column;gap:4px;">
                  <div>• <code>quest.validate</code> — Runs full DAG cycle &amp; softlock verification across the active campaign graph.</div>
                  <div>• <code>quest.complete &lt;quest_id&gt;</code> / <code>quest.abandon &lt;quest_id&gt;</code> / <code>quest.reset &lt;quest_id&gt;</code> — Simulates quest state transitions in the Studio runtime.</div>
                  <div>• <code>vfs.reload</code> — Hot-reloads all modified LTX/XML/OGF assets and clears the VFS cache without restarting.</div>
                  <div>• <b>Sharing a Single Quest or Campaign (Mod Organizer 2 / ModDB):</b> Click <b>Export Selected Quest (.zip)</b> in the top toolbar (or <b>Export Quest as MO2 .zip</b> at the bottom of the Quest Inspector). It packages <code>gamedata/configs/misc/task/...</code>, English &amp; Russian string tables, 3D spawns, <code>meta.ini</code>, and <code>README_ModDB.txt</code> into a ready-to-install <code>.zip</code> in <code>exports/</code> and downloads it immediately.</div>
                </div>
              </div>
            </div>
          </div>
        `;
        document.body.appendChild(gm);

        document.getElementById("btnCloseQuestLogicGuide")?.addEventListener("click", () => {
          gm.style.display = "none";
        });
        gm.addEventListener("click", (ev) => {
          if (ev.target === gm) gm.style.display = "none";
        });
        document.getElementById("inpQuestGuideFilter")?.addEventListener("input", (ev) => {
          const q = (ev.target.value || "").toLowerCase().trim();
          gm.querySelectorAll(".qguide-cmd, .qguide-sec").forEach((el) => {
            if (el.classList.contains("qguide-cmd")) {
              el.style.display = !q || el.textContent.toLowerCase().includes(q) ? "block" : "none";
            }
          });
        });
        gm.querySelectorAll(".qguide-cmd").forEach((card) => {
          card.addEventListener("click", async () => {
            const snip = card.getAttribute("data-snippet") || "";
            // Paket AK: honest copy result, no fake "Copied".
            const res = await window.studioCopyText(snip);
            (window.showStudioToast || console.log)(res.ok
              ? `Copied snippet to clipboard: ${snip}`
              : `Copy failed (${res.error}) — snippet not copied: ${snip}`,
              !res.ok);
          });
        });
      }
      gm.style.display = gm.style.display === "flex" ? "none" : "flex";
    };

    document.getElementById("btnOpenQuestLogicGuide")?.addEventListener("click", () => {
      window.toggleQuestLogicGuideModal();
    });

    document.getElementById("btnExportSingleQuestMo2Zip")?.addEventListener("click", () => {
      window.exportSingleQuestMo2Zip();
    });

    // Paket AI: panel instead of window.prompt (see
    // ensureModArchivePanel).  Local disk + browser download only.
    document.getElementById("btnExportModZip")?.addEventListener("click", () => {
      openModArchivePanel();
    });
  }

  // =========================================================================
  // TAB 6: PARTICLE PREVIEW LOGIC (approximation only)
  // =========================================================================
  let ptAnimId = null;
  let ptParticles = [];
  let ptConfig = { max: 220, rate: 65, speed: 2.4, size: 4.5, color: "#8ab8b8" };

  window.loadParticlesCatalog = loadParticlesCatalog;
  async function loadParticlesCatalog() {
    try {
      const res = await fetch("/api/particles");
      const data = await res.json().catch(() => null);
      // Paket AM: an ok:false body (e.g. a corrupt
      // particles_index.json -> backend 500) used to read as
      // "no catalog in this build".
      if (!res.ok || !data || data.ok === false
          || !Array.isArray(data.particles)) {
        throw new Error(window.studioBackendError(data, res.status));
      }
      particlesData = data;
      // Paket AP: corrupt saved presets used to vanish silently
      // server-side; the catalog now carries the warning.
      if (data.custom_overrides_warning) {
        (window.showStudioToast || console.error)(
          data.custom_overrides_warning, true);
      }
      const catSel = document.getElementById("ptCategorySelect");
      if (catSel && particlesData.categories) {
        catSel.innerHTML =
          `<option value="">All ${particlesData.categories.length} Categories (${particlesData.total} Effects)</option>` +
          particlesData.categories
            .map((c) => `<option value="${escapeHtml(c.name)}">${escapeHtml(c.name)} (${escapeHtml(c.count)})</option>`)
            .join("");
      }
      renderParticlesSidebar();
      if (particlesData.particles && particlesData.particles[0]) {
        selectParticleEffect(particlesData.particles[0]);
      } else {
        // No particles_index.json in this build/mount: say so
        // instead of showing invented category/effect counts.
        selectedParticle = null;
        const titleEl = document.getElementById("ptActiveTitle");
        if (titleEl) titleEl.textContent =
          "Particle Preview — no catalog in this build";
        const listEl = document.getElementById("ptItemList");
        if (listEl) listEl.innerHTML =
          '<div class="list-item" style="color:#a3a49b;">No particle catalog (index/particles_index.json) in this build, so there are no effects to preview. This tab is a preview shell, not a particles.xr editor.</div>';
        const catSel2 = document.getElementById("ptCategorySelect");
        if (catSel2) catSel2.innerHTML =
          '<option value="">No particle catalog in this build</option>';
      }
      startParticleCanvasLoop();
    } catch (e) {
      console.error("Failed to load particles:", e);
      const listEl = document.getElementById("ptItemList");
      if (listEl) listEl.innerHTML =
        '<div class="list-item" style="color:#d29a86;">Particle catalog failed to load ('
        + escapeHtml(String((e && e.message) || e))
        + '). Nothing is previewed; reopen the tab to retry.</div>';
      const titleEl = document.getElementById("ptActiveTitle");
      if (titleEl) titleEl.textContent =
        "Particle Preview — catalog failed to load";
    }
  }

  function renderParticlesSidebar() {
    const listEl = document.getElementById("ptItemList");
    if (!listEl) return;
    const cat = document.getElementById("ptCategorySelect")?.value || "";
    const q = (document.getElementById("ptSearchInput")?.value || "").toLowerCase();

    const matching = (particlesData.particles || [])
      .filter((p) => (!cat || p.category === cat) && (!q || p.name.toLowerCase().includes(q)));
    const _sortedParticles = [...matching].sort((a, b) =>
      String(a.category).localeCompare(String(b.category)) || a.name.localeCompare(b.name));
    const filtered = _sortedParticles.slice(0, _listNavState.particleShown);
    const _pCounts = _groupHeads(_sortedParticles, (p) => p.category || "uncategorized");
    let _lastCat = "";

    listEl.innerHTML = (particlesData.custom_overrides_warning
      ? '<div class="list-item" style="color:#d6a055;">'
        + escapeHtml(particlesData.custom_overrides_warning) + '</div>'
      : "") + (matching.length === 0
      ? '<div class="list-item" style="color:#a3a49b;">No particles match the category/search.</div>'
      : "") + (matching.length > filtered.length
      ? `<div class="list-item" style="color:#a3a49b;">Showing first ${filtered.length} of ${matching.length} particles</div>`
      : "") + filtered
      .map((p) => {
        const catName = p.category || "uncategorized";
        const head = catName !== _lastCat ? _headHtml(catName, _pCounts[catName]) : "";
        _lastCat = catName;
        return head + `
      <div class="list-item" data-pname="${escapeHtml(p.name)}" style="padding:7px 10px;border-bottom:1px solid var(--border);cursor:pointer;">
        <div style="font-weight:600;font-size:12px;color:#e9e7de;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${escapeHtml(p.name)}</div>
      </div>`;
      })
      .join("") + _showMoreHtml("particle", filtered.length, matching.length);

    _bindShowMore(listEl);
    listEl.querySelectorAll(".list-item").forEach((el) => {
      el.addEventListener("click", () => {
        const p = (particlesData.particles || []).find((x) => x.name === el.dataset.pname);
        if (p) selectParticleEffect(p);
      });
    });
  }

  function selectParticleEffect(p) {
    selectedParticle = p;
    const nameField = document.getElementById("ptNameField");
    const titleEl = document.getElementById("ptActiveTitle");
    if (nameField) nameField.value = p.name;
    if (titleEl) titleEl.textContent = `Particle Preview (approximation): ${p.name}`;

    // Derive deterministic visual preset from effect name
    const n = p.name.toLowerCase();
    if (n.includes("fire") || n.includes("burner") || n.includes("campfire")) {
      ptConfig = { max: 280, rate: 95, speed: 3.1, size: 5.5, color: "#d6a055" };
    } else if (n.includes("electr") || n.includes("el_") || n.includes("spark")) {
      ptConfig = { max: 180, rate: 80, speed: 5.8, size: 3.5, color: "#8ab8b8" };
    } else if (n.includes("acid") || n.includes("chem") || n.includes("gas")) {
      ptConfig = { max: 240, rate: 50, speed: 1.4, size: 6.5, color: "#a9b287" };
    } else if (n.includes("blood") || n.includes("hit_flesh")) {
      ptConfig = { max: 160, rate: 90, speed: 4.0, size: 4.0, color: "#b96a55" };
    } else {
      ptConfig = { max: p.max_particles || 220, rate: p.rate || 65, speed: p.speed || 2.4, size: p.size || 4.5, color: p.color || "#51583b" };
    }

    syncParticleSliders();
    ptParticles = [];
  }

  function syncParticleSliders() {
    const setV = (id, v) => { const el = document.getElementById(id); if (el && document.activeElement !== el) el.value = v; };
    setV("ptMaxSlider", ptConfig.max); setV("ptMaxInput", ptConfig.max);
    setV("ptRateSlider", ptConfig.rate); setV("ptRateInput", ptConfig.rate);
    setV("ptSpeedSlider", ptConfig.speed); setV("ptSpeedInput", ptConfig.speed);
    setV("ptSizeSlider", ptConfig.size); setV("ptSizeInput", ptConfig.size);
    setV("ptColorPicker", ptConfig.color);
  }

  function startParticleCanvasLoop() {
    if (ptAnimId) cancelAnimationFrame(ptAnimId);
    const canvas = document.getElementById("ptPreviewCanvas");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");

    function step() {
      ptAnimId = requestAnimationFrame(step);
      if (!document.getElementById("tab-particles")?.classList.contains("active")) return;

      const w = canvas.width;
      const h = canvas.height;
      ctx.fillStyle = "rgba(9, 13, 20, 0.22)";
      ctx.fillRect(0, 0, w, h);

      // Draw 3D grid floor
      ctx.strokeStyle = "rgba(56, 189, 248, 0.12)";
      ctx.lineWidth = 1;
      for (let i = -5; i <= 5; i++) {
        ctx.beginPath();
        ctx.moveTo(w / 2 + i * 55, h * 0.72);
        ctx.lineTo(w / 2 + i * 95, h * 0.92);
        ctx.stroke();
      }

      // Spawn new particles (only with a selected effect; without
      // a catalog the canvas stays empty instead of faking one.
      // The local Preview Burst button still works.)
      const toSpawn = selectedParticle
        ? Math.max(1, Math.round(ptConfig.rate / 30)) : 0;
      for (let i = 0; i < toSpawn && ptParticles.length < ptConfig.max; i++) {
        const angle = Math.random() * Math.PI * 2;
        const spread = (Math.random() - 0.5) * ptConfig.speed * 1.6;
        ptParticles.push({
          x: w / 2 + (Math.random() - 0.5) * 18,
          y: h * 0.72,
          vx: Math.cos(angle) * spread,
          vy: -Math.random() * ptConfig.speed * 1.8 - 0.8,
          life: 1.0,
          decay: 0.008 + Math.random() * 0.014,
          size: ptConfig.size * (0.7 + Math.random() * 0.7),
        });
      }

      for (let i = ptParticles.length - 1; i >= 0; i--) {
        const p = ptParticles[i];
        p.x += p.vx;
        p.y += p.vy;
        p.life -= p.decay;
        if (p.life <= 0) {
          ptParticles.splice(i, 1);
          continue;
        }
        ctx.save();
        ctx.globalAlpha = Math.max(0, p.life);
        ctx.fillStyle = ptConfig.color;
        ctx.shadowColor = ptConfig.color;
        ctx.shadowBlur = 12;
        ctx.beginPath();
        ctx.arc(p.x, p.y, p.size, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
      }
    }
    step();
  }

  function wireParticleTabEvents() {
    document.getElementById("ptCategorySelect")?.addEventListener("change", renderParticlesSidebar);
    document.getElementById("ptSearchInput")?.addEventListener("input", renderParticlesSidebar);

    [
      ["ptMaxSlider", "ptMaxInput", "max", true],
      ["ptRateSlider", "ptRateInput", "rate", true],
      ["ptSpeedSlider", "ptSpeedInput", "speed", false],
      ["ptSizeSlider", "ptSizeInput", "size", false],
    ].forEach(([slId, inId, key, isInt]) => {
      const handler = (rawVal) => {
        const v = isInt ? parseInt(rawVal, 10) : parseFloat(rawVal);
        if (!isNaN(v) && v > 0) {
          ptConfig[key] = v;
          syncParticleSliders();
        }
      };
      document.getElementById(slId)?.addEventListener("input", (e) => handler(e.target.value));
      document.getElementById(inId)?.addEventListener("input", (e) => handler(e.target.value));
    });
    document.getElementById("ptColorPicker")?.addEventListener("input", (e) => {
      ptConfig.color = e.target.value;
      syncParticleSliders();
    });

    document.getElementById("btnPtBurst")?.addEventListener("click", () => {
      const canvas = document.getElementById("ptPreviewCanvas");
      if (!canvas) return;
      for (let i = 0; i < 120; i++) {
        const a = Math.random() * Math.PI * 2;
        const spd = 1 + Math.random() * ptConfig.speed * 3;
        ptParticles.push({
          x: canvas.width / 2,
          y: canvas.height * 0.65,
          vx: Math.cos(a) * spd,
          vy: Math.sin(a) * spd - 1.5,
          life: 1.0,
          decay: 0.012,
          size: ptConfig.size * 1.3,
        });
      }
    });

    document.getElementById("btnPtSave")?.addEventListener("click", async () => {
      if (!selectedParticle) {
        const st0 = document.getElementById("ptSaveStatus");
        if (st0) st0.textContent =
          "Nothing to save: no particle effect selected (no catalog in this build).";
        return;
      }
      const st = document.getElementById("ptSaveStatus");
      try {
        await window.studioFetchJson("/api/save_particle", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            name: selectedParticle.name,
            max_particles: ptConfig.max,
            rate: ptConfig.rate,
            speed: ptConfig.speed,
            size: ptConfig.size,
            color: ptConfig.color,
          }),
        });
      } catch (e) {
        if (st) st.textContent =
          `Save failed: ${(e && e.message) || e} (preset not stored)`;
        return;
      }
      if (st) st.textContent =
        `Preview preset stored locally for ${selectedParticle.name} (JSON note on export; particles.xr unchanged, no in-game effect).`;
    });
  }

  // =========================================================================
  // 3D VIEWPORT PRO TOOLS: 3D RULER, CAMERA BOOKMARKS & MULTI-SELECT
  // =========================================================================
  function inject3DProToolbar() {
    const toolbar = document.querySelector("#tab-map .viewport-toolbar");
    if (!toolbar || document.getElementById("btn3DRuler")) return;

    const wrap = document.createElement("div");
    wrap.style.display = "inline-flex";
    wrap.style.gap = "5px";
    wrap.style.alignItems = "center";
    wrap.innerHTML = `
      <button class="btn" id="btn3DRuler" title="3D Ruler: Click two points on the map to measure distance in meters" style="padding:5px 9px;font-size:12px;">Ruler: <span id="rulerDistText">Off</span></button>
      <select id="camBookmarkSelect" class="search-box" style="width:135px;padding:4px 6px;font-size:11px;margin:0;" title="Jump to a saved camera bookmark (stored in this browser)">
        <option value="">Kamera-Lesezeichen...</option>
      </select>
      <input type="text" id="inpCamBookmarkName" class="search-box" maxlength="80" placeholder="Bookmark name" title="Name for the next camera bookmark (Enter saves)" style="width:110px;padding:4px 6px;font-size:11px;margin:0;">
      <button class="btn" id="btnSaveCamBookmark" title="Save current 3D camera position under the name on the left" style="padding:4px 7px;font-size:11px;">Save view</button>
      <button class="btn" id="btnDeleteCamBookmark" title="Delete the camera bookmark selected in the Kamera-Pos list" style="padding:4px 7px;font-size:11px;" disabled>Delete view</button>

    `;
    toolbar.appendChild(wrap);

    const rulerBtn = document.getElementById("btn3DRuler");
    rulerBtn?.addEventListener("click", () => {
      rulerActive = !rulerActive;
      rulerPoints = [];
      rulerBtn.classList.toggle("primary", rulerActive);
      document.getElementById("rulerDistText").textContent = rulerActive ? "Click Point 1..." : "Off";
    });

    // Listen to 3D canvas clicks for Ruler measurement
    const vp = document.getElementById("mapCanvas");
    vp?.addEventListener("click", (ev) => {
      if (!rulerActive || !get3DCamera() || !get3DScene() || !window.THREE) return;
      const rect = vp.getBoundingClientRect();
      const mouse = new window.THREE.Vector2(
        ((ev.clientX - rect.left) / rect.width) * 2 - 1,
        -((ev.clientY - rect.top) / rect.height) * 2 + 1
      );
      const raycaster = new window.THREE.Raycaster();
      raycaster.setFromCamera(mouse, get3DCamera());
      const hits = raycaster.intersectObjects(get3DScene().children, true);
      if (hits.length > 0) {
        rulerPoints.push(hits[0].point.clone());
        if (rulerPoints.length === 1) {
          document.getElementById("rulerDistText").textContent = "Punkt 2 klicken...";
        } else if (rulerPoints.length >= 2) {
          const p1 = rulerPoints[rulerPoints.length - 2];
          const p2 = rulerPoints[rulerPoints.length - 1];
          const dist = p1.distanceTo(p2);
          const dx = Math.abs(p2.x - p1.x).toFixed(1);
          const dy = Math.abs(p2.y - p1.y).toFixed(1);
          const dz = Math.abs(p2.z - p1.z).toFixed(1);
          document.getElementById("rulerDistText").textContent = `${dist.toFixed(2)} m (ΔY:${dy}m)`;
          draw3DRulerLine(p1, p2);
        }
      }
    });

    function refreshBookmarkDropdown() {
      const sel = document.getElementById("camBookmarkSelect");
      if (!sel) return;
      sel.innerHTML =
        `<option value="">Kamera-Pos (${cameraBookmarks.length})...</option>` +
        cameraBookmarks.map((b, i) => `<option value="${i}">${escapeHtml(b.name)}</option>`).join("");
      const delBtn = document.getElementById("btnDeleteCamBookmark");
      if (delBtn) delBtn.disabled = sel.value === "";
    }
    refreshBookmarkDropdown();
    const bookmarkNameInput = document.getElementById("inpCamBookmarkName");
    if (bookmarkNameInput && !bookmarkNameInput.value) {
      bookmarkNameInput.value = `View ${cameraBookmarks.length + 1}`;
    }

    // Paket AI: inline name field instead of window.prompt.
    // Duplicate names refuse instead of silently stacking two
    // indistinguishable entries, bookmarks can finally be deleted
    // (the list only ever grew), and a localStorage failure is
    // reported instead of throwing after the in-memory push.
    function saveCameraBookmark() {
      const toast = window.showStudioToast || console.log;
      if (!get3DCamera() || !get3DControls()) {
        toast("Camera bookmark: 3D camera is not ready yet -- "
          + "load a level first. Nothing was saved.", true);
        return;
      }
      const v = cameraBookmarkValidateName(
        bookmarkNameInput ? bookmarkNameInput.value : "",
        cameraBookmarks.map((b) => b.name));
      if (!v.ok) {
        toast(v.error, true);
        return;
      }
      cameraBookmarks.push({
        name: v.name,
        pos: [get3DCamera().position.x, get3DCamera().position.y, get3DCamera().position.z],
        target: [get3DControls().target.x, get3DControls().target.y, get3DControls().target.z],
      });
      const persisted = persistCameraBookmarks();
      refreshBookmarkDropdown();
      if (bookmarkNameInput) {
        bookmarkNameInput.value = `View ${cameraBookmarks.length + 1}`;
      }
      toast(persisted
        ? `Camera bookmark "${v.name}" saved (${cameraBookmarks.length} total, stored in this browser).`
        : `Camera bookmark "${v.name}" kept for this session only -- `
          + "browser storage refused it (full or blocked), so it "
          + "will be gone after a reload.",
        !persisted);
    }
    document.getElementById("btnSaveCamBookmark")
      ?.addEventListener("click", saveCameraBookmark);
    bookmarkNameInput?.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") {
        ev.preventDefault();
        saveCameraBookmark();
      }
    });

    document.getElementById("btnDeleteCamBookmark")
      ?.addEventListener("click", () => {
        const toast = window.showStudioToast || console.log;
        const sel = document.getElementById("camBookmarkSelect");
        const idx = sel ? parseInt(sel.value, 10) : NaN;
        if (isNaN(idx) || !cameraBookmarks[idx]) {
          toast("Delete camera bookmark: select one in the "
            + "Kamera-Pos list first. Nothing was deleted.", true);
          return;
        }
        const removed = cameraBookmarks.splice(idx, 1)[0];
        const persisted = persistCameraBookmarks();
        refreshBookmarkDropdown();
        toast(persisted
          ? `Camera bookmark "${removed.name}" deleted (${cameraBookmarks.length} left).`
          : `Camera bookmark "${removed.name}" deleted for this `
            + "session only -- browser storage refused the update, "
            + "so it may reappear after a reload.",
          !persisted);
      });

    document.getElementById("camBookmarkSelect")?.addEventListener("change", (e) => {
      const delBtn = document.getElementById("btnDeleteCamBookmark");
      if (delBtn) delBtn.disabled = e.target.value === "";
      const idx = parseInt(e.target.value, 10);
      if (isNaN(idx) || !cameraBookmarks[idx] || !get3DCamera() || !get3DControls()) return;
      const b = cameraBookmarks[idx];
      get3DCamera().position.set(b.pos[0], b.pos[1], b.pos[2]);
      get3DControls().target.set(b.target[0], b.target[1], b.target[2]);
      get3DControls().update();
    });
  }

  function draw3DRulerLine(p1, p2) {
    if (!get3DScene() || !window.THREE) return;
    if (rulerGroup) get3DScene().remove(rulerGroup);
    rulerGroup = new window.THREE.Group();
    const geom = new window.THREE.BufferGeometry().setFromPoints([p1, p2]);
    const mat = new window.THREE.LineBasicMaterial({ color: 0xc58a3a, linewidth: 3 });
    rulerGroup.add(new window.THREE.Line(geom, mat));
    get3DScene().add(rulerGroup);
  }

  function setupShiftDragBoxSelection() {
    const vp = document.getElementById("mapCanvas");
    if (!vp) return;
    const overlay = document.createElement("div");
    overlay.id = "boxSelectOverlay";
    vp.style.position = "relative";
    vp.appendChild(overlay);

    let boxSelecting = false, sx = 0, sy = 0;
    vp.addEventListener("mousedown", (e) => {
      if (!e.shiftKey || e.button !== 0) return;
      boxSelecting = true;
      const r = vp.getBoundingClientRect();
      sx = e.clientX - r.left;
      sy = e.clientY - r.top;
      overlay.style.left = sx + "px";
      overlay.style.top = sy + "px";
      overlay.style.width = "0px";
      overlay.style.height = "0px";
      overlay.style.display = "block";
    });

    window.addEventListener("mousemove", (e) => {
      if (!boxSelecting) return;
      const r = vp.getBoundingClientRect();
      const cx = e.clientX - r.left;
      const cy = e.clientY - r.top;
      overlay.style.left = Math.min(sx, cx) + "px";
      overlay.style.top = Math.min(sy, cy) + "px";
      overlay.style.width = Math.abs(cx - sx) + "px";
      overlay.style.height = Math.abs(cy - sy) + "px";
    });

    window.addEventListener("mouseup", (e) => {
      if (!boxSelecting) return;
      boxSelecting = false;
      overlay.style.display = "none";
      // Echte Auswahl: Spawn-Positionen in Bildschirmkoordinaten projizieren
      // und alle Treffer im Rechteck an index.html uebergeben.
      const r = vp.getBoundingClientRect();
      const x1 = Math.min(sx, e.clientX - r.left), x2 = Math.max(sx, e.clientX - r.left);
      const y1 = Math.min(sy, e.clientY - r.top), y2 = Math.max(sy, e.clientY - r.top);
      if (x2 - x1 < 4 || y2 - y1 < 4) return;
      const cam = get3DCamera();
      if (!cam || !window.THREE || typeof window.getMarqueeSpawnPositions !== "function") return;
      const v = new window.THREE.Vector3();
      const hits = [];
      window.getMarqueeSpawnPositions().forEach((sp) => {
        v.set(sp.x, sp.y + 1.2, sp.z).project(cam);
        if (v.z > 1) return; // hinter der Kamera
        const px = ((v.x + 1) / 2) * r.width;
        const py = ((1 - v.y) / 2) * r.height;
        if (px >= x1 && px <= x2 && py >= y1 && py <= y2) hits.push(sp.index);
      });
      if (typeof window.applyMarqueeSpawnSelection === "function") {
        window.applyMarqueeSpawnSelection(hits);
      }
    });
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
    toggleBtn.title = "Shortcut: Q — Open Zone 3D Director for waypoints, trigger zones & quest targets";
    toggleBtn.innerHTML = `Zone 3D Director (Q) <span id="edenCountBadge" style="background:#3e4630;padding:1px 5px;border-radius:4px;margin-left:3px;">0</span>`;
    toolbar.appendChild(toggleBtn);

    const vpEl = document.getElementById("mapCanvas");
    const bar = document.createElement("div");
    bar.id = "edenToolbarBar";
    bar.style.cssText = "display:none;position:absolute;top:12px;right:12px;width:310px;background:rgba(15,23,42,0.96);border:1.5px solid #51583b;border-radius:8px;padding:12px;z-index:40;color:#e9e7de;font-size:12px;box-shadow:0 12px 30px rgba(0,0,0,0.8);";
    bar.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;border-bottom:1px solid #303438;padding-bottom:6px;">
        <span style="font-size:12px;font-weight:700;color:#a9b287;">Zone 3D Director (Quest & AI)</span>
        <button class="btn" id="btnCloseDirector" style="padding:2px 7px;font-size:11px;"></button>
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
        title_ru: `Цель #${idx} (${lvl})`,
        descr_ru: `Достигните сектора (${pt.x.toFixed(0)}, ${pt.z.toFixed(0)}) и зачистите периметр.`,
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
               <label>Quest Title (RU):
                 <input type="text" id="edTitleRu" class="search-box" value="${escapeHtml(ent.title_ru || "")}">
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
      if (document.getElementById("edTitleRu")) ent.title_ru = document.getElementById("edTitleRu").value;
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
    btn.style.cssText = "padding:5px 10px;font-size:11px;background:rgba(138,184,184,0.14);border-color:#174b50;color:#a9c8c4;font-weight:700;";
    btn.textContent = "Landscape (L) [not in this build]"; btn.title = "Shortcut: L — Landscape backend is not in this build (503)";
    toolbar.appendChild(btn);

    const vp = document.getElementById("mapCanvas");
    if (!vp) return;

    const drawer = document.createElement("div");
    drawer.id = "landscapeDrawer";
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
  // X-RAY SDK 0.7 FULL PARITY MODULE (SHADERS, PPE, LANIMS, SENV, OMF, VALIDATOR)
  // =========================================================================
  let sdk07Data = null;
  let sdk07SubMode = "shaders";

  window.loadSdk07ParityTab = async function () {
    if (!sdk07Data) {
      try {
        const r = await fetch("/api/sdk07/overview");
        sdk07Data = await r.json().catch(() => null);
        if (!r.ok || !sdk07Data || sdk07Data.ok === false) {
          const main = document.getElementById("sdk07MainContent");
          if (main) {
            main.textContent = "This preview tab is not available in this build (no index/sdk07_parity_index.json): " +
              window.studioBackendError(sdk07Data, r.status) +
              ". The controls are disabled; nothing here can edit engine assets.";
          }
          ["sdkSubShaders", "sdkSubPpe", "sdkSubOmf", "sdkSubDiag",
           "sdk07SearchInput"].forEach((id) => {
            const el = document.getElementById(id);
            if (el) {
              el.disabled = true;
              el.title = "Not available in this build (backend 503)";
            }
          });
          sdk07Data = null;
          return;
        }
      } catch (e) {
        // Paket AL: was console-only, then renderSdk07List ran
        // on null data.  Say so and stop; reopening retries.
        console.error("Failed to load SDK 0.7 index:", e);
        const main = document.getElementById("sdk07MainContent");
        if (main) main.textContent =
          "SDK 0.7 preview index could not be loaded (" +
          ((e && e.message) || e) +
          "). Nothing is shown; reopen the tab to retry.";
        sdk07Data = null;
        return;
      }
    }
    window.renderSdk07List();
    window.renderSdk07OverviewDashboard();
  };

  window.switchSdk07Sub = function (mode) {
    sdk07SubMode = mode;
    ["shaders", "ppe", "omf", "diag"].forEach((m) => {
      const btnId = m === "shaders" ? "sdkSubShaders" : m === "ppe" ? "sdkSubPpe" : m === "omf" ? "sdkSubOmf" : "sdkSubDiag";
      document.getElementById(btnId)?.classList.toggle("primary", m === mode);
    });
    window.renderSdk07List();
    if (mode === "diag") {
      if (!sdk07Data) {
        const main = document.getElementById("sdk07MainContent");
        if (main) main.textContent =
          "Validator is not in this build (backend 503).";
        return;
      }
      window.runSdk07ScriptValidator();
    } else {
      window.renderSdk07OverviewDashboard();
    }
  };

  window.renderSdk07List = function () {
    const listEl = document.getElementById("sdk07ItemList");
    if (!listEl || !sdk07Data) return;
    const q = (document.getElementById("sdk07SearchInput")?.value || "").toLowerCase().trim();

    let items = [];
    if (sdk07SubMode === "shaders") {
      (sdk07Data.shaders_xrlc?.entries || []).forEach((e) => {
        items.push({ title: `[xrLC] ${e.name}`, sub: `Light/Compile Shader · Translucency: ${e.vert_translucency}`, type: "xrlc", data: e });
      });
      ((sdk07Data.shader_files_hlsl?.sample || []) || []).forEach((f) => {
        items.push({ title: `[${f.renderer.toUpperCase()}] ${f.name}`, sub: `${f.rel_path} (${f.size} B)`, type: "file", path: f.rel_path });
      });
    } else if (sdk07SubMode === "ppe") {
      ((sdk07Data.postprocess_ppe?.files || []) || []).forEach((f) => {
        items.push({ title: `${f.name}`, sub: `${f.rel_path} (${f.size} B)`, type: "file", path: f.rel_path });
      });
      (sdk07Data.lanims_xr?.entries || []).forEach((l) => {
        items.push({ title: `[lanim] ${l.name}`, sub: `FPS: ${l.fps} · Frames: ${l.frame_count} · Keys: ${l.keys?.length || 0}`, type: "lanim", data: l });
      });
      ((sdk07Data.senvironment_xr?.environments || []) || []).forEach((z) => {
        items.push({ title: `[SoundEnv] ${z}`, sub: `senvironment.xr EAX/OpenAL Preset`, type: "senv", name: z });
      });
    } else if (sdk07SubMode === "omf") {
      ((sdk07Data.actor_motions_omf?.sample || []) || []).forEach((f) => {
        items.push({ title: `${f.name}`, sub: `${f.rel_path} (${Math.round(f.size / 1024)} KB)`, type: "omf", data: f });
      });
    } else if (sdk07SubMode === "diag") {
      items = [
        { title: "Lua & LTX Bulk Validator", sub: "Validates syntax, brackets & sections in gamedata/", type: "diag_run" },
        { title: "xrLC / CFORM / Spawn Compiler", sub: "Direct bridge to DB0/CFORM/Spawn Repacker", type: "goto_pack" },
      ];
    }

    if (q) {
      items = items.filter((it) => it.title.toLowerCase().includes(q) || it.sub.toLowerCase().includes(q));
    }

    const shownSdk07 = items.slice(0, 250);
    listEl.innerHTML = (items.length === 0
      ? '<div class="list-item"><div class="meta">No entries match the search in this mode.</div></div>'
      : shownSdk07.map((it, idx) => `
      <div class="list-item" onclick="window.inspectSdk07Item(${idx})" data-sdk-idx="${idx}">
        <div class="title">${escapeHtml(it.title)}</div>
        <div class="meta">${escapeHtml(it.sub)}</div>
      </div>
    `).join("") + (items.length > shownSdk07.length
        ? `<div class="list-item"><div class="meta">Showing first ${shownSdk07.length} of ${items.length} entries — narrow the search to see the rest.</div></div>`
        : ""));
    window._currentSdk07Items = shownSdk07;
  };

  window.inspectSdk07Item = async function (idx) {
    const it = (window._currentSdk07Items || [])[idx];
    const mainEl = document.getElementById("sdk07MainContent");
    if (!it || !mainEl) return;

    if (it.type === "file") {
      mainEl.textContent = `Loading SDK07 inspect for ${it.path}...`;
      let r, d;
      try {
        r = await fetch(`/api/sdk07/inspect?path=${encodeURIComponent(it.path)}`);
        d = await r.json().catch(() => null);
      } catch (e) {
        // Paket AN: was an unhandled rejection -- the previous
        // item stayed on screen as if it were the clicked one.
        mainEl.textContent = "SDK07 inspect unavailable: "
          + `${(e && e.message) || e}. Nothing is shown for `
          + `${it.path}; click it again to retry.`;
        return;
      }
      if (!r.ok || !d || d.ok === false) {
        mainEl.textContent = `SDK07 inspect unavailable: ${window.studioBackendError(d, r.status)}`;
        return;
      }
      if (d.type === "ppe") {
        mainEl.innerHTML = `
          <h3 style="margin-top:0;color:#8ab8b8;">Postprocess Effector (.PPE): ${escapeHtml(d.path)}</h3>
          <div style="display:flex;gap:16px;margin-bottom:14px;font-size:12px;color:#a3a49b;">
            <span>File Size: <b>${d.size} Bytes</b></span>
            <span>Version: <b>0x${(d.version || 0).toString(16)}</b></span>
            <span>Float Channels (Duality, Noise, Blur, ColorMatrix): <b>${(d.float_preview || []).length} values</b></span>
          </div>
          <div style="background:#202326;border:1px solid #303438;border-radius:8px;padding:12px;margin-bottom:14px;">
            <div style="font-weight:700;color:#c58a3a;margin-bottom:6px;">Channel Curve Values (Float32 Preview):</div>
            <div style="font-family:monospace;font-size:12px;color:#a9b287;line-height:1.6;">${(d.float_preview || []).join("  |  ")}</div>
          </div>
          <div style="background:#202326;border:1px solid #303438;border-radius:8px;padding:12px;">
            <div style="font-weight:700;color:#a9c8c4;margin-bottom:6px;">Binary Hex Dump (First 256 Bytes):</div>
            <pre style="font-family:monospace;font-size:11px;color:#bdbcb2;white-space:pre-wrap;word-break:break-all;margin:0;">${escapeHtml(d.hex_head || "")}</pre>
          </div>
        `;
      } else {
        mainEl.innerHTML = `
          <h3 style="margin-top:0;color:#8ab8b8;">Shader Source / Blender Table: ${escapeHtml(d.path)}</h3>
          <textarea style="width:100%;height:72vh;background:#1d2123;color:#e9e7de;border:1px solid #3b4044;border-radius:8px;padding:14px;font-family:monospace;font-size:12px;line-height:1.5;" spellcheck="false">${escapeHtml(d.content || "")}</textarea>
        `;
      }
    } else if (it.type === "lanim") {
      const l = it.data;
      const swatchHtml = (l.keys || []).map((k) => {
        const [r, g, b] = k.rgba || [255, 255, 255];
        return `<div style="padding:8px 12px;border-radius:6px;background:rgb(${r},${g},${b});color:${r + g + b > 380 ? '#171a1c' : '#f0eee6'};font-family:monospace;font-size:11px;font-weight:700;">Frame ${k.frame}: rgb(${r},${g},${b})</div>`;
      }).join("");
      mainEl.innerHTML = `
        <h3 style="margin-top:0;color:#d6a055;">Light Animation (lanims.xr): ${escapeHtml(l.name)}</h3>
        <p style="font-size:13px;color:#a3a49b;">Speed: <b>${l.fps} FPS</b> · Duration: <b>${l.frame_count} Frames</b> · Keyframes: <b>${(l.keys || []).length}</b></p>
        <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:12px;">${swatchHtml}</div>
      `;
    } else if (it.type === "xrlc") {
      const e = it.data;
      mainEl.innerHTML = `
        <h3 style="margin-top:0;color:#8ab8b8;">Compiler Shader (shaders_xrlc.xr): ${escapeHtml(e.name)}</h3>
        <div style="background:#202326;border:1px solid #303438;border-radius:8px;padding:16px;font-size:13px;line-height:1.8;">
          <div>• <b>Shader Name:</b> <code>${escapeHtml(e.name)}</code></div>
          <div>• <b>Flags (Bitmask):</b> <code>0x${(e.flags || 0).toString(16)}</code></div>
          <div>• <b>Vertex Translucency:</b> <code>${e.vert_translucency}</code></div>
          <div>• <b>Vertex Ambient:</b> <code>${e.vert_ambient}</code></div>
          <div>• <b>Lightmap Density (lm_density):</b> <code>${e.lm_density}</code></div>
        </div>
      `;
    } else if (it.type === "omf") {
      const f = it.data;
      mainEl.innerHTML = `
        <h3 style="margin-top:0;color:#51583b;">ActorEditor Skeletal Motion (.OMF): ${escapeHtml(f.name)}</h3>
        <p style="font-size:13px;color:#bdbcb2;">Path: <code>${escapeHtml(f.rel_path)}</code> (${f.size.toLocaleString()} Bytes)</p>
        <p style="font-size:12px;color:#a3a49b;">Tip: In the <b>3D OGF, Animations & Textures</b> tab you can preview any 3D model alongside its linked <code>.omf</code> skeletal animations and physics parameters.</p>
        <button class="btn primary" onclick="window.switchTab('ogf')">Open in 3D OGF Viewer (Tab 3)</button>
      `;
    } else if (it.type === "goto_pack") {
      window.switchTab("pack");
    } else if (it.type === "diag_run") {
      window.runSdk07ScriptValidator();
    }
  };

  window.renderSdk07OverviewDashboard = function () {
    const mainEl = document.getElementById("sdk07MainContent");
    if (!mainEl || !sdk07Data) return;
    const m = sdk07Data.sdk07_parity_matrix || {};
    const cardsHtml = Object.entries(m).map(([k, v]) => `
      <div style="background:#202326;border:1px solid #303438;border-radius:8px;padding:12px;">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
          <b style="color:#8ab8b8;font-size:14px;">${escapeHtml(k)}</b>
          <span style="background:#3e4630;color:#a9b287;padding:2px 7px;border-radius:4px;font-size:10px;font-weight:700;">AVAILABLE</span>
        </div>
        <div style="font-size:11px;color:#a3a49b;margin-bottom:4px;">Legacy SDK Tool: <code>${escapeHtml(v.sdk_exe)}</code></div>
        <div style="font-size:12px;color:#e9e7de;">Studio Workspace: <b>${escapeHtml(v.studio_tab)}</b></div>
      </div>
    `).join("");

    mainEl.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:14px;">
        <div>
          <h2 style="margin:0;color:#f0eee6;font-size:18px;">Monolith Engine Assets — Shaders, Postprocess (.PPE), Motions & Validator</h2>
          <div style="font-size:12px;color:#a3a49b;margin-top:4px;">Inspect Anomaly 1.5.3 shaders, postprocess effectors (.ppe), light animations (lanims.xr), sound environments, and skeletal motions (.omf)</div>
        </div>
        <button class="btn primary" disabled title="Not in this build: /api/sdk07/validate backend module is missing (HTTP 503). Use the Spawn & Load Check / typechecker in the export tab instead.">Lua & LTX Batch Validator — not in this build</button>
      </div>
      <div style="display:grid;grid-template-columns:repeat(4, 1fr);gap:10px;margin-bottom:18px;">
        <div style="background:#202326;border:1px solid #303438;border-radius:8px;padding:12px;">
          <div style="font-size:11px;color:#a3a49b;">HLSL / Render Shaders</div>
          <div style="font-size:22px;font-weight:800;color:#8ab8b8;">${sdk07Data.shader_files_hlsl?.count ?? "—"}</div>
          <div style="font-size:11px;color:#777873;">r1 / r2 / r3 (DX10/DX11)</div>
        </div>
        <div style="background:#202326;border:1px solid #303438;border-radius:8px;padding:12px;">
          <div style="font-size:11px;color:#a3a49b;">Postprocess (.PPE) & Lanims</div>
          <div style="font-size:22px;font-weight:800;color:#c58a3a;">${(typeof sdk07Data.postprocess_ppe?.count === "number" && typeof sdk07Data.lanims_xr?.count === "number") ? sdk07Data.postprocess_ppe.count + sdk07Data.lanims_xr.count : "—"}</div>
          <div style="font-size:11px;color:#777873;">${sdk07Data.postprocess_ppe?.count ?? "—"} .ppe + ${sdk07Data.lanims_xr?.count ?? "—"} lanims.xr</div>
        </div>
        <div style="background:#202326;border:1px solid #303438;border-radius:8px;padding:12px;">
          <div style="font-size:11px;color:#a3a49b;">xrLC Shaders & Sound-Env</div>
          <div style="font-size:22px;font-weight:800;color:#7d8a5f;">${(typeof sdk07Data.shaders_xrlc?.count === "number" && typeof sdk07Data.senvironment_xr?.count === "number") ? sdk07Data.shaders_xrlc.count + sdk07Data.senvironment_xr.count : "—"}</div>
          <div style="font-size:11px;color:#777873;">${sdk07Data.shaders_xrlc?.count ?? "—"} shaders_xrlc.xr + ${sdk07Data.senvironment_xr?.count ?? "—"} EAX zones</div>
        </div>
        <div style="background:#202326;border:1px solid #303438;border-radius:8px;padding:12px;">
          <div style="font-size:11px;color:#a3a49b;">Actor Motions (.OMF)</div>
          <div style="font-size:22px;font-weight:800;color:#51583b;">${sdk07Data.actor_motions_omf?.count ?? "—"}</div>
          <div style="font-size:11px;color:#777873;">Skelett-Animationen</div>
        </div>
      </div>
      <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;">
        ${cardsHtml}
      </div>
    `;
  };

  window.runSdk07ScriptValidator = async function () {
    const mainEl = document.getElementById("sdk07MainContent");
    if (!mainEl) return;
    mainEl.innerHTML = `<div style="color:#8ab8b8;font-size:14px;">Validating Lua scripts and LTX configs...</div>`;
    try {
      const r = await fetch("/api/sdk07/validate");
      const d = await r.json().catch(() => null);
      if (!r.ok || !d || d.ok === false) {
        mainEl.innerHTML = `<div style="color:#d29a86;">Validator unavailable: ${escapeHtml(window.studioBackendError(d, r.status))}</div>`;
        return;
      }
      mainEl.innerHTML = `
        <h3 style="margin-top:0;color:#7d8a5f;">Lua & LTX Batch Validation Result</h3>
        <div style="display:flex;gap:16px;margin-bottom:14px;">
          <div style="background:#202326;border:1px solid #51583b;border-radius:8px;padding:12px;flex:1;">
            <div style="font-size:12px;color:#a3a49b;">Validated Lua Scripts</div>
            <div style="font-size:22px;font-weight:800;color:#a9b287;">${d.checked_lua_scripts}</div>
          </div>
          <div style="background:#202326;border:1px solid #174b50;border-radius:8px;padding:12px;flex:1;">
            <div style="font-size:12px;color:#a3a49b;">Validated LTX Files</div>
            <div style="font-size:22px;font-weight:800;color:#8ab8b8;">${d.checked_ltx_configs}</div>
          </div>
          <div style="background:#202326;border:1px solid ${d.issues_count === 0 ? '#51583b' : '#d29a86'};border-radius:8px;padding:12px;flex:1;">
            <div style="font-size:12px;color:#a3a49b;">Syntax Errors Found</div>
            <div style="font-size:22px;font-weight:800;color:${d.issues_count === 0 ? '#a9b287' : '#d29a86'};">${d.issues_count}</div>
          </div>
        </div>
        <div style="background:#202326;border:1px solid #303438;border-radius:8px;padding:12px;font-size:12px;color:#bdbcb2;">
          ${d.issues_count === 0 ? "All validated Lua scripts and LTX sections are syntactically clean!" : escapeHtml(JSON.stringify(d.issues, null, 2))}
        </div>
      `;
    } catch (e) {
      mainEl.innerHTML = `<div style="color:#d29a86;">Validator Error: ${escapeHtml(String(e))}</div>`;
    }
  };

  // =====================================================================
  // URL PARAMS & AUTOMATED WEB UI QA HARNESS (window.runStudioWebQA)
  // =====================================================================
  function handleUrlParamsAndQA() {
    const params = new URLSearchParams(window.location.search);
    const reqTab = params.get("tab");
    if (reqTab && typeof window.switchTab === "function") {
      window.switchTab(reqTab);
      if (reqTab === "quests" && !questsOverview) loadQuestsAndTipsOverview();
      if (reqTab === "particles" && (!particlesData.particles || !particlesData.particles.length)) loadParticlesCatalog();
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
        _graphPersistDisabled = true; // QA mutations are not author work
        _graphPersistReady = false;
        await loadQuestsAndTipsOverview();
        try {
          // Switch to Dialogs sub-tab and load dm_encrypted_pda (6 phrases)
          document.getElementById("qSubTabDialogs")?.click();
          const res = await fetch("/api/quests/dialog/dm_encrypted_pda");
          _graphIdentity = { kind: "dialog", graph_id: "dm_encrypted_pda" };
          window.studioHistory?.clearKinds(["graph"]);
          currentLayoutMode = "serpentine";
          currentGraph = await res.json();
          computeHierarchicalGraphLayout(currentGraph.nodes || [], currentGraph.edges || [], currentLayoutMode);
          selectedQuestNode = (currentGraph.nodes && currentGraph.nodes[0]) || null;
          renderBlueprintGraph();
          if (selectedQuestNode) await selectBlueprintNode(selectedQuestNode);

          const nEls = Array.from(document.querySelectorAll("#bpNodesContainer .bp-node"));
          const n0 = nEls[0], n1 = nEls[1], n2 = nEls[2], n3 = nEls[3], n4 = nEls[4], n5 = nEls[5];
          const results = {};

          const centerOf = (el) => {
            const r = el.getBoundingClientRect();
            return { x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2) };
          };
          const hasEdge = (f, t) => (currentGraph.edges || []).some((e) => e.from === f && e.to === t);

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
          const allSnapped24 = (currentGraph.nodes || []).every((n) => n.x % 24 === 0 && n.y % 24 === 0);
          results.test7_undo_redo_and_grid24 = undoRestored && redoRemoved && allSnapped24;

          // Test 8: SDK Best Practices UI checks (Resizable textareas, Debug Console Input, Graph Softlock Validator, Zero Emojis in DOM)
          const allTextareasResizable = Array.from(document.querySelectorAll("#tab-quests textarea")).every((ta) => getComputedStyle(ta).resize !== "none");
          const consoleInputExists = Boolean(document.getElementById("v010ConsoleCmdInput"));
          const valRes = await window.validateCurrentStudioGraph();
          const bodyEmojis = (document.body.innerText || "").match(/[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}]/gu) || [];
          // Verify Quest Template dropdown options & Apply button on a task node
          activeSubTab = "tasks";
          const taskNode = { id: "esc_wolf_test_qa", title_en: "Initial Title" };
          let tplTestPassed = false;
          await selectBlueprintNode(taskNode);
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
            howtoText.includes("Complete Handbook & Workflow Guide") &&
            !/Quell-Ordner|Modulare|Komplettes|Danksagungen/i.test(packText + " " + howtoText)
          );

          // Test 12: Verify all 8 user-reported Quest & 3D fixes in live Gecko DOM
          window.switchTab("quests");
          activeSubTab = "story";
          await loadCampaignGraph("tm_escape.ltx");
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
          const overlaps = (currentGraph.nodes || []).filter((n) => {
            if (!selectedQuestNode || n.id === selectedQuestNode.id) return false;
            return Math.abs((n.x || 0) - (selectedQuestNode.x || 0)) < 240 && Math.abs((n.y || 0) - (selectedQuestNode.y || 0)) < 95;
          });
          const newNodeNoOverlap = Boolean(selCard && selectedQuestNode && overlaps.length === 0);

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
            setTimeout(() => {
              const btn = document.getElementById("btnPlayHere");
              if (btn && (!window.studioPlayMode || !window.studioPlayMode.active)) btn.click();
            }, 350);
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
