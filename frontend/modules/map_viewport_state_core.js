/** frontend/modules/map_viewport_state_core.js  (M2.3: map_viewport_state.js split)
 *
 * Single source of truth for World-tab mutable state. Every getter/setter
 * below closes over this module's own module-level variables. Browser/3D
 * access is avoided here except for one guarded window.currentLevel mirror
 * so the module loads headless under Node; behavior that touches the
 * DOM/Three.js lives in the focused behavior modules that import this state.
 */
"use strict";

// ---------------------------------------------------------------------------
// Mutable World-tab state (single source of truth)
// ---------------------------------------------------------------------------
let overviewData = null;
let allLevels = [];
let _currentLevel = "l01_escape";
let currentSpawns = [];
let currentPatrols = [];
let selectedSpawnIndex = -1;
let levelLoadToken = 0;
let levelLoading = false;
let loadedLevelName = null;
let levelBoundsCenter = null;
let multiSelectedSpawnIndices = new Set();
const RAD2DEG = 180 / Math.PI;
const DEG2RAD = Math.PI / 180;

// Three.js scene objects are created in map_viewport.js (initMap3D) and
// exposed on window; the behavior modules read them live at call time.
let cformMeshes = [null, null, null, null, null, null]; // 6 category layers
let cformTriMats = [null, null, null, null, null, null];
let cformTriSectors = [null, null, null, null, null, null];
let spawnGroup = null;
let spawnOgfGroup = null;
let patrolGroup = null;
let editorMode = 'translate'; // 'translate' | 'rotate' | 'place'
let pointerDownPos = { x: 0, y: 0 };
let spawnOgfLoadedCount = 0;
let autoSaveTimer = null;

// Static level visual selection (read-only static geometry inspector).
let staticVisual = null;

// Spawn list rendering state
const SPAWN_LIST_RENDER_CAP = 350;
const SPAWN_GROUP_RENDER_CAP = 100;
const spawnListState = { category: 'all', expanded: new Set(), shown: {} };

// Quick place palette presets
const QUICK_SPAWN_PRESETS = {
  stalker: { section_name: 'sim_default_stalker_0', visual: 'actors/stalker_neutral/stalker_neutral_1.ogf' },
  bandit: { section_name: 'sim_default_bandit_0', visual: 'actors/stalker_bandit/stalker_bandit_1.ogf' },
  boar: { section_name: 'boar_normal', visual: 'monsters/boar/boar.ogf' },
  medkit: { section_name: 'medkit', visual: 'dynamics/devices/dev_medkit/dev_medkit.ogf' },
  box: { section_name: 'box_wood_01', visual: 'dynamics/box/box_wood_01.ogf' },
  smart_terrain: { section_name: 'smart_terrain', visual: '' },
  anomaly: { section_name: 'zone_mine_gravitational_weak', visual: '' }
};

// Shared marker geometry/material cache
const _markerShared = { geom: null, mats: new Map() };

// ---------------------------------------------------------------------------
// State getters / setters (other modules mutate via setters)
// ---------------------------------------------------------------------------
export function getOverviewData() { return overviewData; }
export function setOverviewData(v) { overviewData = v; }
export function getAllLevels() { return allLevels; }
export function setAllLevels(v) { allLevels = v; }
export function getCurrentLevel() { return _currentLevel; }
export function setCurrentLevel(v) { _currentLevel = v; if (typeof window !== "undefined") window.currentLevel = v; }
export function getCurrentSpawns() { return currentSpawns; }
export function setCurrentSpawns(v) { currentSpawns = v; }
export function getCurrentPatrols() { return currentPatrols; }
export function setCurrentPatrols(v) { currentPatrols = v; }
export function getSelectedSpawnIndex() { return selectedSpawnIndex; }
export function setSelectedSpawnIndex(v) { selectedSpawnIndex = v; }
export function getLevelLoadToken() { return levelLoadToken; }
export function incLevelLoadToken() { return ++levelLoadToken; }
export function getLevelLoading() { return levelLoading; }
export function setLevelLoading(v) { levelLoading = v; }
export function getLoadedLevelName() { return loadedLevelName; }
export function setLoadedLevelName(v) { loadedLevelName = v; }
export function getLevelBoundsCenter() { return levelBoundsCenter; }
export function setLevelBoundsCenter(v) { levelBoundsCenter = v; }
export function getMultiSelectedSpawnIndices() { return multiSelectedSpawnIndices; }
export function setMultiSelectedSpawnIndices(v) { multiSelectedSpawnIndices = v; }
export function getSpawnGroup() { return spawnGroup; }
export function setSpawnGroup(v) { spawnGroup = v; }
export function getSpawnOgfGroup() { return spawnOgfGroup; }
export function setSpawnOgfGroup(v) { spawnOgfGroup = v; }
export function getPatrolGroup() { return patrolGroup; }
export function setPatrolGroup(v) { patrolGroup = v; }
export function getEditorMode() { return (typeof window !== "undefined" && typeof window.editorMode === "string") ? window.editorMode : editorMode; } // window.editorMode is what the gizmo/toolbar write; the pointer handlers must not read a stale local copy.
export function setEditorMode(v) { editorMode = v; if (typeof window !== "undefined") window.editorMode = v; }
export function getPointerDownPos() { return pointerDownPos; }
export function setPointerDownPos(v) { pointerDownPos = v; }
export function getSpawnOgfLoadedCount() { return spawnOgfLoadedCount; }
export function incSpawnOgfLoadedCount() { return ++spawnOgfLoadedCount; }
export function setSpawnOgfLoadedCount(v) { spawnOgfLoadedCount = v; }
export function getAutoSaveTimer() { return autoSaveTimer; }
export function setAutoSaveTimer(v) { autoSaveTimer = v; }
export function getStaticVisual() { return staticVisual; }
export function setStaticVisual(v) { staticVisual = v; }
export function getSpawnListState() { return spawnListState; }
export function getSpawnListCategory() { return spawnListState.category; }
export function setSpawnListCategory(v) { spawnListState.category = v; }
export function getSpawnListExpanded() { return spawnListState.expanded; }
export function getSpawnListShown() { return spawnListState.shown; }
export function getRAD2DEG() { return RAD2DEG; }
export function getDEG2RAD() { return DEG2RAD; }
export function getQuickSpawnPresets() { return QUICK_SPAWN_PRESETS; }
export function getCformMeshes() { return cformMeshes; }
export function setCformMeshes(i, v) { cformMeshes[i] = v; }
export function getCformTriMats() { return cformTriMats; }
export function getCformTriSectors() { return cformTriSectors; }

// Category names used by the CFORM layer tooltips (read-only reference data).
export const CAT_NAMES = [
  'Terrain & Roads (CFORM)',
  'Buildings, Walls, Roofs & Props (CFORM)',
  'Water Surface (CFORM)',
  'Tree geometry (CFORM)',
  'Bush collision capsule (CFORM)',
  'Invisible level boundary / fake wall (CFORM)'
];

// ---------------------------------------------------------------------------
// Pure HTML escape helper
// ---------------------------------------------------------------------------
export function escapeHtml(value) {
  if (value === null || value === undefined) return '';
  return String(value)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}
