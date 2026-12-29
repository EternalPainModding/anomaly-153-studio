/** frontend/modules/placement_group_ops.js
 * Atomic placement commands: assign/move/rotate/align/distribute/duplicate/
 * array for multi-selections.  Each one validates its input locally, posts a
 * single backend op, syncs the persisted group state, refreshes the viewport
 * and reports an honest toast (including backend refusals).  shared helpers
 * live in placement_group_state.js.
 */
"use strict";

import {
  syncPlacedGroupState,
  placedGroupStateTarget,
} from "./placement_group_state.js";

async function setSelectedPlacedGroup() {
  // Paket N: applies to the whole multi-selection, atomically
  // (backend group_assign validates every id first; one locked
  // or missing object refuses the whole assignment).
  const ids = window.effectiveSelectedPlacedIds();
  const group = (document.getElementById("inpPlacedGroup")?.value || "")
    .trim().slice(0, 64);
  if (!ids.length) {
    window.showStudioToast?.(
      "Set Group: select placed object(s) first (Ctrl/Cmd+click for multi-select; new placements use the group field too).", true);
    return { ok: false };
  }
  const level = window.currentLevel || "l01_escape";
  const prevById = {};
  (window.placedStudioObjects || []).forEach((o) => {
    if (ids.includes(o.id)) {
      prevById[o.id] = o.group || "";
      o.group = group;
    }
  });
  window.renderPlaced3DObjectsOnMap();
  const res = await window.postPlacementAction({ op: "group_assign", ids, level, group });
  if (res && res.ok) {
    window.placedStudioObjects = res.objects
      || window.placedStudioObjects;
    syncPlacedGroupState(res);
    if (res.changed) {
      window.recordPlacedObjectHistory?.(
        `Assign ${res.changed_count} placed object(s) to group '${group || "(ungrouped)"}'`);
    }
    window.renderPlaced3DObjectsOnMap();
    const destHidden = !window.placedGroupEntryUI(level, group).visible;
    window.showStudioToast?.(
      (group
        ? `${res.changed_count} object(s) assigned to group '${group}'`
        : `${res.changed_count} object(s) ungrouped`)
      + (destHidden
        ? " — note: that group is hidden in 3D (still in the list and exports)."
        : ""),
      false);
  } else {
    (window.placedStudioObjects || []).forEach((o) => {
      if (o.id in prevById) o.group = prevById[o.id];
    });
    window.renderPlaced3DObjectsOnMap();
    window.showStudioToast?.(
      `Set group failed: ${window.studioBackendError ? window.studioBackendError(res) : "backend error"}`,
      true);
  }
  return res;
}
window.setSelectedPlacedGroup = setSelectedPlacedGroup;

async function placedGroupOp(op, extra) {
  const level = window.currentLevel || "l01_escape";
  return window.postPlacementAction({ op, level, ...extra });
}

