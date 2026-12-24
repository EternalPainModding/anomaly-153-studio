/** frontend/modules/map_viewport_camera.js  (M2.3: map_viewport.js split)
 * World-tab camera: resetCamera and focusStudioSelection (Focus / shortcut F).
 */
"use strict";

import { getLevelBoundsCenter, selectSpawn } from "./map_viewport_state.js";

export function resetCamera() {
  const c = getLevelBoundsCenter() || [0, 0, 0];
  window.mapControls.target.set(c[0], c[1], c[2]);
  window.mapCamera.position.set(c[0], c[1] + 160, c[2] + 240);
  window.mapControls.update();
}

export function focusStudioSelection() {
  const id = window.selectedStudioObjectId;
  if (id && typeof window.selectStudioPlaced3DObject === 'function') {
    window.selectStudioPlaced3DObject(id, true, { keepMulti: true });
    return;
  }
  if (window.getSelectedSpawnIndex() >= 0 && typeof window.selectSpawn === 'function') {
    window.selectSpawn(window.getSelectedSpawnIndex(), true);
    return;
  }
  resetCamera();
}
