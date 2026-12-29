/** frontend/modules/placement_group_clipboard.js
 * Copy/paste/select-all/delete for placed objects.  The clipboard is a
 * snapshot (window.studioPlacedClipboard) that survives a level switch and,
 * when storage allows, a browser restart.  Backend ops validate every entry,
 * clear story_id, never read clipboard AI ids and rebind LVID/GVID at the
 * paste position; AI ids missing from level.ai are reported honestly.
 */
"use strict";

import {
  syncPlacedGroupState,
} from "./placement_group_state.js";
import { placedGroupOp } from "./placement_group_ops.js";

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

export {
  copySelectedPlacedGroup,
  pastePlacedClipboard,
  selectAllPlacedObjects,
  deleteSelectedPlacedGroup,
};
