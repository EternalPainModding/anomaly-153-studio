/** frontend/modules/placement_state.js (M2.3 placement split)
 * Shared placed-object state helpers and the persistent clipboard.
 * Reads/writes the `window.*` globals owned by the placement shell so every
 * consumer (map_viewport, quest_graph, studio_pro_tabs, ...) keeps seeing a
 * single source of truth. No module-private duplicate of the placement list.
 */
"use strict";

const PLACED_CLIPBOARD_STORAGE_KEY = "anomaly_studio_placed_clipboard_v1";

function validatedStoredClipboard(raw) {
  let data;
  try { data = JSON.parse(raw || "null"); } catch (e) { return null; }
  if (!data || typeof data !== "object" || Array.isArray(data)) return null;
  if (typeof data.source_level !== "string" || data.source_level.length > 128) return null;
  if (!Array.isArray(data.objects) || !data.objects.length || data.objects.length > 1000) return null;
  const caps = { name: 256, section: 128, mesh: 512, category: 64, group: 64 };
  const objects = [];
  for (const o of data.objects) {
    if (!o || typeof o !== "object" || Array.isArray(o)) return null;
    const entry = { story_id: "" };
    for (const [key, cap] of Object.entries(caps)) {
      const val = o[key] ?? (key === "category" ? "npc" : "");
      if (typeof val !== "string" || val.length > cap) return null;
      entry[key] = val;
    }
    if (!entry.section.trim()) return null;
    for (const key of ["x", "y", "z", "rot_y", "scale"]) {
      const val = o[key] ?? (key === "scale" ? 1 : 0);
      if (typeof val !== "number" || !Number.isFinite(val)) return null;
      entry[key] = val;
    }
    if (entry.scale < 0.05 || entry.scale > 20) return null;
    objects.push(entry);
  }
  return { source_level: data.source_level, objects };
}

// Restore the clipboard from this-browser-only localStorage (same as the
// original monolith top-level code).
window.studioPlacedClipboard = null;
try {
  window.studioPlacedClipboard = validatedStoredClipboard(localStorage.getItem(PLACED_CLIPBOARD_STORAGE_KEY));
} catch (e) { window.studioPlacedClipboard = null; }
window.studioPlacedClipboardRestored = Boolean(window.studioPlacedClipboard);

function effectiveSelectedPlacedIds() {
  const existing = new Set((window.placedStudioObjects || []).map((o) => o.id));
  const ids = (window.selectedStudioObjectIds || []).filter((id) => existing.has(id));
  if (window.selectedStudioObjectId
      && existing.has(window.selectedStudioObjectId)
      && !ids.includes(window.selectedStudioObjectId)) {
    ids.push(window.selectedStudioObjectId);
  }
  return ids;
}

function placedFilterState() {
  return {
    query: document.getElementById("inpPlacedSearch")?.value || "",
    group: document.getElementById("selPlacedGroupFilter")?.value || "",
    hideNonMatching: Boolean(document.getElementById("chkPlacedHideFiltered")?.checked),
  };
}

function filteredPlacedObjects() {
  const { query, group } = placedFilterState();
  const wire = window.StudioQuestWire;
  return wire
    ? wire.filterPlacedObjects(window.placedStudioObjects || [], query, group)
    : (window.placedStudioObjects || []);
}

function placedGroupEntryUI(level, group) {
  const wire = window.StudioQuestWire;
  return wire
    ? wire.placedGroupEntry(window.placedGroupState || {}, level || "", group || "")
    : { visible: true, locked: false };
}

function isPlacedLockedUI(obj) {
  const wire = window.StudioQuestWire;
  return Boolean(obj && wire && wire.isPlacedObjectLocked(obj, window.placedGroupState || {}));
}

function groupStateSuffix(level, group) {
  const entry = placedGroupEntryUI(level, group);
  return `${entry.visible ? "" : " [hidden]"}${entry.locked ? " [locked]" : ""}`;
}

function mergePlacedObjects(objects, object) {
  const list = Array.isArray(objects) ? objects.slice() : [];
  if (object && object.id && !list.some((o) => o.id === object.id)) {
    list.push(object);
  }
  return list;
}

function placedDeltaValues() {
  const num = (id) => {
    const raw = (document.getElementById(id)?.value || "").trim();
    if (!raw) return NaN;
    const v = Number(raw);
    return Number.isFinite(v) ? v : NaN;
  };
  return [num("inpPlacedMoveDx"), num("inpPlacedMoveDy"), num("inpPlacedMoveDz")];
}

function guardSingleUnlockedSelection(action) {
  const ids = effectiveSelectedPlacedIds();
  if (ids.length > 1) {
    window.showStudioToast?.(
      `${action}: ${ids.length} objects are selected — ` +
      "multi-select applies to Set Group and Move/Rotate/Align/Distribute/Duplicate/Array/Copy/Hide/Solo/Delete Selected. " +
      "Select a single object first (click without Ctrl/Shift).", true);
    return false;
  }
  const obj = (window.placedStudioObjects || []).find((o) => o.id === window.selectedStudioObjectId);
  if (obj && isPlacedLockedUI(obj)) {
    window.showStudioToast?.(
      `${action}: group '${obj.group || "(ungrouped)"}' is ` +
      "locked in the editor. Unlock it first (group filter -> Lock group). Locked objects still export.", true);
    return false;
  }
  return true;
}

window.effectiveSelectedPlacedIds = effectiveSelectedPlacedIds;
window.placedFilterState = placedFilterState;
window.filteredPlacedObjects = filteredPlacedObjects;
window.placedGroupEntryUI = placedGroupEntryUI;
window.isPlacedLockedUI = isPlacedLockedUI;
window.groupStateSuffix = groupStateSuffix;
window.mergePlacedObjects = mergePlacedObjects;
window.placedDeltaValues = placedDeltaValues;
window.guardSingleUnlockedSelection = guardSingleUnlockedSelection;

export {
  PLACED_CLIPBOARD_STORAGE_KEY,
  validatedStoredClipboard,
  effectiveSelectedPlacedIds,
  placedFilterState,
  filteredPlacedObjects,
  placedGroupEntryUI,
  isPlacedLockedUI,
  groupStateSuffix,
  mergePlacedObjects,
  placedDeltaValues,
  guardSingleUnlockedSelection,
};
