/* =========================================================================
   ANOMALY STUDIO 1.5.3 — 3D PRO TOOLBAR (Ruler + Camera Bookmarks)
   frontend/modules/pro_toolbar.js  (M2.3 slice 14 of the frontend strangler split)

   Builds the 3D viewport "Pro" toolbar: the 3D Ruler button with a live
   distance readout and the Camera Bookmarks select / save / delete / apply
   controls.  All measurement state is owned by frontend/modules/ruler_tool.js
   (M2.3 slice 10); all bookmark state + CRUD + persistence is owned by
   frontend/modules/camera_bookmarks.js (M2.3 slice 13).  This module owns
   only the toolbar DOM and its wiring.

   Plain ES module: no DOM/fetch at load time — every side effect goes
   through injected getters/callbacks, so it loads headless under Node and
   its deferred <script type="module"> tag can load after the classic-script
   monoliths.

   Usage:
     const tb = createStudioPro3DToolbar({
       containerEl: () => document.querySelector("#tab-map .viewport-toolbar"),
       viewportEl: () => document.getElementById("mapCanvas"),
       getCamera: () => mapCamera,
       getScene: () => mapScene,
       getControls: () => mapControls,
       escapeHtml,
       toast: (msg, isWarn) => showStudioToast(msg, isWarn),
     });
     tb.inject();   // builds the toolbar DOM + wires listeners (idempotent)
     tb.dispose();  // removes the toolbar, disarms the ruler, drops bookmarks

   Exposed in the browser as `window.createStudioPro3DToolbar` so the
   classic-script monoliths build their configured instance at call time.
   ========================================================================= */

import { createStudioRulerTool } from "./ruler_tool.js";
import { createStudioCameraBookmarks } from "./camera_bookmarks.js";

const BTN_RULER_ID = "btn3DRuler";
const DIST_TEXT_ID = "rulerDistText";
const BOOKMARK_SELECT_ID = "camBookmarkSelect";
const BOOKMARK_NAME_INPUT_ID = "inpCamBookmarkName";
const BTN_SAVE_ID = "btnSaveCamBookmark";
const BTN_DELETE_ID = "btnDeleteCamBookmark";

