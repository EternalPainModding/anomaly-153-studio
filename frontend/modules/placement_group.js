/** frontend/modules/placement_group.js (M2.3 placement split)
 * Placed-object group operations: assign/move/rotate/align/distribute/
 * duplicate/array/copy/paste/select-all/delete, plus group visibility/lock
 * and the placed list/outliner refresh. All backend access via
 * `window.postPlacementAction`; all UI via `window.*` globals.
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

// Paket AE: copy/paste placed objects.  The clipboard is a
// snapshot (window.studioPlacedClipboard) that survives a
// level switch, so a built base can be pasted into another
// level; the backend group_paste op validates every entry,
// clears story_id, never reads clipboard AI ids and rebinds
// LVID/GVID at the paste position (ai_ids_missing is reported
// honestly when no level.ai is mounted).
// Paket AG: the clipboard also survives a browser restart via
// localStorage (this browser only, nothing leaves the machine).
function copySelectedPlacedGroup() {
  const ids = window.effectiveSelectedPlacedIds();
  if (!ids.length) {
    window.showStudioToast?.(
      "Copy Selected: select placed object(s) first (Ctrl/Cmd+click for multi-select).", true);
    return { ok: false };
  }
  const byId = new Map((window.placedStudioObjects || [])
    .map((o) => [o.id, o]));
  const objects = ids.map((id) => byId.get(id)).filter(Boolean)
    .map((o) => ({
      name: o.name || "", section: o.section || "",
      mesh: o.mesh || "", category: o.category || "npc",
      group: o.group || "",
      x: o.x, y: o.y, z: o.z,
      rot_y: o.rot_y || 0, scale: o.scale ?? 1,
      story_id: o.story_id || "",
    }));
  window.studioPlacedClipboard = {
    source_level: window.currentLevel || "l01_escape",
    objects,
  };
  let persisted = false;
  try {
    localStorage.setItem(window.PLACED_CLIPBOARD_STORAGE_KEY, JSON.stringify({
      source_level: window.studioPlacedClipboard.source_level,
      objects: objects.map((o) => ({ ...o, story_id: "" })),
    }));
    persisted = true;
  } catch (e) { persisted = false; }
  window.refreshPlacedGroupOptions();
  window.showStudioToast?.(
    `Copied ${objects.length} placed object(s) from ${window.studioPlacedClipboard.source_level} — Paste (Ctrl+V) inserts them here or on another level, offset by Move Δ. story_id/AI ids are not copied.`
    + (persisted
      ? " Clipboard is stored in this browser and survives a restart."
      : " Note: browser storage is blocked/full, so this clipboard only lives for this session."),
    !persisted);
  return { ok: true, count: objects.length };
}
window.copySelectedPlacedGroup = copySelectedPlacedGroup;

async function pastePlacedClipboard() {
  const clip = window.studioPlacedClipboard;
  if (!clip || !clip.objects.length) {
    window.showStudioToast?.(
      "Paste: clipboard is empty — Copy Selected (Ctrl+C) first.", true);
    return { ok: false };
  }
  const [dx, dy, dz] = window.placedDeltaValues();
  if (![dx, dy, dz].every(Number.isFinite)) {
    window.showStudioToast?.(
      "Paste: ΔX/ΔY/ΔZ (paste offset) must be numbers (metres, empty is not 0).", true);
    return { ok: false };
  }
  const res = await placedGroupOp("group_paste", {
    objects: clip.objects, source_level: clip.source_level,
    dx, dy, dz,
  });
  if (res && res.ok) {
    window.placedStudioObjects = res.objects
      || window.placedStudioObjects;
    syncPlacedGroupState(res);
    window.selectedStudioObjectIds = res.pasted_ids || [];
    window.selectedStudioObjectId =
      window.selectedStudioObjectIds[0] || null;
    window.recordPlacedObjectHistory?.(
      `Paste ${res.changed_count} placed object(s) on ${res.level}`
      + (res.cross_level ? ` (from ${res.source_level})` : ""));
    window.renderPlaced3DObjectsOnMap();
    window.showStudioToast?.(
      `Pasted ${res.changed_count} object(s) on ${res.level}`
      + (res.cross_level ? ` (copied from ${res.source_level})` : "")
      + ` offset by (${dx}, ${dy}, ${dz}) — pasted objects are now selected`
      + `; AI ids rebound for ${res.ai_rebound}`
      + (res.ai_ids_missing
        ? `, ${res.ai_ids_missing} without fresh AI ids (no level.ai mounted — move/snap them after mounting so the export ids match)`
        : "")
      + (res.story_ids_cleared
        ? `; story_id cleared on ${res.story_ids_cleared} (must stay unique).`
        : "."),
      Boolean(res.ai_ids_missing));
  } else {
    window.renderPlaced3DObjectsOnMap();
    window.showStudioToast?.(
      `Paste failed: ${window.studioBackendError ? window.studioBackendError(res) : "backend error"}`,
      true);
  }
  return res;
}
window.pastePlacedClipboard = pastePlacedClipboard;

function selectAllPlacedObjects() {
  // Selects what the search/group filter shows on this level;
  // the toast says filtered-vs-total so a filtered Select All
  // never silently pretends to be the whole level.
  const shown = window.filteredPlacedObjects();
  const total = (window.placedStudioObjects || []).length;
  if (!shown.length) {
    window.showStudioToast?.(
      total
        ? "Select All: no placed objects match the current search/group filter."
        : "Select All: no placed objects on this level.",
      true);
    return { ok: false };
  }
  window.selectedStudioObjectIds = shown.map((o) => o.id);
  window.selectedStudioObjectId = shown[0].id;
  window.renderPlaced3DObjectsOnMap();
  window.showStudioToast?.(
    shown.length === total
      ? `Selected all ${total} placed object(s) on this level.`
      : `Selected ${shown.length} of ${total} placed object(s) (search/group filter active — clear it to select the whole level).`,
    false);
  return { ok: true, count: shown.length, total };
}
window.selectAllPlacedObjects = selectAllPlacedObjects;

async function deleteSelectedPlacedGroup() {
  // Paket Y: atomic multi-delete, one undo step.  Confirm first
  // (names capped); backend refuses the whole delete if any
  // object sits in a locked group.
  const ids = window.effectiveSelectedPlacedIds();
  if (!ids.length) {
    window.showStudioToast?.(
      "Delete Selected: select placed object(s) first (Ctrl/Cmd+click for multi-select).", true);
    return { ok: false };
  }
  const names = (window.placedStudioObjects || [])
    .filter((o) => ids.includes(o.id))
    .map((o) => o.name || o.id);
  const shown = names.slice(0, 10).join(", ")
    + (names.length > 10 ? `, … (+${names.length - 10} more)` : "");
  const confirmed = await window.studioConfirm({
    title: `Delete ${ids.length} placed object(s)?`,
    message: `${shown}\nOne undo step (Ctrl+Z) restores them.`,
    confirmLabel: "Delete",
  });
  if (!confirmed) {
    return { ok: false, cancelled: true };
  }
  const res = await placedGroupOp("group_delete", { ids });
  if (res && res.ok) {
    window.placedStudioObjects = res.objects
      || window.placedStudioObjects;
    syncPlacedGroupState(res);
    window.selectedStudioObjectIds = [];
    window.selectedStudioObjectId = null;
    window.recordPlacedObjectHistory?.(
      `Delete ${res.changed_count} placed object(s)`);
    window.renderPlaced3DObjectsOnMap();
    window.showStudioToast?.(
      `Deleted ${res.changed_count} object(s) — Ctrl+Z undoes.`,
      false);
  } else {
    window.renderPlaced3DObjectsOnMap();
    window.showStudioToast?.(
      `Delete selected failed: ${window.studioBackendError ? window.studioBackendError(res) : "backend error"}`,
      true);
  }
  return res;
}
window.deleteSelectedPlacedGroup = deleteSelectedPlacedGroup;

// Paket I: placed-object search (name/section/type/group),
// group/layer filter, persisted group assignment, and quest
// binding from the 3D inspector. Filter logic is the pure
// StudioQuestWire module (Node-tested); group names persist on
// the object via /api/placement/action (backend `group` field).
// Paket N: multi-select assignment + persisted per-level+group
// visibility/lock (editor-only; backend enforces the lock).
function refreshPlacedGroupOptions() {
  const wire = window.StudioQuestWire;
  const groups = wire ? wire.placedGroups(window.placedStudioObjects || []) : [];
  const level = window.currentLevel || "l01_escape";
  const sel = document.getElementById("selPlacedGroupFilter");
  if (sel) {
    const cur = sel.value;
    sel.innerHTML = `<option value="">All groups (${(window.placedStudioObjects || []).length})</option>` +
      groups.map((g) => g.name
        ? `<option value="${window.escapeHtml(g.name)}">${window.escapeHtml(g.name)} (${g.count})${window.groupStateSuffix(level, g.name)}</option>`
        : `<option value="__ungrouped__">Ungrouped (${g.count})${window.groupStateSuffix(level, "")}</option>`
      ).join("");
    // Keep the active filter if it still exists.
    sel.value = [...sel.options].some((o) => o.value === cur) ? cur : "";
  }
  const dl = document.getElementById("dlPlacedGroups");
  if (dl) {
    dl.innerHTML = groups.filter((g) => g.name)
      .map((g) => `<option value="${window.escapeHtml(g.name)}">`).join("");
  }
  refreshPlacedGroupStateControls();
  const ids = window.effectiveSelectedPlacedIds();
  const lbl = document.getElementById("lblPlacedSelection");
  if (lbl) {
    lbl.textContent = ids.length === 0
      ? "No placed object selected. Ctrl/Cmd+click in the list for multi-select."
      : ids.length === 1
        ? "1 placed object selected."
        : `${ids.length} placed objects selected — Set Group, Move, Rotate, Align, Distribute, Duplicate, Array, Copy, Hide, Solo and Delete Selected apply to all; scale needs a single selection and is editor-only (spawns at scale 1 in-game).`;
  }
  // Paket AA: scale != 1 never reaches the engine spawn
  // (alife_create has position/angle only).  Say so where the
  // objects are, with the exact count, instead of letting the
  // viewport promise a size the game will not have.
  const scaleWarn = document.getElementById("lblPlacedScaleWarning");
  if (scaleWarn) {
    const activeLvl = (
      (typeof window.currentLevel === "string" && window.currentLevel)
      || ""
    ).trim();
    const scaled = (window.placedStudioObjects || []).filter((o) => {
      const objLvl = (typeof o.level === "string" && o.level.trim())
        ? o.level.trim()
        : activeLvl;
      if (activeLvl && objLvl !== activeLvl) return false;
      const sc = Number(o.scale);
      return !Number.isFinite(sc) || Math.abs(sc - 1) > 0.0005;
    });
    scaleWarn.style.display = scaled.length ? "block" : "none";
    scaleWarn.textContent = scaled.length
      ? `Warning: ${scaled.length} placed object(s) here have editor scale != 1. Scale is editor-only -- the engine spawn has no scale, so they spawn at scale 1 in-game (export warns too).`
      : "";
  }
  const btn = document.getElementById("btnSetPlacedGroup");
  if (btn) {
    btn.textContent = ids.length > 1
      ? `Set Group (${ids.length})` : "Set Group";
  }
  const moveBtn = document.getElementById("btnMovePlacedGroup");
  if (moveBtn) {
    moveBtn.textContent = ids.length > 1
      ? `Move Selected (${ids.length})` : "Move Selected";
  }
  const rotBtn = document.getElementById("btnRotatePlacedGroup");
  if (rotBtn) {
    rotBtn.textContent = ids.length > 1
      ? `Rotate Selected (${ids.length})` : "Rotate Selected";
  }
  const alignBtn = document.getElementById("btnAlignPlacedGroup");
  if (alignBtn) {
    alignBtn.textContent = ids.length > 1
      ? `Align Selected (${ids.length})` : "Align Selected";
  }
  const distBtn = document.getElementById("btnDistributePlacedGroup");
  if (distBtn) {
    distBtn.textContent = ids.length > 1
      ? `Distribute Selected (${ids.length})`
      : "Distribute Selected";
  }
  const dupBtn = document.getElementById("btnDuplicatePlacedGroup");
  if (dupBtn) {
    dupBtn.textContent = ids.length > 1
      ? `Duplicate Selected (${ids.length})` : "Duplicate Selected";
  }
  const delBtn = document.getElementById("btnDeletePlacedGroup");
  if (delBtn) {
    delBtn.textContent = ids.length > 1
      ? `Delete Selected (${ids.length})` : "Delete Selected";
  }
  const arrayBtn = document.getElementById("btnArrayPlacedGroup");
  if (arrayBtn) {
    arrayBtn.textContent = ids.length > 1
      ? `Array Selected (${ids.length})` : "Array Selected";
  }
  const copyBtn = document.getElementById("btnCopyPlacedGroup");
  if (copyBtn) {
    copyBtn.textContent = ids.length > 1
      ? `Copy Selected (${ids.length})` : "Copy Selected";
  }
  const pasteBtn = document.getElementById("btnPastePlacedGroup");
  if (pasteBtn) {
    const clip = window.studioPlacedClipboard;
    pasteBtn.textContent = clip && clip.objects.length
      ? `Paste (${clip.objects.length})` : "Paste";
  }
  // Paket AH: hide/solo counts + honest hidden total, so a
  // hidden object is never just "gone" without a trace.
  const hideBtn = document.getElementById("btnHidePlacedGroup");
  if (hideBtn) {
    hideBtn.textContent = ids.length > 1
      ? `Hide Selected (${ids.length})` : "Hide Selected";
  }
  const soloBtn = document.getElementById("btnSoloPlacedGroup");
  if (soloBtn) {
    soloBtn.textContent = ids.length > 1
      ? `Solo Selected (${ids.length})` : "Solo Selected";
  }
  const hiddenLbl = document.getElementById("lblPlacedHiddenCount");
  if (hiddenLbl) {
    const hiddenCount = (window.placedStudioObjects || [])
      .filter((o) => o.hidden === true).length;
    hiddenLbl.style.display = hiddenCount ? "block" : "none";
    hiddenLbl.textContent = hiddenCount
      ? `${hiddenCount} placed object(s) hidden in 3D on this level (marked [hidden] in the list, still exported). Show All brings them back.`
      : "";
  }
}

window.refreshPlacedGroupOptions = refreshPlacedGroupOptions;

export {
  syncPlacedGroupState,
  placedGroupStateTarget,
  refreshPlacedGroupStateControls,
  setPlacedGroupState,
  setPlacedObjectVisibility,
  setSelectedPlacedGroup,
  moveSelectedPlacedGroup,
  rotateSelectedPlacedGroup,
  alignSelectedPlacedGroup,
  distributeSelectedPlacedGroup,
  duplicateSelectedPlacedGroup,
  arraySelectedPlacedGroup,
  copySelectedPlacedGroup,
  pastePlacedClipboard,
  selectAllPlacedObjects,
  deleteSelectedPlacedGroup,
  refreshPlacedGroupOptions,
};