async function rotateSelectedPlacedGroup() {
  // Paket Z: atomic pivot rotation around the selection centre
  // (backend group_rotate; height unchanged, each yaw turns by
  // the same angle, one undo step, locked groups refuse).  No
  // optimistic local rotation: on refusal the viewport shows
  // the unrotated truth.
  const ids = window.effectiveSelectedPlacedIds();
  if (!ids.length) {
    window.showStudioToast?.(
      "Rotate Selected: select placed object(s) first (Ctrl/Cmd+click for multi-select).", true);
    return { ok: false };
  }
  const raw = (document.getElementById("inpPlacedRotateDeg")?.value || "").trim();
  const angle = raw ? Number(raw) : NaN;
  if (!Number.isFinite(angle)) {
    window.showStudioToast?.(
      "Rotate Selected: angle must be a number (degrees, empty is not 0).", true);
    return { ok: false };
  }
  if (((angle % 360) + 360) % 360 === 0) {
    window.showStudioToast?.(
      "Rotate Selected: angle is a full turn — nothing to rotate.", true);
    return { ok: false };
  }
  const res = await placedGroupOp("group_rotate",
    { ids, angle_deg: angle });
  if (res && res.ok) {
    window.placedStudioObjects = res.objects
      || window.placedStudioObjects;
    syncPlacedGroupState(res);
    if (res.changed) {
      window.recordPlacedObjectHistory?.(
        `Rotate ${res.changed_count} placed object(s) by ${res.angle_deg} degrees around selection centre (${res.pivot?.x}, ${res.pivot?.z})`);
    }
    window.renderPlaced3DObjectsOnMap();
    window.showStudioToast?.(
      res.changed
        ? `Rotated ${res.changed_count} object(s) by ${res.angle_deg}° around selection centre (${res.pivot?.x}, ${res.pivot?.z})`
          + (res.ai_rebound !== undefined
            ? ` — AI ids rebound for ${res.ai_rebound}.` : ".")
        : "Rotate Selected: nothing changed (angle too small to move any object).",
      false);
  } else {
    window.renderPlaced3DObjectsOnMap();
    window.showStudioToast?.(
      `Rotate selected failed: ${window.studioBackendError ? window.studioBackendError(res) : "backend error"}`,
      true);
  }
  return res;
}
window.rotateSelectedPlacedGroup = rotateSelectedPlacedGroup;

async function moveSelectedPlacedGroup() {
  // Paket X: atomic multi-move by delta.  The backend validates
  // every id (exists, same level, not locked) before mutating;
  // the whole move is one undo step.  No optimistic local move:
  // on refusal the viewport must show the unmoved truth.
  const ids = window.effectiveSelectedPlacedIds();
  if (!ids.length) {
    window.showStudioToast?.(
      "Move Selected: select placed object(s) first (Ctrl/Cmd+click for multi-select).", true);
    return { ok: false };
  }
  const [dx, dy, dz] = window.placedDeltaValues();
  if (![dx, dy, dz].every(Number.isFinite)) {
    window.showStudioToast?.(
      "Move Selected: ΔX/ΔY/ΔZ must be numbers (metres, empty is not 0).", true);
    return { ok: false };
  }
  if (!dx && !dy && !dz) {
    window.showStudioToast?.(
      "Move Selected: delta is 0/0/0 — nothing to move.", true);
    return { ok: false };
  }
  const level = window.currentLevel || "l01_escape";
  const res = await window.postPlacementAction({ op: "group_move", ids, level, dx, dy, dz });
  if (res && res.ok) {
    window.placedStudioObjects = res.objects
      || window.placedStudioObjects;
    syncPlacedGroupState(res);
    if (res.changed) {
      window.recordPlacedObjectHistory?.(
        `Move ${res.changed_count} placed object(s) by (${dx}, ${dy}, ${dz})`);
    }
    window.renderPlaced3DObjectsOnMap();
    window.showStudioToast?.(
      `Moved ${res.changed_count} object(s) by (${dx}, ${dy}, ${dz})`
      + (res.ai_rebound !== undefined
        ? ` — AI ids rebound for ${res.ai_rebound}.` : "."),
      false);
  } else {
    window.renderPlaced3DObjectsOnMap();
    window.showStudioToast?.(
      `Move selected failed: ${window.studioBackendError ? window.studioBackendError(res) : "backend error"}`,
      true);
  }
  return res;
}
window.moveSelectedPlacedGroup = moveSelectedPlacedGroup;

