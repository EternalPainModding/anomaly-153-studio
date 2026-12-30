/** frontend/modules/map_viewport.js  (M2.3: map_viewport.js thin shell)
 *
 * Tab 1: 3D map, spawns, level load, gizmo.
 *
 * This file is now a thin live-delegation shell: all substantive logic lives
 * in focused modules under frontend/modules/ and this shell only imports the
 * module implementations and wires the legacy window.* names to them.
 * initMap3D / initApp live in map_viewport_init.js / map_viewport_bootstrap.js.
 * No dead inline copies remain.
 */
"use strict";

import { initMap3D } from "./map_viewport_init.js";
import { initApp } from "./map_viewport_bootstrap.js";
import { resetCamera, focusStudioSelection } from "./map_viewport_camera.js";
import {
  clearStudioHover, onMapPointerMove, onMapPointerUp, toggleStudioMenu,
} from "./map_viewport_interaction.js";
import {
  switchTab, renderAddonsPanel, onAddonFilterChange, renderLevelList,
  filterLevels, placePalettePick, togglePlacePalette, toggleStudioRuler,
  refreshCameraBookmarksMenu, saveCameraBookmark, ensureMapCameraBookmarks,
} from "./map_viewport_ui.js";
import { cancelLevelLoad, loadLevel3D, describeLevelPartialLoad } from "./map_viewport_level.js";
import { toggleMapLayers, applyGizmoSpace, applyPlainToMaterial } from "./map_viewport_view.js";
import {
  selectSpawn, applyGridSnap, snapSelectedSpawnToGround,
  applyPlacedOutlinerPointerSelect, rebuildSpawnMarkers, updateSpawnMarkerHighlight,
} from "./map_viewport_state.js";
import { fetchOgfCached, createThreeObjectFromOgfData } from "./map_viewport_ogf.js";
import { installMarkerCategoryGlobals } from "./map_viewport_spawn_categories.js";

// ---------------------------------------------------------------------------
// Legacy window aliases — live bindings to the module implementations.
// ---------------------------------------------------------------------------
window.initMap3D = initMap3D;
window.initApp = initApp;
window.resetCamera = resetCamera;
window.focusStudioSelection = focusStudioSelection;
window.clearStudioHover = clearStudioHover;
window.onMapPointerMove = onMapPointerMove;
window.onMapPointerUp = onMapPointerUp;
window.toggleStudioMenu = toggleStudioMenu;
window.switchTab = switchTab;
window.renderAddonsPanel = renderAddonsPanel;
window.onAddonFilterChange = onAddonFilterChange;
window.renderLevelList = renderLevelList;
window.filterLevels = filterLevels;
window.placePalettePick = placePalettePick;
window.togglePlacePalette = togglePlacePalette;
window.toggleStudioRuler = toggleStudioRuler;
window.refreshCameraBookmarksMenu = refreshCameraBookmarksMenu;
window.saveCameraBookmark = saveCameraBookmark;
window.ensureMapCameraBookmarks = ensureMapCameraBookmarks;
window.cancelLevelLoad = cancelLevelLoad;
window.loadLevel3D = loadLevel3D;
window.describeLevelPartialLoad = describeLevelPartialLoad;
window.toggleMapLayers = toggleMapLayers;
window.applyGizmoSpace = applyGizmoSpace;
window.applyGridSnap = applyGridSnap;
window.snapSelectedSpawnToGround = snapSelectedSpawnToGround;
window.applyPlacedOutlinerPointerSelect = applyPlacedOutlinerPointerSelect;
window.applyPlainToMaterial = applyPlainToMaterial;
window.selectSpawn = selectSpawn;
window.fetchOgfCached = fetchOgfCached;
window.createThreeObjectFromOgfData = createThreeObjectFromOgfData;

// ---------------------------------------------------------------------------
// Shell-only helpers (not extracted into a focused module).
// ---------------------------------------------------------------------------

function cameraBookmarksInstance() {
  return window.studioCameraBookmarks || window.createStudioCameraBookmarks?.();
}

function escapeHtmlText(value) {
  if (value === null || value === undefined) return '';
  return String(value)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

// Place palette spec (legacy name, set by the ui module at call time).
window.studioPlacePaletteSpec = null;

window.cameraBookmarksInstance = cameraBookmarksInstance;
window.escapeHtmlText = escapeHtmlText;
export function createStub() { return {}; }
if (typeof window !== "undefined") {
  // World-tab Marker Categories hooks for index.html onclick/onchange handlers.
  installMarkerCategoryGlobals(() => { try { rebuildSpawnMarkers(); } catch (_e) {} try { updateSpawnMarkerHighlight(); } catch (_e) {} });
  window.studioStaticLevelVisual = window.studioStaticLevelVisual;
}
