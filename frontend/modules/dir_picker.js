/**
 * frontend/modules/dir_picker.js  (M2.3 slice 9 of the frontend strangler split)
 *
 * Cross-platform (Linux & Windows) in-app folder picker: queries
 * POST /api/settings/list_dirs via the captured `win.studioFetchJson`,
 * renders drives/roots, subdirectories and an editable path input, and
 * writes the chosen path back into a target input. Extracted verbatim
 * (behaviour-wise) from frontend/studio_v010_alpha.js
 * (`window.openCrossPlatformDirPicker`) -- the monolith now only holds a
 * thin call-time delegate.
 *
 * Plain ES module: no framework; all browser access goes through the
 * captured `win`, so it loads headless under Node and every behaviour is
 * driven for real under Node (tests/m23_dir_picker_node_test.js).
 *
 *   const picker = createStudioDirPicker({ window });
 *   await picker.open(targetInputId, titleText);
 *
 * In the browser it is exposed as `window.createStudioDirPicker` (factory)
 * and `window.studioDirPicker` (singleton); the legacy name
 * `window.openCrossPlatformDirPicker` stays wired as a thin delegate so
 * any caller keeps working -- zero dead inline copies, single source of
 * truth for the folder picker UI.
 */

"use strict";

const DEFAULT_TITLE = "Select Folder (Native Linux & Windows Navigator)";
const PICKER_ID = "v010CrossDirPickerModal";