// Paket AC: align/distribute along one axis (backend
// group_align/group_distribute; object origin, atomic, one
// undo step, locked groups refuse).  No optimistic local
// move: on refusal the viewport shows the unmoved truth.
async function alignDistributePlacedGroup(op) {
  const ids = window.effectiveSelectedPlacedIds();
  const isAlign = op === "group_align";
  const label = isAlign ? "Align Selected" : "Distribute Selected";
  const need = isAlign ? 2 : 3;
  if (ids.length < need) {
    window.showStudioToast?.(
      `${label}: select at least ${need} placed objects first (Ctrl/Cmd+click for multi-select).`, true);
    return { ok: false };
  }
  const axis = document.getElementById("selPlacedAlignAxis")?.value || "x";
  const mode = document.getElementById("selPlacedAlignMode")?.value || "mean";
  const res = await placedGroupOp(op,
    isAlign ? { ids, axis, mode } : { ids, axis });
  if (res && res.ok) {
    window.placedStudioObjects = res.objects
      || window.placedStudioObjects;
    syncPlacedGroupState(res);
    if (res.changed) {
      window.recordPlacedObjectHistory?.(
        isAlign
          ? `Align ${res.selected_count} placed object(s) to ${axis.toUpperCase()}=${res.target} (${mode})`
          : `Distribute ${res.selected_count} placed object(s) evenly along ${axis.toUpperCase()}`);
    }
    window.renderPlaced3DObjectsOnMap();
    window.showStudioToast?.(
      res.changed
        ? (isAlign
          ? `Aligned ${res.changed_count} of ${res.selected_count} object(s) to ${axis.toUpperCase()}=${res.target} (${mode}, object origin)`
          : `Distributed ${res.changed_count} of ${res.selected_count} object(s) evenly along ${axis.toUpperCase()} (step ${res.step}m, endpoints stayed)`)
          + (res.ai_rebound !== undefined
            ? ` — AI ids rebound for ${res.ai_rebound}.` : ".")
        : `${label}: nothing changed (already ${isAlign ? "aligned" : "evenly distributed"} along ${axis.toUpperCase()}).`,
      false);
  } else {
    window.renderPlaced3DObjectsOnMap();
    window.showStudioToast?.(
      `${label} failed: ${window.studioBackendError ? window.studioBackendError(res) : "backend error"}`,
      true);
  }
  return res;
}

window.alignSelectedPlacedGroup = alignSelectedPlacedGroup;
function alignSelectedPlacedGroup() {
  return alignDistributePlacedGroup("group_align");
}

window.distributeSelectedPlacedGroup = distributeSelectedPlacedGroup;
function distributeSelectedPlacedGroup() {
  return alignDistributePlacedGroup("group_distribute");
}

async function duplicateSelectedPlacedGroup() {
  // Paket Y: atomic multi-duplicate; the Move Δ fields are the
  // copy offset (0/0/0 copies in place, copies become the
  // selection so Move Selected can shift them).  No optimistic
  // local copies: on refusal nothing appears.
  const ids = window.effectiveSelectedPlacedIds();
  if (!ids.length) {
    window.showStudioToast?.(
      "Duplicate Selected: select placed object(s) first (Ctrl/Cmd+click for multi-select).", true);
    return { ok: false };
  }
  const [dx, dy, dz] = window.placedDeltaValues();
  if (![dx, dy, dz].every(Number.isFinite)) {
    window.showStudioToast?.(
      "Duplicate Selected: ΔX/ΔY/ΔZ (copy offset) must be numbers (metres, empty is not 0).", true);
    return { ok: false };
  }
  const res = await placedGroupOp("group_duplicate",
    { ids, dx, dy, dz });
  if (res && res.ok) {
    window.placedStudioObjects = res.objects
      || window.placedStudioObjects;
    syncPlacedGroupState(res);
    window.selectedStudioObjectIds = res.duplicated_ids || [];
    window.selectedStudioObjectId =
      window.selectedStudioObjectIds[0] || null;
    window.recordPlacedObjectHistory?.(
      `Duplicate ${res.changed_count} placed object(s) by (${dx}, ${dy}, ${dz})`);
    window.renderPlaced3DObjectsOnMap();
    window.showStudioToast?.(
      `Duplicated ${res.changed_count} object(s) by (${dx}, ${dy}, ${dz}) — copies are now selected`
      + (res.ai_rebound !== undefined
        ? `; AI ids rebound for ${res.ai_rebound} copy/copies` : "")
      + (res.story_ids_cleared
        ? `; story_id cleared on ${res.story_ids_cleared} copy/copies (must stay unique).`
        : "."),
      false);
  } else {
    window.renderPlaced3DObjectsOnMap();
    window.showStudioToast?.(
      `Duplicate selected failed: ${window.studioBackendError ? window.studioBackendError(res) : "backend error"}`,
      true);
  }
  return res;
}
window.duplicateSelectedPlacedGroup = duplicateSelectedPlacedGroup;

