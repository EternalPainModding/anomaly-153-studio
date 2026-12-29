/** frontend/modules/placement_group_state.js
 * Shared group-state plumbing for the placement split: read/write the
 * persisted group visibility/lock, the "selected group" target helper,
 * and the atomic postPlacementAction wrapper.  UI widget refresh lives in
 * placement_group_list.js; the individual commands live in
 * placement_group_ops.js / placement_group_clipboard.js.
 */
"use strict";

function syncPlacedGroupState(res) {
  if (res && res.group_state
      && typeof res.group_state === "object") {
    window.placedGroupState = res.group_state;
  }
}

window.syncPlacedGroupState = syncPlacedGroupState;

function placedGroupStateTarget() {
  const value = document.getElementById("selPlacedGroupFilter")?.value;
  if (!value) return null;
  return value === "__ungrouped__" ? "" : value;
}

window.placedGroupStateTarget = placedGroupStateTarget;

function refreshPlacedGroupStateControls() {
  const target = placedGroupStateTarget();
  const level = window.currentLevel || "l01_escape";
  const lbl = document.getElementById("lblPlacedGroupStateTarget");
  const chkHidden = document.getElementById("chkPlacedGroupHidden");
  const chkLocked = document.getElementById("chkPlacedGroupLocked");
  if (!lbl || !chkHidden || !chkLocked) return;
  if (target === null) {
    lbl.textContent = "Pick a group in the group filter above to hide or lock it. Hidden/locked objects still export.";
    chkHidden.disabled = true;
    chkLocked.disabled = true;
    chkHidden.checked = false;
    chkLocked.checked = false;
    return;
  }
  const entry = window.placedGroupEntryUI(level, target);
  const count = (window.placedStudioObjects || [])
    .filter((o) => (o.group || "") === target).length;
  lbl.textContent = `Group '${target || "(ungrouped)"}' on ${level} (${count} object(s)): `
    + `${entry.visible ? "visible" : "hidden"} in 3D, `
    + `${entry.locked ? "locked" : "unlocked"}. Editor only — still exported.`;
  chkHidden.disabled = false;
  chkLocked.disabled = false;
  chkHidden.checked = !entry.visible;
  chkLocked.checked = entry.locked;
}

window.refreshPlacedGroupStateControls = refreshPlacedGroupStateControls;

async function setPlacedGroupState(patch) {
  const target = placedGroupStateTarget();
  if (target === null) {
    window.showStudioToast?.(
      "Group visibility/lock: pick a group in the group filter first.", true);
    refreshPlacedGroupStateControls();
    return { ok: false };
  }
  const level = window.currentLevel || "l01_escape";
  const res = await window.postPlacementAction({
    op: "group_state", level, group: target, ...patch,
  });
  if (res && res.ok) {
    syncPlacedGroupState(res);
    if (res.changed) {
      window.recordPlacedObjectHistory?.(
        `Group '${target || "(ungrouped)"}' on ${level}: `
        + `${res.entry.visible ? "visible" : "hidden"}, `
        + `${res.entry.locked ? "locked" : "unlocked"}`);
    }
    window.renderPlaced3DObjectsOnMap();
    window.showStudioToast?.(
      `Group '${target || "(ungrouped)"}' (${res.member_count} object(s)): `
      + `${res.entry.visible ? "visible" : "hidden"} in 3D, `
      + `${res.entry.locked ? "locked" : "unlocked"} — editor only, still exported.`,
      false);
  } else {
    window.renderPlaced3DObjectsOnMap();
    window.showStudioToast?.(
      `Group state failed: ${window.studioBackendError ? window.studioBackendError(res) : "backend error"}`,
      true);
  }
  return res;
}
window.setPlacedGroupState = setPlacedGroupState;

// Paket AH: per-object hide/solo/show-all.  The backend op is
// atomic and editor-only (hidden objects still export); the
// viewport only changes after the backend confirms, so a
// refusal never leaves the 3D view lying about the state.
async function setPlacedObjectVisibility(mode) {
  const ids = window.effectiveSelectedPlacedIds();
  if (mode !== "show_all" && !ids.length) {
    window.showStudioToast?.(
      `${mode === "solo" ? "Solo" : "Hide"} Selected: select placed object(s) first (Ctrl/Cmd+click for multi-select).`, true);
    return { ok: false };
  }
  const level = window.currentLevel || "l01_escape";
  const res = await window.postPlacementAction({
        op: "object_visibility", mode, level,
        ...(mode === "show_all" ? {} : { ids }),
      });
  if (res && res.ok) {
    if (Array.isArray(res.objects)) {
      window.placedStudioObjects = res.objects;
    }
    syncPlacedGroupState(res);
    if (res.changed) {
      window.recordPlacedObjectHistory?.(
        `Object visibility (${mode}) on ${level}: `
        + `${res.changed_count} changed, `
        + `${res.hidden_count} hidden in 3D`);
    }
    window.renderPlaced3DObjectsOnMap();
    window.showStudioToast?.(
      res.changed
        ? `Visibility (${mode}): ${res.changed_count} object(s) changed, ${res.hidden_count} hidden in 3D on ${level} — editor only, still exported.`
        : `Visibility (${mode}): nothing changed (${res.hidden_count} hidden in 3D on ${level}).`,
      false);
  } else {
    window.renderPlaced3DObjectsOnMap();
    window.showStudioToast?.(
      `Visibility failed: ${window.studioBackendError ? window.studioBackendError(res) : "backend error"}`,
      true);
  }
  return res;
}
window.setPlacedObjectVisibility = setPlacedObjectVisibility;

export {
  syncPlacedGroupState,
  placedGroupStateTarget,
  refreshPlacedGroupStateControls,
  setPlacedGroupState,
  setPlacedObjectVisibility,
};
