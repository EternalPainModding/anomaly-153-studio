/** frontend/modules/map_viewport_static.js  (M2.3: map_viewport_state.js split)
 *
 * Static level visual selection (read-only static geometry inspector).
 * Builds and holds the configured static-visual instance; all DOM/Three.js
 * access goes through injected window globals.
 */
"use strict";

import { createStudioStaticLevelVisual } from "./static_level_visual.js";
import { disposeStudioObject3D } from "./map_texture_cache.js";
import { getStaticVisual, setStaticVisual, setSelectedSpawnIndex } from "./map_viewport_state_core.js";
import { updateUniversalPickCard } from "./map_viewport_render.js";

export function buildStaticVisual() {
  const staticVisual = createStudioStaticLevelVisual({
    getGeomGroups: () => window._currentLevelGeomGroups,
    getTransformControl: () => window.transformControl,
    getMapScene: () => window.mapScene,
    disposeObject3D: disposeStudioObject3D,
    getSelectedStudioObjectId: () => window.selectedStudioObjectId,
    setSelectedStudioObjectId: (v) => {
      window.selectedStudioObjectId = v;
    },
    setSelectedStudioObjectIds: (v) => {
      window.selectedStudioObjectIds = v;
    },
    renderPlacedList: window.renderPlacedList,
    renderPlaced3DObjectsOnMap: window.renderPlaced3DObjectsOnMap,
    setSelectedSpawnIndex: (v) => {
      setSelectedSpawnIndex(v);
    },
    setInspectorField: (id, value) => {
      const el = document.getElementById(id);
      if (el) el.value = value;
    },
    getSaveSpawnStatusEl: () => document.getElementById("saveSpawnStatus"),
    getSelectionRingMesh: () => window.selectionRingMesh,
    updateUniversalPickCard,
    getEl: (id) => document.getElementById(id),
    THREE,
  });
  setStaticVisual(staticVisual);
  window.studioStaticLevelVisual = staticVisual;
  return staticVisual;
}

export { getStaticVisual };