async function arraySelectedPlacedGroup() {
  // Paket AD: atomic array -- N additional copies of every
  // selected object, each one Move Δ step further along
  // (backend group_array; one undo step, locked groups
  // refuse, story_id cleared, AI ids rebound per copy).
  // No optimistic local copies: on refusal nothing appears.
  const ids = window.effectiveSelectedPlacedIds();
  if (!ids.length) {
    window.showStudioToast?.(
      "Array Selected: select placed object(s) first (Ctrl/Cmd+click for multi-select).", true);
    return { ok: false };
  }
  const rawCount = (document.getElementById("inpPlacedArrayCount")?.value || "").trim();
  const count = /^\d+$/.test(rawCount) ? Number(rawCount) : NaN;
  if (!Number.isInteger(count) || count < 1 || count > 100) {
    window.showStudioToast?.(
      "Array Selected: copies must be a whole number between 1 and 100 (additional copies per selected object).", true);
    return { ok: false };
  }
  const [dx, dy, dz] = window.placedDeltaValues();
  if (![dx, dy, dz].every(Number.isFinite)) {
    window.showStudioToast?.(
      "Array Selected: ΔX/ΔY/ΔZ (array step) must be numbers (metres, empty is not 0).", true);
    return { ok: false };
  }
  if (!dx && !dy && !dz) {
    window.showStudioToast?.(
      "Array Selected: step is 0/0/0 — copies would stack on the originals. Set a Move Δ step first.", true);
    return { ok: false };
  }
  const res = await placedGroupOp("group_array",
    { ids, count, dx, dy, dz });
  if (res && res.ok) {
    window.placedStudioObjects = res.objects
      || window.placedStudioObjects;
    syncPlacedGroupState(res);
    window.selectedStudioObjectIds = res.array_ids
      || res.duplicated_ids || [];
    window.selectedStudioObjectId =
      window.selectedStudioObjectIds[0] || null;
    window.recordPlacedObjectHistory?.(
      `Array ${ids.length} placed object(s) x${count} step (${dx}, ${dy}, ${dz})`);
    window.renderPlaced3DObjectsOnMap();
    window.showStudioToast?.(
      `Arrayed ${ids.length} object(s): ${res.changed_count} copies (${count} step(s) of ${dx}, ${dy}, ${dz}) — copies are now selected`
      + (res.ai_rebound !== undefined
        ? `; AI ids rebound for ${res.ai_rebound} copy/copies` : "")
      + (res.story_ids_cleared
        ? `; story_id cleared on ${res.story_ids_cleared} copy/copies (must stay unique).`
        : "."),
      false);
  } else {
    window.renderPlaced3DObjectsOnMap();
    window.showStudioToast?.(
      `Array selected failed: ${window.studioBackendError ? window.studioBackendError(res) : "backend error"}`,
      true);
  }
  return res;
}
window.arraySelectedPlacedGroup = arraySelectedPlacedGroup;

export {
  setSelectedPlacedGroup,
  placedGroupOp,
  rotateSelectedPlacedGroup,
  moveSelectedPlacedGroup,
  alignDistributePlacedGroup,
  alignSelectedPlacedGroup,
  distributeSelectedPlacedGroup,
  duplicateSelectedPlacedGroup,
  arraySelectedPlacedGroup,
};