function defaultEscapeHtml(value) {
  if (value === null || value === undefined) return "";
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function setStyle(el, cssText) {
  if (!el || !el.style) return;
  el.style.cssText = cssText;
}

/**
 * Create a 3D Pro toolbar instance. Every side effect (DOM, localStorage,
 * 3D camera, toasts) is injected, so the factory is pure and runs headless
 * under Node with fake getters/callbacks.
 */
export function createStudioPro3DToolbar(opts = {}) {
  const containerEl = opts.containerEl;
  const viewportEl = opts.viewportEl || (() => {
    return typeof document !== "undefined" ? document.getElementById("mapCanvas") : undefined;
  });
  const getCamera = opts.getCamera || (() => undefined);
  const getScene = opts.getScene || (() => undefined);
  const getControls = opts.getControls || (() => undefined);
  const storage = opts.storage || (typeof localStorage !== "undefined" ? localStorage : undefined);
  const escapeHtml = opts.escapeHtml || defaultEscapeHtml;
  const toast = opts.toast || ((msg) => console.log(msg));
  const onChange = opts.onChange || (() => {});

  let wrap = null;
  let rulerBtn = null;
  let distText = null;
  let nameInput = null;
  let bookmarkSelect = null;
  let saveBtn = null;
  let deleteBtn = null;
  let rulerTool = null;
  let camBookmarks = null;
  let injected = false;

  function buildToolbar() {
    if (typeof document === "undefined") return false;
    const container = typeof containerEl === "function" ? containerEl() : containerEl;
    if (!container) return false;
    // Idempotent: a toolbar with the ruler button already exists.
    if (document.getElementById(BTN_RULER_ID)) return false;

    wrap = document.createElement("div");
    setStyle(wrap, "display:inline-flex;gap:5px;align-items:center;");

    rulerBtn = document.createElement("button");
    rulerBtn.setAttribute("type", "button");
    rulerBtn.className = "btn";
    rulerBtn.setAttribute("id", BTN_RULER_ID);
    rulerBtn.title = "3D Ruler: Click two points on the map to measure distance in meters";
    setStyle(rulerBtn, "padding:5px 9px;font-size:12px;");
    rulerBtn.textContent = "Ruler: ";
    distText = document.createElement("span");
    distText.setAttribute("id", DIST_TEXT_ID);
    distText.textContent = "Off";
    rulerBtn.appendChild(distText);
    wrap.appendChild(rulerBtn);

    bookmarkSelect = document.createElement("select");
    bookmarkSelect.className = "search-box";
    bookmarkSelect.setAttribute("id", BOOKMARK_SELECT_ID);
    bookmarkSelect.title = "Jump to a saved camera bookmark (stored in this browser)";
    setStyle(bookmarkSelect, "width:135px;padding:4px 6px;font-size:11px;margin:0;");
    const placeholder = document.createElement("option");
    placeholder.value = "";
    placeholder.textContent = "Camera bookmarks...";
    bookmarkSelect.appendChild(placeholder);
    wrap.appendChild(bookmarkSelect);

    nameInput = document.createElement("input");
    nameInput.setAttribute("type", "text");
    nameInput.className = "search-box";
    nameInput.setAttribute("id", BOOKMARK_NAME_INPUT_ID);
    nameInput.maxLength = 80;
    nameInput.placeholder = "Bookmark name";
    nameInput.title = "Name for the next camera bookmark (Enter saves)";
    setStyle(nameInput, "width:110px;padding:4px 6px;font-size:11px;margin:0;");
    wrap.appendChild(nameInput);

    saveBtn = document.createElement("button");
    saveBtn.setAttribute("type", "button");
    saveBtn.className = "btn";
    saveBtn.setAttribute("id", BTN_SAVE_ID);
    saveBtn.title = "Save current 3D camera position under the name on the left";
    setStyle(saveBtn, "padding:4px 7px;font-size:11px;");
    saveBtn.textContent = "Save view";
    wrap.appendChild(saveBtn);

    deleteBtn = document.createElement("button");
    deleteBtn.setAttribute("type", "button");
    deleteBtn.className = "btn";
    deleteBtn.setAttribute("id", BTN_DELETE_ID);
    deleteBtn.disabled = true;
    deleteBtn.title = "Delete the camera bookmark selected in the bookmark list";
    setStyle(deleteBtn, "padding:4px 7px;font-size:11px;");
    deleteBtn.textContent = "Delete view";
    wrap.appendChild(deleteBtn);

    container.appendChild(wrap);
    return true;
  }

  function inject() {
    if (injected) return true;
    if (!buildToolbar()) return false;

    // ---- 3D Ruler: state lives in ruler_tool.js; this toolbar owns the button + readout. ----
    rulerTool = createStudioRulerTool({
      getCamera,
      getScene,
      distTextId: DIST_TEXT_ID,
      btnId: BTN_RULER_ID,
      onPointOne: () => {
        if (distText) distText.textContent = "Click point 2...";
      },
      onDistanceMeters: (dist, _dx, _dy, _dz) => {
        if (distText) distText.textContent = `${dist.toFixed(2)} m (\u0394Y: ${_dy} m)`;
      },
      onClear: () => {
        if (distText) distText.textContent = "Off";
      },
    });
    if (typeof window !== "undefined") window.studioRulerTool = rulerTool;

    if (rulerBtn && rulerTool) {
      rulerBtn.addEventListener("click", () => {
        rulerTool.toggle();
        rulerBtn.classList.toggle("primary", rulerTool.isActive());
      });
    }

    const vp = typeof viewportEl === "function" ? viewportEl() : viewportEl;
    if (vp && rulerTool) {
      vp.addEventListener("click", (ev) => rulerTool.handleCanvasClick(ev));
    }

    // ---- Camera bookmarks: state + CRUD + persistence live in camera_bookmarks.js. ----
    camBookmarks = createStudioCameraBookmarks({
      storage,
      getCamera,
      getControls,
      getElements: () => ({
        select: document.getElementById(BOOKMARK_SELECT_ID),
        nameInput: document.getElementById(BOOKMARK_NAME_INPUT_ID),
        saveBtn: document.getElementById(BTN_SAVE_ID),
        deleteBtn: document.getElementById(BTN_DELETE_ID),
      }),
      toast,
      escapeHtml,
      onChange: () => {
        if (camBookmarks) camBookmarks.refreshDropdown();
        onChange();
      },
    });
    if (typeof window !== "undefined") window.studioCameraBookmarks = camBookmarks;
    if (camBookmarks) camBookmarks.refreshDropdown();

    if (nameInput && !nameInput.value) {
      const count = camBookmarks ? camBookmarks.getBookmarks().length : 0;
      nameInput.value = `View ${count + 1}`;
    }

    function commitSave() {
      const persisted = camBookmarks
        ? camBookmarks.save(nameInput ? nameInput.value : "")
        : false;
      if (nameInput) {
        const count = camBookmarks ? camBookmarks.getBookmarks().length : 0;
        nameInput.value = `View ${count + 1}`;
      }
      return persisted;
    }

    if (saveBtn) saveBtn.addEventListener("click", commitSave);
    if (nameInput) {
      nameInput.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter") {
          ev.preventDefault();
          commitSave();
        }
      });
    }
    if (deleteBtn) {
      deleteBtn.addEventListener("click", () => {
        if (camBookmarks) camBookmarks.deleteSelected();
      });
    }
    if (bookmarkSelect) {
      bookmarkSelect.addEventListener("change", () => {
        if (camBookmarks) camBookmarks.refreshDropdown();
        if (camBookmarks) camBookmarks.applySelected();
      });
    }

    injected = true;
    return true;
  }

  function dispose() {
    if (rulerTool) rulerTool.clear();
    if (wrap && wrap.parentElement) wrap.parentElement.removeChild(wrap);
    wrap = null;
    rulerBtn = null;
    distText = null;
    nameInput = null;
    bookmarkSelect = null;
    saveBtn = null;
    deleteBtn = null;
    rulerTool = null;
    camBookmarks = null;
    injected = false;
  }

  function isMounted() {
    return injected;
  }

  const api = {
    inject,
    dispose,
    isMounted,
    getRulerTool: () => rulerTool,
    getCameraBookmarks: () => camBookmarks,
  };

  if (typeof window !== "undefined" && !window.createStudioPro3DToolbar) {
    window.createStudioPro3DToolbar = createStudioPro3DToolbar;
  }
  return api;
}
