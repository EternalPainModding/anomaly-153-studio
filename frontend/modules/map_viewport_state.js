/** frontend/modules/map_viewport_state.js  (M2.3: map_viewport_state.js split)
 *
 * Thin live-delegation shell for the World (map) tab. All substantive state
 * and behavior now lives in focused modules under frontend/modules/:
 *   - map_viewport_state_core.js  (mutable state + getters/setters)
 *   - map_viewport_render.js      (spawn normalization, markers, list,
 *                                  rendering, filtering, spawn selection)
 *   - map_viewport_inspector.js   (inspector fields, duplicate/delete/save,
 *                                  undo/redo snapshots, auto-save)
 *   - map_viewport_static.js      (static level visual instance)
 *   - map_viewport_store.js       (shared-store bridge + window accessors)
 *
 * This shell re-exports the historical `./map_viewport_state.js` import
 * surface so map_viewport.js, map_viewport_level.js, map_viewport_view.js,
 * map_viewport_ui.js, map_viewport_interaction.js and map_viewport_camera.js
 * keep working unchanged. No dead inline copies remain.
 */
"use strict";

// ---- State (single source of truth) ----
export {
  getOverviewData, setOverviewData,
  getAllLevels, setAllLevels,
  getCurrentLevel, setCurrentLevel,
  getCurrentSpawns, setCurrentSpawns,
  getCurrentPatrols, setCurrentPatrols,
  getSelectedSpawnIndex, setSelectedSpawnIndex,
  getLevelLoadToken, incLevelLoadToken,
  getLevelLoading, setLevelLoading,
  getLoadedLevelName, setLoadedLevelName,
  getLevelBoundsCenter, setLevelBoundsCenter,
  getMultiSelectedSpawnIndices, setMultiSelectedSpawnIndices,
  getSpawnGroup, setSpawnGroup,
  getSpawnOgfGroup, setSpawnOgfGroup,
  getPatrolGroup, setPatrolGroup,
  getEditorMode, setEditorMode,
  getPointerDownPos, setPointerDownPos,
  getSpawnOgfLoadedCount, incSpawnOgfLoadedCount, setSpawnOgfLoadedCount,
  getAutoSaveTimer, setAutoSaveTimer,
  getStaticVisual, setStaticVisual,
  getSpawnListState, getSpawnListCategory, setSpawnListCategory,
  getSpawnListExpanded, getSpawnListShown,
  getRAD2DEG, getDEG2RAD,
  getQuickSpawnPresets,
  getCformMeshes, setCformMeshes,
  getCformTriMats, getCformTriSectors,
  CAT_NAMES,
  escapeHtml,
} from "./map_viewport_state_core.js";

// ---- Rendering + spawn selection ----
export {
  normalizeSpawnObject, applyGridSnap,
  isInvisibleLogicSpawn,
  getSpawnMarkerBaseColor, spawnMarkerMaterial,
  loadedSpawnOgfIndexSet,
  updateSpawnMarkerHighlight, rebuildSpawnMarkers,
  spawnItemElement, renderSpawnList, filterSpawns,
  syncSpawn3DAndMarkerPositions, selectSpawn,
  updateUniversalPickCard,
  openSelectedSpawnInOgfViewer,
  spawnSingle3DOgfInMap, loadSpawn3DModelsBatch, onToggleSpawnModels,
  placedObjectsForOutliner, applyPlacedOutlinerPointerSelect, renderPlacedList,
} from "./map_viewport_render.js";

// ---- Static level visual ----
export { buildStaticVisual } from "./map_viewport_static.js";

// ---- Shared-store bridge ----
export {
  installMapSpawnWindowAccessors,
  publishMapSpawnBridge,
  updateSpawnSaveButtonState,
  syncPlacedSelectionToStore,
} from "./map_viewport_store.js";

// ---- Inspector fields + spawn edit (duplicate/delete/save/undo-redo/autosave/snap) ----
export {
  updateUndoRedoButtons, applySpawnSnapshot, pushUndoSnapshot,
  refreshSpawn3DOgfSceneAfterHistory, undoSpawnEdit, redoSpawnEdit,
  triggerAutoSaveSpawns, updateSelectedSpawnField, duplicateSelectedSpawn,
  clearInspector, deleteSelectedSpawn, saveCurrentSpawns,
  snapSelectedSpawnToGround,
} from "./map_viewport_inspector.js";
