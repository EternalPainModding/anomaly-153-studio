/**
 * frontend/modules/mod_archive_panel.js  (M2.3 slice 7 of the frontend
 * strangler split)
 *
 * Mod-archive export panel: name / version / author inputs with live
 * filename preview (sanitization announced), validation before any
 * request, POST /api/quests/export_mod, and a browser download of the
 * produced .zip under exports/. Extracted verbatim from
 * frontend/studio_pro_tabs.js (ensureModArchivePanel /
 * openModArchivePanel / openSingleQuestExportPanel).
 *
 * Plain ES module: no framework; all browser access goes through the
 * captured `win`, so it loads headless under Node and every behaviour is
 * driven for real under Node (tests/m23_mod_archive_panel_node_test.js),
 * not string-matched.
 *
 *   const panel = createStudioModArchivePanel({ window });
 *   panel.open({
 *     title: "Export All Custom (.zip)",
 *     desc: "...",
 *     modName: "Anomaly_153_Custom_Quest_Mod",
 *     buildPayload: (v) => ({ mod_name: v.modName, version: v.version,
 *                             author: v.author, include_loadscreen: true }),
 *     onExported: (out, warnings) => { ... },
 *   });
 *
 * In the browser it is exposed as `window.createStudioModArchivePanel`
 * (factory) and `window.studioModArchivePanel` (singleton); the legacy
 * names `window.openModArchivePanel` / `window.openSingleQuestExportPanel`
 * stay wired so any caller keeps working -- zero dead inline copies,
 * single source of truth for the panel.
 */

"use strict";

const MOD_NAME_DEFAULT = "Anomaly_153_Custom_Quest_Mod";
const VERSION_DEFAULT = "1.0.0";
const AUTHOR_DEFAULT = "EternalPain";

const DESC_ALL = "Packages all custom quests, dialogs, string tables and 3D "
  + "spawns into a Mod Organizer 2 / ModDB ready .zip under "
  + "exports/ (local only, then downloaded). An existing archive with "
  + "the same filename is replaced.";
const DESC_SINGLE = "Packages only this quest (plus its string table and "
  + "custom 3D spawns) into a Mod Organizer 2 / ModDB ready .zip under "
  + "exports/ (local only, then downloaded). An existing archive with "
  + "the same filename is replaced.";

/**
 * Create a mod-archive panel. `win` is the browser window (or a test
 * fake) and supplies document, studioFetchJson and showStudioToast.
 * Everything is pure given `win`, so the module loads under Node without
 * a real window.
 */
