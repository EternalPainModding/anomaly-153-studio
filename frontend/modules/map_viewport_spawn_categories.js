/**
 * frontend/modules/map_viewport_spawn_categories.js  (M2.3 slice 26)
 *
 * Spawn entity-category classification and World-tab marker visibility
 * toggles for the 3D map viewport. Pure spawnCategory() is headless-safe;
 * DOM hooks install via installMarkerCategoryGlobals() from map_viewport.js.
 */
"use strict";

export function spawnCategory(sp) {
  const sec = (sp.section_name || sp.section || '').toLowerCase();
  const name = (sp.entity_name || sp.name || '').toLowerCase();
  const vis = (sp.visual || '').toLowerCase();
  if (sp.level_changer || sec.includes('level_changer')) return ['transitions', 'Transitions'];
  if (sec.includes('smart_terrain') || name.includes('smart_terrain')) return ['smart', 'Smart Terrains'];
  if (sec.includes('anomal') || sec.includes('zone_') || name.includes('anomal_zone')) return ['anomalies', 'Anomaly Zones'];
  if (sec.includes('space_restrictor') || sec.includes('smart_cover') || sec.includes('camp_zone') || sec.includes('graph_point')) return ['logic', 'Logic / Restrictors'];
  if (/stalker|bandit|military|monolith|ecolog|duty|freedom|mercenary|actor|npc|trader|mechanic/.test(sec + ' ' + vis)) return ['npcs', 'NPCs'];
  if (/boar|flesh|dog|pseudodog|bloodsucker|snork|chimera|burer|controller|poltergeist|zombie|mutant|rat|cat|tushkano|izlom|gigant|psysucker/.test(sec + ' ' + vis)) return ['mutants', 'Mutants'];
  if (vis.includes('dynamics/') || /wpn_|ammo|medkit|bandage|food|drink|device|detector|artefact|artifact|box|inventory|item/.test(sec)) return ['items', 'Items & Props'];
  if (vis) return ['props', 'Props & Objects'];
  return ['other', 'Other'];
}

// Entity-category visibility for 3D spawn markers / meshes in the World tab.
// Default: every entity category's 3D markers are visible. Toggled from the
// World left sidebar (Marker Categories). Keys match spawnCategory() keys.
export const MARKER_CATEGORY_KEYS = [
  'transitions', 'smart', 'anomalies', 'logic', 'npcs', 'mutants',
  'items', 'props', 'other',
];

const markerCategoryVisibility = Object.fromEntries(
  MARKER_CATEGORY_KEYS.map((key) => [key, true])
);

export function markerCategoryKey(sp) {
  const cat = spawnCategory(sp);
  return (cat && cat[0]) || 'other';
}

export function isMarkerCategoryVisible(sp) {
  return markerCategoryVisibility[markerCategoryKey(sp)] !== false;
}

export function getMarkerCategoryVisibility() {
  return { ...markerCategoryVisibility };
}

export function toggleMarkerCategory(key, onChanged) {
  if (!(key in markerCategoryVisibility)) return;
  markerCategoryVisibility[key] = !markerCategoryVisibility[key];
  if (typeof onChanged === 'function') {
    try { onChanged(); } catch (_e) { /* viewport not ready yet */ }
  }
}

export function refreshMarkerCategoryChips() {
  const vis = getMarkerCategoryVisibility();
  MARKER_CATEGORY_KEYS.forEach((key) => {
    const el = document.getElementById('chkMarker-' + key);
    if (el) el.checked = vis[key] !== false;
  });
}

export function toggleMarkerCategoryMenu() {
  const panel = document.getElementById('markerCategory');
  if (!panel) return;
  const hidden = panel.style.display === 'none';
  panel.style.display = hidden ? '' : 'none';
  if (!hidden) refreshMarkerCategoryChips();
}

/**
 * Wire World-tab marker category UI on window (onclick handlers in index.html).
 * @param {() => void} onChanged rebuild markers + highlight when visibility flips
 */
export function installMarkerCategoryGlobals(onChanged) {
  if (typeof window === 'undefined') return;
  window.toggleMarkerCategory = function (key) {
    toggleMarkerCategory(key, onChanged);
  };
  window.getMarkerCategoryVisibility = getMarkerCategoryVisibility;
  window.refreshMarkerCategoryChips = refreshMarkerCategoryChips;
  window.toggleMarkerCategoryMenu = toggleMarkerCategoryMenu;
}