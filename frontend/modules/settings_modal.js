/**
 * frontend/modules/settings_modal.js  (M2.3 slice 19 of the frontend
 * strangler split)
 *
 * Workspace-paths settings modal: Anomaly / MO2 / addons-input / mods-output
 * path inputs with OS + in-app folder browsing, MO2 mod import, experimental
 * labs toggle, and "Save & Validate All Paths". Extracted verbatim
 * (behaviour-wise) from frontend/studio_v010_alpha.js
 * (window.openStudioSettingsModal).
 *
 * Plain ES module: no DOM/fetch at load time. All browser access goes through
 * injected getters/callbacks, so it loads headless under Node and every
 * behaviour is driven for real under Node (tests/m23_settings_modal_node_test.js),
 * not string-matched.
 *
 *   const modal = createStudioSettingsModal({
   *     document,
   *     fetch: window.fetch,
   *     studioBackendError: (d, s) => window.studioBackendError(d, s),
   *     showToast: (msg, isError) => window.showStudioToast?.(msg, isError),
   *     pollConsoleLogs: () => window.pollConsoleLogs?.(),
   *     refreshActiveProjectBadge: () => window.refreshActiveProjectBadge?.(),
   *     openCrossPlatformDirPicker: (targetId, title) =>
   *       window.openCrossPlatformDirPicker?.(targetId, title),
   *     setShowExperimentalLabs: (checked) => window.setShowExperimentalLabs?.(checked),
   *     getStorage: (key, def) => window.studioStorageGet?.(key, def),
   *     escapeHtml: (s) => window.escapeHtml(s),
   *   });
   *   modal.open(isFirstRunPrompt);
 *
 * Exposed in-browser as `window.createStudioSettingsModal`; the monolith
 * (frontend/studio_v010_alpha.js) keeps `window.openStudioSettingsModal` as a
 * thin lazy delegate building the configured instance at call time. Zero dead
 * inline copy, single source of truth for the settings modal.
 */

"use strict";