export function createStudioModArchivePanel(opts = {}) {
  const win = opts.window;
  const doc = win && win.document;
  const fetchJson = opts.fetchJson || (win && win.studioFetchJson);
  const showToast = opts.showToast || (win && win.showStudioToast);

  // Per-instance state: the factory may be created for several windows in
  // tests, so panel/els must not leak between instances (single panel per
  // window is the real-browser invariant).
  let panel = null;
  let els = {}; // id -> element, filled by wireElements
  let panelEventsWired = false;

  function validationModule() {
    return win && typeof win.studioInputValidation === "object"
      ? win.studioInputValidation
      : null;
  }

  function validateInput(modName, version, author) {
    const iv = validationModule();
    if (iv && typeof iv.modArchiveValidateInput === "function") {
      return iv.modArchiveValidateInput(modName, version, author);
    }
    // Fallback when input_validation.js hasn't loaded yet: never crash,
    // validate non-empty names honestly, compute a safe zip filename.
    const name = String(modName || "").trim();
    const versionText = String(version || "").trim() || VERSION_DEFAULT;
    const safe = name.replace(/[^A-Za-z0-9_\-]+/g, "_") || "mod";
    return {
      ok: Boolean(name),
      error: name ? undefined : "input_validation not loaded.",
      modName: name,
      version: versionText,
      author: String(author || "").trim(),
      zipFilename: `${safe}_v${versionText}.zip`,
      sanitized: false,
      authorDefaulted: false,
    };
  }

  function wireElements(root) {
    root = root || panel;
    els.title = root.querySelector("#lblModArchiveTitle");
    els.desc = root.querySelector("#lblModArchiveDesc");
    els.name = root.querySelector("#inpModArchiveName");
    els.version = root.querySelector("#inpModArchiveVersion");
    els.author = root.querySelector("#inpModArchiveAuthor");
    els.preview = root.querySelector("#lblModArchivePreview");
    els.status = root.querySelector("#lblModArchiveStatus");
    els.exportBtn = root.querySelector("#btnModArchiveExport");
    els.closeBtn = root.querySelector("#btnModArchiveClose");
  }

  function setStatus(msg, color) {
    if (!els.status) return;
    els.status.textContent = msg || "";
    els.status.style.color = color || "#bdbcb2";
  }

  function refreshPreview() {
    if (!els.preview) return;
    const v = validateInput(
      els.name && els.name.value,
      els.version && els.version.value,
      els.author && els.author.value);
    if (v.ok) {
      els.preview.textContent =
        `Will write exports/${v.zipFilename}`
        + (v.sanitized ? " (name/version sanitized to this form)" : "")
        + (v.authorDefaulted ? " -- author empty, backend default author is used" : "");
    } else {
      els.preview.textContent = v.error;
    }
  }

  function closePanel() {
    if (panel) panel.style.display = "none";
  }

  async function runExportPreflightGate(extraPayload) {
    const project = (win && win.activeStudioProjectId) || extraPayload.project || "default";
    const level = (win && win.currentLevel) || extraPayload.level || "l01_escape";
    const preRes = await fetchJson("/api/preflight", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ project, level }),
    });
    const pre = await (typeof preRes.json === "function"
      ? preRes.json()
      : Promise.resolve(preRes || {}));
    if (!preRes.ok || !pre.ok) {
      const s = pre.summary || {};
      const errCount = s.error_count
        || (Array.isArray(pre.errors) ? pre.errors.length : 0);
      const detail = (Array.isArray(pre.errors) && pre.errors[0]
        && (pre.errors[0].message_en || pre.errors[0].code || pre.errors[0].error))
        || pre.error
        || `Pre-flight blocked export (${errCount} error(s))`;
      throw new Error(detail);
    }
  }

  async function handleExport() {
    if (!els.name || !els.version || !els.author) return;
    const v = validateInput(els.name.value, els.version.value, els.author.value);
    if (!v.ok) {
      setStatus(v.error, "#d29a86");
      return;
    }
    const payload = typeof panel._buildPayload === "function"
      ? panel._buildPayload(v)
      : { mod_name: v.modName, version: v.version, author: v.author, include_loadscreen: true };
    if (!fetchJson) {
      setStatus("studioFetchJson not available -- cannot export.", "#d29a86");
      return;
    }
    if (els.exportBtn) els.exportBtn.disabled = true;
    setStatus("Running pre-flight check…", "#bdbcb2");
    try {
      await runExportPreflightGate(payload);
      setStatus("Exporting…", "#bdbcb2");
      const res = await fetchJson("/api/quests/export_mod", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const out = await (typeof res.json === "function" ? res.json() : Promise.resolve(res || {}));
      if (!res.ok || !out.ok || !out.download_url) {
        throw new Error(out.error || `HTTP ${res && res.status}`);
      }
      const a = doc.createElement("a");
      a.href = out.download_url;
      a.download = out.zip_filename || "export.zip";
      doc.body.appendChild(a);
      a.click();
      a.remove();
      if (typeof panel._onExported === "function") {
        panel._onExported(out, Array.isArray(out.warnings) ? out.warnings : []);
      }
      const fileCount = Array.isArray(out.included_files) ? out.included_files.length : 0;
      const hasWarnings = Array.isArray(out.warnings) && out.warnings.length > 0;
      setStatus(
        `Created exports/${out.zip_filename} (${out.size_bytes} bytes, `
        + `${fileCount} included file(s)).`
        + (hasWarnings ? ` Warnings: ${out.warnings.join("; ")}` : ""),
        hasWarnings ? "#d6a055" : "#a9b287");
      if (showToast) {
        showToast(
          `Local mod archive created: exports/${out.zip_filename} `
          + `(${out.size_bytes} bytes, ${fileCount} file(s))`
          + (hasWarnings ? `\nWarnings: ${out.warnings.join("; ")}` : ""),
          hasWarnings);
      }
    } catch (err) {
      setStatus(
        `Mod archive export failed: ${(err && err.message) || err}. Nothing was downloaded.`,
        "#d29a86");
      if (showToast) {
        showToast(`Mod archive export failed: ${(err && err.message) || err}`, true);
      }
    } finally {
      if (els.exportBtn) els.exportBtn.disabled = false;
    }
  }

  function ensurePanel() {
    if (panel) return panel;
    if (!doc) return null;
    const existing = doc.getElementById("modArchivePanel");
    if (existing) {
      panel = existing;
    } else {
      panel = doc.createElement("div");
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
                   value="${MOD_NAME_DEFAULT}"
                   style="width:100%;padding:5px 6px;font-size:12px;margin-top:3px;box-sizing:border-box;">
          </label>
          <label style="font-size:11px;color:#bdbcb2;">Version
            <input type="text" id="inpModArchiveVersion" class="search-box" maxlength="128"
                   value="${VERSION_DEFAULT}"
                   style="width:100%;padding:5px 6px;font-size:12px;margin-top:3px;box-sizing:border-box;">
          </label>
          <label style="font-size:11px;color:#bdbcb2;">Author (readme / meta.ini)
            <input type="text" id="inpModArchiveAuthor" class="search-box" maxlength="4096"
                   value="${AUTHOR_DEFAULT}"
                   style="width:100%;padding:5px 6px;font-size:12px;margin-top:3px;box-sizing:border-box;">
          </label>
          <div id="lblModArchivePreview" style="font-size:11px;color:#a3a49b;font-family:monospace;"></div>
          <div id="lblModArchiveStatus" style="font-size:11px;color:#bdbcb2;"></div>
          <div style="display:flex;gap:8px;justify-content:flex-end;">
            <button type="button" class="btn" id="btnModArchiveClose" style="padding:5px 10px;font-size:12px;">Close</button>
            <button type="button" class="btn primary" id="btnModArchiveExport" style="padding:5px 10px;font-size:12px;">Export .zip</button>
          </div>
        </div>`;
      doc.body.appendChild(panel);
    }
    wireElements(panel);
    if (!panelEventsWired) {
      [els.name, els.version, els.author].forEach((el) =>
        el.addEventListener("input", refreshPreview));
      els.closeBtn.addEventListener("click", closePanel);
      panel.addEventListener("click", (ev) => {
        if (ev.target === panel) closePanel();
      });
      panel.addEventListener("keydown", (ev) => {
        if (ev.key === "Escape") closePanel();
      });
      els.exportBtn.addEventListener("click", handleExport);
      panelEventsWired = true;
    }
    refreshPreview();
    return panel;
  }

  /**
   * Open the panel. `opts.title` / `opts.desc` set the header; `opts.modName`
   * seeds the name input; `opts.buildPayload(v)` overrides the default export
   * payload; `opts.onExported(out, warnings)` runs after the download.
   */
  function open(opts = {}) {
    const p = ensurePanel();
    if (!p) return false;
    if (opts.title != null) els.title.textContent = String(opts.title);
    if (opts.desc != null) els.desc.textContent = String(opts.desc);
    els.name.value = String(opts.modName || MOD_NAME_DEFAULT);
    els.version.value = String(opts.version != null ? opts.version : els.version.value || VERSION_DEFAULT);
    els.author.value = String(opts.author != null ? opts.author : els.author.value || AUTHOR_DEFAULT);
    panel._buildPayload = typeof opts.buildPayload === "function" ? opts.buildPayload : null;
    panel._onExported = typeof opts.onExported === "function" ? opts.onExported : null;
    els.status.textContent = "";
    p.style.display = "flex";
    refreshPreview();
    try {
      els.name.focus();
      els.name.select();
    } catch (e) {
      /* best effort */
    }
    return true;
  }

  return {
    open,
    close: closePanel,
    refreshPreview,
    isOpen: () => Boolean(panel && panel.style.display !== "none"),
  };
}

// Browser wiring: factory + singleton + legacy names the monoliths still
// call (studio_pro_tabs.js). Everything is read at call time, so the
// deferred module can load after the classic scripts.
if (typeof window !== "undefined" && !window.createStudioModArchivePanel) {
  const studioModArchivePanel = createStudioModArchivePanel({ window });
  window.createStudioModArchivePanel = createStudioModArchivePanel;
  window.studioModArchivePanel = studioModArchivePanel;
  window.openModArchivePanel = function () {
    studioModArchivePanel.open({
      title: "Export All Custom (.zip)",
      desc: DESC_ALL,
      modName: MOD_NAME_DEFAULT,
      buildPayload: null,
      onExported: null,
    });
  };
  window.openSingleQuestExportPanel = function (opts) {
    if (!opts) return;
    studioModArchivePanel.open({
      title: `Export Single Quest (.zip): ${opts.questId}`,
      desc: DESC_SINGLE,
      modName: opts.modName || MOD_NAME_DEFAULT,
      buildPayload: typeof opts.buildPayload === "function" ? opts.buildPayload : null,
      onExported: typeof opts.onExported === "function" ? opts.onExported : null,
    });
  };
}
