/** frontend/modules/placement_group_list.js
 * Outliner/list refresh: group options, selection labels, per-button counts,
 * the editor-only scale warning and the honest hidden-object total.  Pure
 * DOM + window helpers, no backend calls.
 */
"use strict";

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

export { refreshPlacedGroupOptions };
