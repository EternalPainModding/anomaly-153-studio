/* =========================================================================
   ANOMALY STUDIO - PLACED-OBJECT SEARCH / GROUPS (3D editor, Paket I/N)
   -------------------------------------------------------------------------
   Outliner search (multi-token AND over name/id/section/category/group/
   mesh/story_id/level), group listing, persisted editor group state
   ({level: {group: {visible, locked}}}), per-object hide/lock, the
   viewport visibility filter, and quest-node binding by reference id.

   Standalone (no imports); the thin shell
   frontend/studio_quest_wire.js re-exports this surface.
   ========================================================================= */

function placedObjectHaystack(o) {
  return [o && o.name, o && o.id, o && o.section, o && o.category,
          o && o.group, o && o.mesh, o && o.story_id, o && o.level]
    .map((v) => String(v || "").toLowerCase()).join(" ");
}

// Multi-token AND search over name/id/section/type(category)/
// group/mesh/story_id/level; groupFilter "" = all groups,
// "__ungrouped__" = objects without a group.
// Paket N / M3.2 outliner: Ctrl/Cmd+click toggles; Shift+click
// selects a contiguous range in the visible list (anchor = last
// plain click). Returns { ids, primary, anchor }.
function placedListSelectionClick(opts) {
  const visibleIds = (opts && opts.visibleIds || [])
    .map((id) => String(id)).filter(Boolean);
  const currentIds = (opts && opts.currentIds || [])
    .map((id) => String(id)).filter(Boolean);
  const clickedId = String((opts && opts.clickedId) || "");
  if (!clickedId) {
    return { ids: [], primary: null, anchor: opts && opts.anchorId || null };
  }
  const shiftKey = Boolean(opts && opts.shiftKey);
  const ctrlOrMeta = Boolean(opts && opts.ctrlOrMeta);
  let anchor = opts && opts.anchorId != null
    ? String(opts.anchorId) : null;
  let ids = currentIds.slice();

  const rangeSelect = () => {
    const a = anchor && visibleIds.includes(anchor) ? anchor : clickedId;
    const i0 = visibleIds.indexOf(a);
    const i1 = visibleIds.indexOf(clickedId);
    if (i0 < 0 || i1 < 0) return [clickedId];
    const lo = Math.min(i0, i1);
    const hi = Math.max(i0, i1);
    return visibleIds.slice(lo, hi + 1);
  };

  if (shiftKey) {
    const range = rangeSelect();
    ids = ctrlOrMeta
      ? [...new Set([...ids, ...range])]
      : range.slice();
  } else if (ctrlOrMeta) {
    if (ids.includes(clickedId)) {
      ids = ids.filter((id) => id !== clickedId);
    } else {
      ids.push(clickedId);
    }
    anchor = clickedId;
  } else {
    ids = [clickedId];
    anchor = clickedId;
  }

  const added = ids.filter((id) => !currentIds.includes(id));
  const primary = added.length
    ? added[added.length - 1]
    : (ids.includes(clickedId) ? clickedId : (ids[0] || null));
  return { ids, primary, anchor };
}

function filterPlacedObjects(objects, query, groupFilter) {
  const tokens = String(query || "").toLowerCase()
    .split(/\s+/).filter(Boolean);
  return (objects || []).filter((o) => {
    if (!o) return false;
    if (groupFilter === "__ungrouped__" && o.group) return false;
    if (groupFilter && groupFilter !== "__ungrouped__" &&
        (o.group || "") !== groupFilter) return false;
    if (!tokens.length) return true;
    const hay = placedObjectHaystack(o);
    return tokens.every((t) => hay.includes(t));
  });
}

function placedGroups(objects) {
  const counts = {};
  for (const o of objects || []) {
    const g = (o && o.group) || "";
    counts[g] = (counts[g] || 0) + 1;
  }
  return Object.keys(counts).sort()
    .map((name) => ({ name, count: counts[name] }));
}

/* Paket N: persisted editor group state
 * {level: {group: {visible, locked}}} (only non-default entries
 * are stored).  Editor-only: hidden/locked objects still export;
 * locked is enforced by the backend placement ops. */
function placedGroupEntry(groupState, level, group) {
  const groups = groupState && typeof groupState === "object"
    ? groupState[level || ""] : null;
  const entry = groups && typeof groups === "object"
    ? groups[group || ""] : null;
  if (!entry || typeof entry !== "object") {
    return { visible: true, locked: false };
  }
  return {
    visible: entry.visible !== false,
    locked: entry.locked === true,
  };
}

function isPlacedObjectHidden(obj, groupState) {
  if (!obj) return false;
  // Paket AH: per-object hide (obj.hidden === true) on top of
  // the group hide.  Both are editor-only; the object stays
  // in the list and in exports.
  if (obj.hidden === true) return true;
  return !placedGroupEntry(
    groupState, obj.level || "", obj.group || "").visible;
}

function isPlacedObjectLocked(obj, groupState) {
  if (!obj) return false;
  return placedGroupEntry(
    groupState, obj.level || "", obj.group || "").locked;
}

// Objects shown in the 3D viewport: hidden groups and
// per-object-hidden objects are excluded (they stay in the
// list and in exports).
function placedObjectsShownIn3D(objects, groupState) {
  return (objects || []).filter(
    (o) => o && !isPlacedObjectHidden(o, groupState));
}

// Quest nodes bound to any of the given reference ids (placed
// object id, spawn name, story id) -- for the 3D inspector panel.
function boundQuestNodes(nodes, refIds) {
  const refs = new Set((refIds || []).filter(Boolean).map(String));
  return (nodes || []).filter((n) => n && (
    (n.bound_object_id && refs.has(String(n.bound_object_id))) ||
    (n.bound_ref && n.bound_ref.id &&
     refs.has(String(n.bound_ref.id)))));
}

export {
  placedObjectHaystack, placedListSelectionClick, filterPlacedObjects,
  placedGroups, placedGroupEntry, isPlacedObjectHidden,
  isPlacedObjectLocked, placedObjectsShownIn3D, boundQuestNodes,
};
