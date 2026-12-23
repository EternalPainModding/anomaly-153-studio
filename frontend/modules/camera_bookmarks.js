/**
 * frontend/modules/camera_bookmarks.js  (M2.3 slice 13)
 *
 * Camera bookmark CRUD for the 3D viewport: load/save/apply/delete
 * bookmarked camera positions persisted in browser storage.
 *
 * Plain ES module: no DOM/fetch at load time — all browser access goes
 * through injected getters/callbacks, so it loads headless under Node
 * and is covered by real logic tests
 * (tests/m23_camera_bookmarks_node_test.js). In the browser it is
 * exposed as `window.createStudioCameraBookmarks` (factory); the
 * monolith builds `window.studioCameraBookmarks` at call time.
 *
 *   const cb = createStudioCameraBookmarks({
 *     storage: window.localStorage,
 *     getCamera: () => mapCamera,
 *     getControls: () => mapControls,
 *     getElements: () => ({ select, nameInput, saveBtn, deleteBtn }),
 *     toast: (msg, isWarn) => showStudioToast(msg, isWarn),
 *     escapeHtml,
 *     onChange: () => cb.refreshDropdown(),
 *   });
 *   cb.load();                    // [] on any error, never throws
 *   cb.getBookmarks();            // [{ name, pos: [x,y,z], target: [x,y,z] }]
 *   cb.save(nameRaw);             // validate + push + persist + toast -> boolean
 *   cb.deleteSelected();          // remove toolbar-selected + persist + toast -> boolean
 *   cb.deleteByIndex(idx);        // remove bookmark at row index -> boolean
 *   cb.applySelected();           // move camera + controls to toolbar-selected -> boolean
 *   cb.applyByIndex(idx);         // move camera + controls to row index -> boolean
 *   cb.refreshDropdown();         // rebuild <option> list + delete-btn state
 */

"use strict";

import {
  cameraBookmarkLoad,
  cameraBookmarkSave,
  cameraBookmarkValidateName,
} from "./input_validation.js";

const CAM_BOOKMARK_STORAGE_KEY = "anomaly_cam_bookmarks_v1";

function defaultEscapeHtml(value) {
  if (value === null || value === undefined) return "";
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

/**
 * Create a camera-bookmark instance. Every side effect (DOM, storage,
 * 3D camera, toasts) is injected, so the factory is pure and runs
 * headless under Node with fake getters/callbacks.
 */
export function createStudioCameraBookmarks(opts = {}) {
  const storage = opts.storage;
  const getCamera = opts.getCamera;
  const getControls = opts.getControls;
  const getElements = opts.getElements || (() => ({}));
  const toast = opts.toast || ((msg) => console.log(msg));
  const escapeHtml = opts.escapeHtml || defaultEscapeHtml;
  const onChange = opts.onChange || (() => {});

  let bookmarks = [];
  let loaded = false;

  function load() {
    if (loaded) return bookmarks.slice();
    loaded = true;
    try {
      bookmarks = cameraBookmarkLoad(storage) || [];
    } catch (e) {
      bookmarks = [];
    }
    onChange();
    return bookmarks.slice();
  }

  function getBookmarks() {
    return bookmarks.slice();
  }

  function elements() {
    return getElements ? getElements() : {};
  }

  function refreshDropdown() {
    const { select, deleteBtn } = elements();
    if (!select) return;
    load();
    select.innerHTML =
      `<option value="">Camera bookmarks (${bookmarks.length})...</option>` +
      bookmarks.map(
        (b, i) => `<option value="${i}">${escapeHtml(b.name)}</option>`
      ).join("");
    if (deleteBtn) deleteBtn.disabled = select.value === "";
  }

  function save(nameRaw) {
    load();
    const cam = getCamera ? getCamera() : null;
    const ctrl = getControls ? getControls() : null;
    if (!cam || !ctrl) {
      toast(
        "Camera bookmark: 3D camera is not ready yet -- load a level first. Nothing was saved.",
        true,
      );
      return false;
    }
    const v = cameraBookmarkValidateName(
      nameRaw,
      bookmarks.map((b) => b.name),
    );
    if (!v.ok) {
      toast(v.error, true);
      return false;
    }
    bookmarks.push({
      name: v.name,
      pos: [cam.position.x, cam.position.y, cam.position.z],
      target: [ctrl.target.x, ctrl.target.y, ctrl.target.z],
    });
    const persisted = cameraBookmarkSave(storage, bookmarks);
    refreshDropdown();
    toast(
      persisted
        ? `Camera bookmark "${v.name}" saved (${bookmarks.length} total, stored in this browser).`
        : `Camera bookmark "${v.name}" kept for this session only -- `
          + "browser storage refused it (full or blocked), so it "
          + "will be gone after a reload.",
      !persisted,
    );
    onChange();
    return persisted;
  }

  function deleteSelected() {
    const { select } = elements();
    return deleteByIndex(select ? select.value : "");
  }

  function deleteByIndex(idx) {
    load();
    const index = parseInt(idx, 10);
    if (isNaN(index) || !bookmarks[index]) {
      toast(
        "Delete camera bookmark: select one in the bookmark list first. Nothing was deleted.",
        true,
      );
      return false;
    }
    const removed = bookmarks.splice(index, 1)[0];
    const persisted = cameraBookmarkSave(storage, bookmarks);
    refreshDropdown();
    toast(
      persisted
        ? `Camera bookmark "${removed.name}" deleted (${bookmarks.length} left).`
        : `Camera bookmark "${removed.name}" deleted for this session only -- `
          + "browser storage refused the update, so it may reappear after a reload.",
      !persisted,
    );
    onChange();
    return persisted;
  }

  function applySelected() {
    const { select } = elements();
    return applyByIndex(select ? select.value : "");
  }

  function applyByIndex(idx) {
    load();
    const index = parseInt(idx, 10);
    if (isNaN(index) || !bookmarks[index]) return false;
    const cam = getCamera ? getCamera() : null;
    const ctrl = getControls ? getControls() : null;
    if (!cam || !ctrl) return false;
    const b = bookmarks[index];
    cam.position.set(b.pos[0], b.pos[1], b.pos[2]);
    ctrl.target.set(b.target[0], b.target[1], b.target[2]);
    ctrl.update();
    refreshDropdown();
    onChange();
    return true;
  }

  function dispose() {
    // No listeners or timers are owned here; the monolith owns the
    // button click/change listeners and can remove them on teardown.
  }

  const api = {
    load,
    getBookmarks,
    save,
    deleteSelected,
    deleteByIndex,
    applySelected,
    applyByIndex,
    refreshDropdown,
    dispose,
  };

  if (typeof window !== "undefined" && !window.createStudioCameraBookmarks) {
    window.createStudioCameraBookmarks = createStudioCameraBookmarks;
  }
  return api;
}