export function createStudioSettingsModal(opts = {}) {
  const doc = opts.document;
  const fetch = opts.fetch;
  const studioBackendError = opts.studioBackendError;
  const showToast = opts.showToast;
  const pollConsoleLogs = opts.pollConsoleLogs;
  const refreshActiveProjectBadge = opts.refreshActiveProjectBadge;
  const openCrossPlatformDirPicker = opts.openCrossPlatformDirPicker;
  const setShowExperimentalLabs = opts.setShowExperimentalLabs;
  const getStorage = opts.getStorage;
  const escapeHtml = opts.escapeHtml;

  let modal = null;

  async function open(isFirstRunPrompt = false) {
    if (!doc) return;
    let modalEl = doc.getElementById("v010SettingsModal");
    if (!modalEl) {
      modalEl = doc.createElement("div");
      modalEl.id = "v010SettingsModal";
      modalEl.style.cssText =
        "position:fixed;inset:0;background:rgba(0,0,0,0.78);z-index:10030;display:flex;align-items:center;justify-content:center;padding:16px;";
      doc.body.appendChild(modalEl);
    }
    modalEl.style.display = "flex";
    let settingsLoaded = true;
    let settingsLoadError = "";

    if (!modalEl.innerHTML) {
      modalEl.innerHTML = `<div style="background:#202326;border:1px solid #c58a3a;border-radius:2px;padding:18px 24px;color:#f0eee6;font-size:13px;">Loading Paths & Settings...</div>`;
    }

    const [r, modsRes] = await Promise.all([
      (async () => {
        try {
          const x = await fetch("/api/settings");
          const d = await x.json().catch(() => null);
          if (!x.ok || !d || !d.settings) {
            throw new Error(studioBackendError(d, x.status));
          }
          return d;
        } catch (err) {
          settingsLoaded = false;
          settingsLoadError = String(err.message || err);
          return {};
        }
      })(),
      (async () => {
        try {
          const x = await fetch("/api/settings/importable_mods");
          const d = await x.json().catch(() => null);
          if (!x.ok || !d || d.ok === false || !Array.isArray(d.mods)) {
            throw new Error(studioBackendError(d, x.status));
          }
          return d;
        } catch (err) {
          return { mods: [], mods_error: String(err.message || err) };
        }
      })(),
    ]);
    const st = r.settings || {};
    const val = r.validation || {};
    const importableMods = modsRes.mods || [];
    const importableModsError = modsRes.mods_error || "";
    const showFirstRunBanner =
      isFirstRunPrompt || !st.first_run_completed || !val.anomaly_valid;

    modalEl.style.display = "flex";
    modalEl.innerHTML = `
      <div style="width:760px;max-width:96vw;max-height:92vh;overflow-y:auto;background:#202326;border:1px solid #8ab8b8;border-radius:2px;padding:20px;color:#e9e7de;box-shadow:0 16px 40px rgba(0,0,0,0.85);display:flex;flex-direction:column;gap:12px;">
        <div style="display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid #303438;padding-bottom:10px;">
          <div>
            <h3 style="margin:0;color:#8ab8b8;font-size:16px;">
              ${escapeHtml("Workspace Paths, Input/Output Folders & MO2 Mod Importer (Linux & Windows)")}
            </h3>
            <p style="font-size:11.5px;color:#a3a49b;margin:4px 0 0;">
              Direct .db0 VFS archive reader (zero unpacked/ folder required). Works natively on Linux and Windows.
            </p>
          </div>
          <button class="btn" id="btnAutoDetectPaths" style="font-size:11px;border-color:#8ab8b8;color:#8ab8b8;">
            Auto-Detect Paths
          </button>
        </div>

        ${
          !settingsLoaded
            ? `<div style="background:#5b332a;border:1px solid #8a4a3a;border-radius:2px;padding:10px 12px;font-size:12px;color:#d29a86;">
                <strong>Settings could not be loaded:</strong> ${escapeHtml(settingsLoadError)}<br>
                Saving is blocked so empty fields cannot overwrite your stored paths. Close and reopen to retry.
              </div>`
            : ""
        }
        ${
          showFirstRunBanner
            ? `<div style="background:#202326;border:1px solid #174b50;border-radius:2px;padding:10px 12px;font-size:12px;color:#a9c8c4;">
                <strong>First-Launch Setup Wizard:</strong>
                "Please verify or select your S.T.A.L.K.E.R. Anomaly 1.5.3 installation path, Mod Organizer 2 (MO2) directory, Addons Input folder, and Mods Output folder."
              </div>`
            : ""
        }

        <!-- 1. Anomaly 1.5.3 Path -->
        <div style="background:#1d2123;border:1px solid #303438;border-radius:2px;padding:10px 12px;">
          <label style="font-size:12px;font-weight:700;color:#bdbcb2;display:block;margin-bottom:4px;">
            1. S.T.A.L.K.E.R. Anomaly 1.5.3 Installation Path (Required):
          </label>
          <div style="display:flex;gap:6px;align-items:center;">
            <input id="inpSettingAnomalyPath" type="text" class="search-box" style="flex:1;margin:0;" placeholder="C:\\Games\\Anomaly-1.5.3 or /path/to/Anomaly" value="${escapeHtml(st.anomaly_path || "")}">
            <button class="btn btn-os-browse" data-target="inpSettingAnomalyPath" data-title="Select S.T.A.L.K.E.R. Anomaly 1.5.3 Directory" style="font-size:11px;">Browse (OS)</button>
            <button class="btn btn-tree-browse" data-target="inpSettingAnomalyPath" data-title="Select S.T.A.L.K.E.R. Anomaly 1.5.3 Directory" style="font-size:11px;">Navigator</button>
          </div>
          <div style="font-size:11px;margin-top:4px;color:${val.anomaly_valid ? "#a9b287" : "#d29a86"};">
            ${val.anomaly_valid ? `Valid (${val.anomaly_db0_count} packed .db0 archives detected)` : "Please select a valid Anomaly 1.5.3 root folder containing db/*.db0"}
          </div>
        </div>

        <!-- 2. Mod Organizer 2 (MO2) Path -->
        <div style="background:#1d2123;border:1px solid #303438;border-radius:2px;padding:10px 12px;">
          <label style="font-size:12px;font-weight:700;color:#bdbcb2;display:block;margin-bottom:4px;">
            2. Mod Organizer 2 (MO2) Path (Optional, for MO2 mod import & direct deployment):
          </label>
          <div style="display:flex;gap:6px;align-items:center;">
            <input id="inpSettingMo2Path" type="text" class="search-box" style="flex:1;margin:0;" placeholder="C:\\Modding\\MO2 or /path/to/MO2" value="${escapeHtml(st.mo2_path || "")}">
            <button class="btn btn-os-browse" data-target="inpSettingMo2Path" data-title="Select Mod Organizer 2 (MO2) Directory" style="font-size:11px;">Browse (OS)</button>
            <button class="btn btn-tree-browse" data-target="inpSettingMo2Path" data-title="Select Mod Organizer 2 (MO2) Directory" style="font-size:11px;">Navigator</button>
          </div>
          <div style="font-size:11px;margin-top:4px;color:${val.mo2_valid ? "#a9b287" : "#d6a055"};">
            ${val.mo2_valid ? `Valid MO2 directory (${val.mo2_mod_count || val.mo2_mods_Count || 0} mods found in ${escapeHtml(val.mo2_mods_dir)})` : "Optional MO2 root or instance folder"}
          </div>
        </div>

        <!-- 3. Addons / Mods Input Folder -->
        <div style="background:#1d2123;border:1px solid #303438;border-radius:2px;padding:10px 12px;">
          <label style="font-size:12px;font-weight:700;color:#bdbcb2;display:block;margin-bottom:4px;">
            3. Addons / Mods Input Folder (Source folder for external addons & unpacked mods):
          </label>
          <div style="display:flex;gap:6px;align-items:center;">
            <input id="inpSettingAddonsInputPath" type="text" class="search-box" style="flex:1;margin:0;" placeholder="Folder containing unpacked addons/mods to edit or merge" value="${escapeHtml(st.addons_input_path || "")}">
            <button class="btn btn-os-browse" data-target="inpSettingAddonsInputPath" data-title="Select Addons / Mods Input Folder" style="font-size:11px;">Browse (OS)</button>
            <button class="btn btn-tree-browse" data-target="inpSettingAddonsInputPath" data-title="Select Addons / Mods Input Folder" style="font-size:11px;">Navigator</button>
          </div>
          <div style="font-size:11px;margin-top:4px;color:${val.addons_input_valid ? "#a9b287" : "#a3a49b"};">
            ${val.addons_input_valid ? `Ready (${val.addons_input_count || 0} addon folders detected)` : "Will be created automatically on save if it does not exist"}
          </div>
        </div>

        <!-- 4. Mods Output Folder -->
        <div style="background:#1d2123;border:1px solid #303438;border-radius:2px;padding:10px 12px;">
          <label style="font-size:12px;font-weight:700;color:#bdbcb2;display:block;margin-bottom:4px;">
            4. Mods Output Folder (Target directory for built .db0 archives & mod packages):
          </label>
          <div style="display:flex;gap:6px;align-items:center;">
            <input id="inpSettingModsOutputPath" type="text" class="search-box" style="flex:1;margin:0;" placeholder="Folder where exported .db0 / mod packages are written" value="${escapeHtml(st.mods_output_path || "")}">
            <button class="btn btn-os-browse" data-target="inpSettingModsOutputPath" data-title="Select Mods Output Folder" style="font-size:11px;">Browse (OS)</button>
            <button class="btn btn-tree-browse" data-target="inpSettingModsOutputPath" data-title="Select Mods Output Folder" style="font-size:11px;">Navigator</button>
          </div>
          <div style="font-size:11px;margin-top:4px;color:${val.mods_output_valid ? "#a9b287" : "#a3a49b"};">
            ${val.mods_output_valid ? `Ready (${escapeHtml(st.mods_output_path)})` : "Will be created automatically on save if it does not exist"}
          </div>
        </div>

        <!-- 5. Direct Mod Importer from MO2 / Addons Input Folder -->
        <div style="background:#1d2123;border:1px solid #3b4044;border-radius:2px;padding:10px 12px;">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
            <span style="font-size:12px;font-weight:700;color:#8ab8b8;">
              Import Mod from Mod Organizer 2 (MO2) or Addons Input Folder
            </span>
            <span style="font-size:11px;color:#a3a49b;">${importableMods.length} mods available</span>
          </div>
          <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
            <select id="selImportableMod" class="search-box" style="flex:1;min-width:240px;margin:0;">
              ${
                importableModsError
                  ? `<option value="">-- Mod list could not be loaded (${escapeHtml(importableModsError)}) -- close and reopen Settings to retry --</option>`
                  : importableMods.length === 0
                  ? (val.mo2_valid || val.addons_input_valid
                    ? `<option value="">-- No importable mods found in the configured MO2 / addons paths --</option>`
                    : `<option value="">-- Save MO2 Path or Addons Input Path above to list mods --</option>`)
                  : importableMods
                      .map(
                        (m) =>
                          `<option value="${escapeHtml(m.path)}" data-name="${escapeHtml(m.name)}">[${escapeHtml(m.source)}] ${escapeHtml(m.name)} (${m.has_gamedata ? "gamedata" : "root"}${m.db0_count ? ", " + m.db0_count + " .db0" : ""})</option>`
                      )
                      .join("")
              }
            </select>
            <label style="font-size:11px;color:#bdbcb2;display:flex;align-items:center;gap:4px;cursor:pointer;">
              <input type="checkbox" id="chkImportAsNewProj" checked>
              Create as new Studio project
            </label>
            <button class="btn primary" id="btnImportModNow" style="font-size:11px;" ${importableMods.length === 0 ? "disabled" : ""}>
              Import Selected Mod
            </button>
          </div>
        </div>

        <div style="background:#1d2123;border:1px solid #303438;border-radius:2px;padding:10px 12px;">
          <label style="font-size:12px;font-weight:700;color:#bdbcb2;display:block;margin-bottom:6px;">Editor UI</label>
          <label style="display:flex;align-items:flex-start;gap:8px;cursor:pointer;font-size:11.5px;color:#bdbcb2;line-height:1.45;">
            <input type="checkbox" id="chkShowExperimentalLabs" ${
              getStorage
                && getStorage("anomaly_studio_show_experimental_labs", "0") === "1"
                ? "checked" : ""}>
            <span>Show experimental / unavailable lab controls (503 stubs such as landscape patcher, NavMesh builder, static prop baker, and texture pipeline). Off by default.</span>
          </label>
        </div>

        <div style="display:flex;justify-content:flex-end;gap:8px;padding-top:6px;border-top:1px solid #303438;">
          <button class="btn" id="btnCloseSettingsModal">Close</button>
          <button class="btn primary" id="btnSaveSettingsModal" style="font-weight:700;" ${settingsLoaded ? "" : "disabled title=\"Blocked: settings not loaded\""}>Save & Validate All Paths</button>
        </div>
      </div>
    `;

    doc.getElementById("chkShowExperimentalLabs")?.addEventListener("change", (ev) => {
      if (typeof setShowExperimentalLabs === "function") {
        setShowExperimentalLabs(Boolean(ev.target.checked));
      }
    });

    modalEl.querySelectorAll(".btn-os-browse").forEach((btn) => {
      btn.onclick = async () => {
        const targetId = btn.getAttribute("data-target");
        const title = btn.getAttribute("data-title") || "Select Folder";
        const inp = doc.getElementById(targetId);
        let res;
        try {
          res = await fetch("/api/settings/browse_dir", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ title, initial_dir: inp ? inp.value.trim() : "" }),
          }).then(async (x) => {
            const d = await x.json().catch(() => null);
            if (!d) throw new Error(`HTTP ${x.status} (no JSON response)`);
            return d;
          });
        } catch (err) {
          showToast?.(
            `Native folder dialog failed (${err.message || err}) -- opening the in-app folder picker instead.`,
            true);
          await openCrossPlatformDirPicker?.(targetId, title);
          return;
        }
        if (res.picker_mode === "list_dirs" || res.use_list_dirs) {
          await openCrossPlatformDirPicker?.(targetId, title);
          return;
        }
        if (res.ok && res.path && inp) {
          inp.value = res.path;
        } else if (!res.cancelled) {
          await openCrossPlatformDirPicker?.(targetId, title);
        }
      };
    });

    modalEl.querySelectorAll(".btn-tree-browse").forEach((btn) => {
      btn.onclick = async () => {
        const targetId = btn.getAttribute("data-target");
        const title = btn.getAttribute("data-title") || "Select Folder";
        await openCrossPlatformDirPicker?.(targetId, title);
      };
    });

    const btnAutoDetect = doc.getElementById("btnAutoDetectPaths");
    btnAutoDetect.onclick = async () => {
      if (btnAutoDetect.disabled) return;
      btnAutoDetect.disabled = true;
      try {
        const x = await fetch("/api/settings", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ auto_detect: true }),
        });
        const d = await x.json().catch(() => null);
        if (!x.ok || !d || d.ok === false) {
          throw new Error(studioBackendError(d, x.status));
        }
        showToast?.("Auto-detected paths on this machine!", false);
        btnAutoDetect.disabled = false;
        await open(isFirstRunPrompt);
      } catch (err) {
        btnAutoDetect.disabled = false;
        showToast?.(`Auto-detect failed: ${err.message || err}`, true);
      }
    };

    const btnImport = doc.getElementById("btnImportModNow");
    if (btnImport) {
      btnImport.onclick = async () => {
        const sel = doc.getElementById("selImportableMod");
        const modPath = sel ? sel.value : "";
        if (!modPath) return;
        const createNew = !!doc.getElementById("chkImportAsNewProj")?.checked;
        btnImport.disabled = true;
        btnImport.textContent = "Importing...";
        let res;
        try {
          const x = await fetch("/api/settings/import_mod", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ mod_path: modPath, create_new_project: createNew }),
          });
          res = await x.json().catch(() => null);
          if (!res) throw new Error(`HTTP ${x.status} (no JSON response)`);
          if (!x.ok || res.ok === false) {
            throw new Error(studioBackendError(res, x.status));
          }
        } catch (err) {
          res = { ok: false, error: (err && err.message) || String(err) };
        }
        await pollConsoleLogs?.();
        await refreshActiveProjectBadge?.();
        if (res.ok) {
          showToast?.(
            "Imported " + res.source_mod_name + " into project " + res.project_id + " (" + res.copied_files + " files)!",
            false
          );
          modalEl.style.display = "none";
        } else {
          showToast?.(res.error || "Import failed", true);
          btnImport.disabled = false;
          btnImport.textContent = "Import Selected Mod";
        }
      };
    }

    doc.getElementById("btnCloseSettingsModal").onclick = () => (modalEl.style.display = "none");
    const btnSave = doc.getElementById("btnSaveSettingsModal");
    btnSave.onclick = async () => {
      if (!settingsLoaded) {
        showToast?.("Save blocked: settings were not loaded.", true);
        return;
      }
      if (btnSave.disabled) return;
      const anomaly_path = doc.getElementById("inpSettingAnomalyPath").value.trim();
      const mo2_path = doc.getElementById("inpSettingMo2Path").value.trim();
      const addons_input_path = doc.getElementById("inpSettingAddonsInputPath").value.trim();
      const mods_output_path = doc.getElementById("inpSettingModsOutputPath").value.trim();
      btnSave.disabled = true;
      btnSave.textContent = "Saving...";
      let res;
      try {
        const x = await fetch("/api/settings", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            anomaly_path,
            mo2_path,
            addons_input_path,
            mods_output_path,
          }),
        });
        res = await x.json().catch(() => null);
        if (!x.ok || !res || res.ok === false) {
          throw new Error(studioBackendError(res, x.status));
        }
      } catch (err) {
        btnSave.disabled = false;
        btnSave.textContent = "Save & Validate All Paths";
        showToast?.(`Settings save failed: ${(err && err.message) || err}`, true);
        return;
      }
      await pollConsoleLogs?.();
      if (typeof globalThis.window !== "undefined"
          && typeof globalThis.window.refreshWorldOverviewFromServer === "function") {
        try {
          await globalThis.window.refreshWorldOverviewFromServer();
        } catch {
          /* toast already shown by overview refresh */
        }
      }
      const val = res.validation || {};
      const saveWarnings = Array.isArray(res.warnings) ? res.warnings : [];
      showToast?.(
        val.anomaly_valid
          ? `Workspace paths saved! (${val.anomaly_db0_count || 0} .db0 archives indexed)`
            + (saveWarnings.length ? ` Warning: ${saveWarnings.join(" ")}` : "")
          : "Warning: Anomaly path has no db/*.db0 archives",
        !val.anomaly_valid
      );
      modalEl.style.display = "none";
    };
  }

  return { open };
}

if (typeof window !== "undefined") {
  window.createStudioSettingsModal = createStudioSettingsModal;
}
