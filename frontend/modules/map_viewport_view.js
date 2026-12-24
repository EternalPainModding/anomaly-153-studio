/** frontend/modules/map_viewport_view.js  (M2.3: map_viewport.js split)
 * World-tab view modes: layer/wireframe/plain toggles, gizmo space, and
 * camera reset. Reads World-tab state from map_viewport_state.js and the
 * Three.js scene objects exposed on window by map_viewport.js.
 */
"use strict";

import {
  getCformMeshes, getSpawnGroup, getSpawnOgfGroup, getPatrolGroup,
  getLevelBoundsCenter, getEditorMode,
} from "./map_viewport_state.js";

const _plainMaterialStash = new WeakMap();

export function studioPlainTexturesActive() {
  return Boolean(document.getElementById('chkPlainTextures')?.checked);
}

export function applyPlainToMaterial(mat, plain, plainColor) {
  if (!mat) return;
  if (plain) {
    if (mat.map && !_plainMaterialStash.has(mat)) {
      _plainMaterialStash.set(mat, {
        map: mat.map,
        color: mat.color ? mat.color.getHex() : null,
        vertexColors: Boolean(mat.vertexColors),
      });
      mat.map = null;
      if (mat.color) mat.color.setHex(plainColor || 0x9a9a92);
      mat.vertexColors = false;
      mat.needsUpdate = true;
    }
  } else {
    const stash = _plainMaterialStash.get(mat);
    if (stash) {
      mat.map = stash.map;
      if (mat.color && stash.color !== null) mat.color.setHex(stash.color);
      mat.vertexColors = stash.vertexColors;
      _plainMaterialStash.delete(mat);
      mat.needsUpdate = true;
    }
  }
}

export function applyGizmoSpace(value) {
  const space = value === 'local' ? 'local' : 'world';
  const sel = document.getElementById('gizmoSpaceSelect');
  if (sel) sel.value = space;
  if (typeof window.transformControl !== 'undefined' && window.transformControl) {
    if (typeof window.transformControl.setSpace === 'function') window.transformControl.setSpace(space);
    else window.transformControl.space = space;
  }
  window.studioStorageSet('anomaly_studio_gizmo_space', space);
  return space;
}

export function toggleMapLayers() {
  const layerIds = ['chkTerrain', 'chkBuildings', 'chkWater', 'chkTrees', 'chkBushes', 'chkBorders'];
  const wire = document.getElementById('chkWireframe').checked;
  const plain = studioPlainTexturesActive();
  const plainCategoryColors = [0x454a3a, 0x6f6a5c, 0x174b50, 0x39402c, 0x424834, 0x5f533a];
  const applyViewMode = (mat, category) => {
    if (!mat) return;
    mat.wireframe = wire;
    applyPlainToMaterial(mat, plain, plainCategoryColors[category] || 0x55554e);
  };
  const cformMeshes = getCformMeshes();
  const terrainMesh = cformMeshes[0];
  if (terrainMesh && terrainMesh.userData.texturedMaterial) {
    if (plain) {
      if (!terrainMesh.userData.plainMaterial) {
        terrainMesh.userData.plainMaterial = new THREE.MeshLambertMaterial({
          color: plainCategoryColors[0], side: THREE.DoubleSide,
          polygonOffset: true, polygonOffsetFactor: 2, polygonOffsetUnits: 2,
        });
      }
      terrainMesh.material = terrainMesh.userData.plainMaterial;
    } else {
      terrainMesh.material = terrainMesh.userData.texturedMaterial;
    }
  }
  for (let i = 0; i < 6; i++) {
    if (cformMeshes[i]) {
      cformMeshes[i].visible = document.getElementById(layerIds[i]).checked;
      if (Array.isArray(cformMeshes[i].material)) cformMeshes[i].material.forEach(m => applyViewMode(m, i)); else applyViewMode(cformMeshes[i].material, i);
    }
  }
  const applyToRoot = (root) => root?.traverse?.(m => {
    if (m.isMesh && m.material) {
      (Array.isArray(m.material) ? m.material : [m.material]).forEach(applyViewMode);
    }
  });
  applyToRoot(getSpawnOgfGroup());
  applyToRoot(window.studioPlacementGroup3D);
  if (window.aiPoints) aiPointsVisible(window.aiPoints);
  if (getSpawnGroup()) getSpawnGroup().visible = document.getElementById('chkSpawns').checked;
  if (getSpawnOgfGroup()) getSpawnOgfGroup().visible = document.getElementById('chkSpawnModels').checked;
  if (getPatrolGroup()) getPatrolGroup().visible = document.getElementById('chkPatrols').checked;
}
function aiPointsVisible(aiPoints) {
  aiPoints.visible = document.getElementById('chkAI').checked;
}

export function resetCamera() {
  const c = getLevelBoundsCenter() || [0, 0, 0];
  window.mapControls.target.set(c[0], c[1], c[2]);
  window.mapCamera.position.set(c[0], c[1] + 160, c[2] + 240);
  window.mapControls.update();
}
