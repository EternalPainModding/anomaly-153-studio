/**
 * frontend/modules/ltx_project_switch.js
 *
 * Keeps the LTX editor bound to the active project.
 *
 * The editor holds one file's text and saves it as an override for the
 * project that was active when it was loaded.  When the user switches
 * project (Project Manager create/switch, a badge refresh that picks up a
 * backend change, or a QA reset), the old buffer must not stay alive under
 * the new project: saving it would ship the previous project's content as
 * the new project's override.  This module listens for the
 * ``studio-project-switch`` event emitted by the frontend project-sync
 * coordinator and reloads the open file from the new project.
 *
 * Behaviour:
 *   - no file open            -> just refresh the override list
 *   - clean file              -> reload the same path from the new project
 *   - dirty file              -> confirm; reload and discard, or clear the
 *                               editor so the old buffer cannot be saved
 *   - reload failed (file not
 *     present in the new
 *     project)                -> clear the editor instead of leaving the
 *                               old project's buffer behind
 *
 * Plain ES module: no DOM/fetch at load time.  All browser access goes
 * through injected callbacks/window functions so it loads headless under
 * Node and is driven for real by tests/ltx_project_switch_node_test.js.
 */

"use strict";

const PROJECT_SWITCH_EVENT = "studio-project-switch";

function currentRel() {
  const el = document.getElementById("currentLtxPath");
  return String(el?.textContent || "").replace(/\*$/, "").trim();
}

function clearEditor(message) {
  const editor = document.getElementById("ltxEditor");
  if (editor) editor.value = "";
  const pathEl = document.getElementById("currentLtxPath");
  if (pathEl) pathEl.textContent = "";
  const badge = document.getElementById("ltxDirtyBadge");
  if (badge) badge.style.display = "none";
  // Reset the editor module's internal path/dirty state so the cleared
  // buffer cannot be saved as an override for the new project.
  if (typeof window.setLtxLoadedForTesting === "function") {
    window.setLtxLoadedForTesting("");
  }
  if (typeof window.refreshLtxDirtyUi === "function") window.refreshLtxDirtyUi();
  if (typeof window.setLtxOverrideStatus === "function") {
    window.setLtxOverrideStatus(
      message
      || "Active project changed; no LTX file open. Pick a config from the folder tree."
    );
  }
}

export function initLtxProjectSwitch(options = {}) {
  if (typeof window === "undefined") return;
  if (window.__ltxProjectSwitchBound) return;
  window.__ltxProjectSwitchBound = true;

  const isDirty = typeof options.isDirty === "function" ? options.isDirty : () => false;
  const reload = typeof options.reload === "function" ? options.reload : null;

  window.addEventListener(PROJECT_SWITCH_EVENT, async (event) => {
    const detail = (event && event.detail) || {};
    const projectId = String(detail.projectId || detail.active_project || "");
    const rel = currentRel();

    if (!rel) {
      if (typeof window.refreshLtxOverrides === "function") window.refreshLtxOverrides();
      return;
    }

    if (isDirty()) {
      const ok = typeof window.studioConfirm === "function"
        ? await window.studioConfirm({
          title: "Unsaved LTX changes from the previous project",
          message: `You have unsaved changes in ${rel} from the previous project`
            + (projectId ? ` (active project: ${projectId})` : "")
            + ".\n\nReload the file from the new project and discard those changes?\n"
            + "Cancel clears the editor so the old project's content cannot be saved.",
          confirmLabel: "Reload and discard",
          cancelLabel: "Clear editor",
        })
        : false;
      if (!ok) {
        clearEditor("Active project changed; unsaved LTX changes were discarded. No LTX file open.");
        return;
      }
    }

    if (!reload) {
      clearEditor("Active project changed; no LTX file open. Pick a config from the folder tree.");
      return;
    }

    try {
      await reload(rel);
    } catch (err) {
      clearEditor(`LTX reload failed after the project switch: ${err && err.message ? err.message : err}`);
      return;
    }

    // loadLtxFile leaves the previous buffer in place when the request
    // fails.  If the new project has no such file, clear instead of
    // leaving the old project's content attached to the new one.
    const status = String(document.getElementById("ltxSaveStatus")?.textContent || "");
    if (/LTX load failed/i.test(status)) {
      clearEditor(`LTX load failed after switching to '${projectId || "the active project"}'; no LTX file open.`);
      return;
    }
    if (typeof window.refreshLtxOverrides === "function") window.refreshLtxOverrides();
  });
}