export function createStudioDirPicker(opts = {}) {
  const win = opts.window;
  const doc = win && win.document;
  const fetchJson = opts.fetchJson || (win && win.studioFetchJson);

  let picker = null;
  let targetInput = null;
  let pathInput = null;
  let pickerTitle = DEFAULT_TITLE;
  let currentDir = "";
  let lastDirPath = "";

  function close() {
    if (picker) picker.style.display = "none";
  }

  function button(text, id, className, cssText, onclick) {
    const b = doc.createElement("button");
    b.type = "button";
    b.textContent = text;
    if (id) b.id = id;
    if (className) b.className = className;
    if (cssText) b.style.cssText = cssText;
    if (onclick) b.addEventListener("click", onclick);
    return b;
  }

  function subdirRow(sd, onChoose) {
    const r = doc.createElement("div");
    r.className = "dir-row-item";
    r.dataset.path = sd.path || "";
    const label = doc.createElement("span");
    label.style.cssText = "font-family:monospace;color:#e9e7de;";
    label.textContent = `[DIR] ${sd.name}`;
    const tag = doc.createElement("span");
    tag.style.cssText = "font-size:10px;color:#a9b287;";
    const tags = [];
    if (sd.is_anomaly_candidate) tags.push("[db/*.db0 detected]");
    if (sd.is_mo2_candidate) tags.push("[MO2 detected]");
    tag.textContent = tags.join(" ");
    r.appendChild(label);
    r.appendChild(tag);
    r.style.cssText =
      "display:flex;justify-content:space-between;align-items:center;"
      + "padding:5px 8px;border-radius:4px;cursor:pointer;"
      + "background:#202326;border:1px solid #303438;font-size:12px;";
    if (onChoose) r.addEventListener("click", () => onChoose(sd.path || ""));
    return r;
  }

  async function loadAndRender(dirPath) {
    if (!picker) return;
    lastDirPath = dirPath || "";
    let res;
    try {
      if (!fetchJson) throw new Error("studioFetchJson not available");
      res = await fetchJson("/api/settings/list_dirs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path: lastDirPath }),
      });
    } catch (err) {
      renderError(String((err && err.message) || err), lastDirPath);
      return;
    }
    renderDirs(res, lastDirPath);
  }

  function renderError(msg, dirPath) {
    picker.textContent = "";
    picker.style.display = "flex";
    const box = doc.createElement("div");
    box.style.cssText =
      "width:520px;max-width:95vw;background:#1d2123;border:1px solid #8a4a3a;"
      + "border-radius:10px;padding:16px;color:#d29a86;font-size:13px;";
    const head = doc.createElement("strong");
    head.textContent = `Folder list could not be loaded: ${msg}`;
    box.appendChild(head);
    const hint = doc.createElement("div");
    hint.textContent = "No folder was selected and nothing was changed.";
    box.appendChild(hint);
    const btns = doc.createElement("div");
    btns.style.cssText = "margin-top:12px;display:flex;gap:8px;justify-content:flex-end;";
    btns.appendChild(button("Retry", "btnRetryDirPicker", "btn", "",
      () => loadAndRender(dirPath)));
    btns.appendChild(button("Close", "btnCloseDirPickerErr", "btn", "", close));
    box.appendChild(btns);
    picker.appendChild(box);
  }

  function renderDirs(res, dirPath) {
    picker.textContent = "";
    picker.style.display = "flex";
    currentDir = res.current_path || "";
    const roots = res.roots || [];
    const subdirs = res.subdirs || [];
    const parentPath = res.parent_path || currentDir;
    const truncated = Boolean(res.truncated);

    const container = doc.createElement("div");
    container.style.cssText =
      "width:680px;max-width:95vw;max-height:85vh;background:#1d2123;"
      + "border:1px solid #8ab8b8;border-radius:10px;padding:16px;"
      + "color:#e9e7de;display:flex;flex-direction:column;gap:10px;"
      + "box-shadow:0 20px 50px rgba(0,0,0,0.9);";

    const header = doc.createElement("div");
    header.style.cssText =
      "display:flex;justify-content:space-between;align-items:center;"
      + "border-bottom:1px solid #303438;padding-bottom:8px;";
    const title = doc.createElement("strong");
    title.style.cssText = "color:#8ab8b8;font-size:14px;";
    title.textContent = pickerTitle;
    header.appendChild(title);
    header.appendChild(button("Cancel", "btnCloseDirPicker", "btn",
      "padding:2px 8px;font-size:11px;", close));
    container.appendChild(header);

    const rootsBar = doc.createElement("div");
    rootsBar.style.cssText = "display:flex;gap:6px;flex-wrap:wrap;align-items:center;";
    const rootsLabel = doc.createElement("span");
    rootsLabel.style.cssText = "font-size:11px;color:#a3a49b;";
    rootsLabel.textContent = "Drives / Roots:";
    rootsBar.appendChild(rootsLabel);
    roots.forEach((rt) => {
      rootsBar.appendChild(button(rt, null, "btn-dir-root",
        "padding:2px 8px;font-size:11px;", () => loadAndRender(rt)));
    });
    rootsBar.appendChild(button("Up One Level (..)", "btnDirUp", "btn",
      "padding:2px 8px;font-size:11px;margin-left:auto;",
      () => loadAndRender(parentPath)));
    container.appendChild(rootsBar);

    const pathRow = doc.createElement("div");
    pathRow.style.cssText = "display:flex;gap:6px;align-items:center;";
    const inp = doc.createElement("input");
    inp.id = "inpDirPickerCurrent";
    inp.type = "text";
    inp.className = "search-box";
    inp.style.cssText = "flex:1;margin:0;font-family:monospace;font-size:12px;";
    inp.value = currentDir;
    pathInput = inp;
    const btnGo = button("Go", "btnDirGo", "btn", "padding:4px 10px;font-size:11px;",
      () => loadAndRender((pathInput && pathInput.value.trim()) || ""));
    pathRow.appendChild(inp);
    pathRow.appendChild(btnGo);
    container.appendChild(pathRow);

    const list = doc.createElement("div");
    list.style.cssText =
      "flex:1;min-height:240px;max-height:360px;overflow-y:auto;"
      + "background:#202326;border:1px solid #303438;border-radius:6px;"
      + "padding:6px;display:flex;flex-direction:column;gap:3px;";
    if (subdirs.length === 0) {
      const empty = doc.createElement("div");
      empty.style.cssText = "padding:12px;color:#777873;font-size:12px;";
      empty.textContent = "No subdirectories in this folder.";
      list.appendChild(empty);
    } else {
      subdirs.forEach((sd) => list.appendChild(subdirRow(sd, loadAndRender)));
    }
    if (truncated) {
      const note = doc.createElement("div");
      note.style.cssText = "padding:8px;color:#a3a49b;font-size:11px;";
      note.textContent = `Showing first ${subdirs.length} of `
        + `${res.total_subdirs} subdirectories — type the path above or `
        + "open a parent folder to reach the rest.";
      list.appendChild(note);
    }
    container.appendChild(list);

    const footer = doc.createElement("div");
    footer.style.cssText =
      "display:flex;justify-content:flex-end;gap:8px;padding-top:6px;"
      + "border-top:1px solid #303438;";
    footer.appendChild(button("Use This Folder", "btnSelectThisFolder", "btn primary",
      "font-weight:700;", () => {
        const chosen = ((pathInput && pathInput.value.trim()) || currentDir);
        if (targetInput && chosen) targetInput.value = chosen;
        close();
      }));
    container.appendChild(footer);

    picker.appendChild(container);
  }

  async function open(targetInputId, titleText) {
    if (!doc) return false;
    if (!picker) {
      picker = doc.createElement("div");
      picker.id = PICKER_ID;
      picker.style.cssText =
        "position:fixed;inset:0;background:rgba(0,0,0,0.82);z-index:10050;"
        + "display:flex;align-items:center;justify-content:center;padding:16px;";
      doc.body.appendChild(picker);
    }
    targetInput = targetInputId ? doc.getElementById(targetInputId) : null;
    pickerTitle = titleText || DEFAULT_TITLE;
    currentDir = targetInput ? targetInput.value.trim() : "";
    await loadAndRender(currentDir);
    return true;
  }

  return { open, close };
}

// Browser wiring: factory + singleton + legacy window.* name the monolith
// still calls (studio_v010_alpha.js). Everything is read at call time, so
// the deferred module can load after the classic scripts.
if (typeof window !== "undefined" && !window.createStudioDirPicker) {
  const studioDirPicker = createStudioDirPicker({ window });
  window.createStudioDirPicker = createStudioDirPicker;
  window.studioDirPicker = studioDirPicker;
  window.openCrossPlatformDirPicker = async function (targetInputId, titleText) {
    const p = window.studioDirPicker;
    if (!p) return;
    await p.open(targetInputId, titleText);
  };
}
