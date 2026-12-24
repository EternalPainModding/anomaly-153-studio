/** frontend/modules/map_viewport_interaction.js  (M2.3: map_viewport.js split)
 * World-tab pointer interaction: hover tooltips, unified 3D object
 * selection, static level geometry picking, Alt+click CFORM triangles,
 * place-mode terrain clicks, and the World toolbar popover menu.
 */
"use strict";

import {
  getCformMeshes, getSpawnGroup, getSpawnOgfGroup, getPatrolGroup,
  getEditorMode, selectSpawn, getStaticVisual, clearInspector,
} from "./map_viewport_state.js";
import { toggleMapLayers } from "./map_viewport_view.js";
import { resetCamera, focusStudioSelection } from "./map_viewport_camera.js";
import { applyGizmoSpace } from "./map_viewport_view.js";

let mouse = new THREE.Vector2();
let raycaster = new THREE.Raycaster();
raycaster.params.Points.threshold = 0.65;
raycaster.params.Line.threshold = 0.85;

export function clearStudioHover() {
  window.studioHover = null;
  if (window.hoverRingMesh) window.hoverRingMesh.visible = false;
  const tip = document.getElementById('hoverTooltip');
  if (tip) tip.style.display = 'none';
  if (window.mapRenderer) {
    window.mapRenderer.domElement.style.cursor =
      (getEditorMode() === 'place') ? 'crosshair' : 'default';
  }
}

export function onMapPointerMove(e) {
  const tip = document.getElementById('hoverTooltip');
  if (!tip || !window.mapRenderer) return;
  if (window._transformDragging || (window.transformControl && window.transformControl.axis)) {
    clearStudioHover();
    return;
  }
  const rect = window.mapRenderer.domElement.getBoundingClientRect();
  mouse.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
  mouse.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
  raycaster.setFromCamera(mouse, window.mapCamera);

  if ((getEditorMode() === 'place' || (window.quest3DPickState && window.quest3DPickState.active)) && typeof window.updateStudio3DGhostPreview === 'function') {
    clearStudioHover();
    const handled = window.updateStudio3DGhostPreview(e, raycaster, getCformMeshes(), tip, window.mapRenderer);
    if (handled) return;
  } else if (typeof window.hideStudio3DGhostPreview === 'function') {
    window.hideStudio3DGhostPreview();
  }

  const interactiveTargets = [];
  if (window.studioPlacementGroup3D && window.studioPlacementGroup3D.visible) interactiveTargets.push(...window.studioPlacementGroup3D.children.filter(c => c.visible));
  if (getSpawnOgfGroup() && getSpawnOgfGroup().visible) interactiveTargets.push(...getSpawnOgfGroup().children.filter(c => c.visible));
  if (getSpawnGroup() && getSpawnGroup().visible) interactiveTargets.push(...getSpawnGroup().children.filter(c => c.visible));
  if (getPatrolGroup() && getPatrolGroup().visible) interactiveTargets.push(...getPatrolGroup().children.filter(c => c.visible));

  const objHits = raycaster.intersectObjects(interactiveTargets, true);
  if (objHits.length > 0) {
    for (const h of objHits) {
      let cur = h.object;
      while (cur && cur.userData?.studioObjectId === undefined && cur.userData?.spawnIndex === undefined) {
        cur = cur.parent;
      }
      if (cur && cur.userData?.studioObjectId !== undefined) {
        if (window.highlightTriMesh) window.highlightTriMesh.visible = false;
        if (e.shiftKey || e.ctrlKey || e.metaKey) {
          window.applyPlacedOutlinerPointerSelect?.(cur.userData.studioObjectId, e);
        } else if (typeof window.selectStudioPlaced3DObject === 'function') {
          window.selectStudioPlaced3DObject(cur.userData.studioObjectId, false);
        }
        return;
      }
      if (cur && cur.userData?.spawnIndex !== undefined) {
        if (window.highlightTriMesh) window.highlightTriMesh.visible = false;
        selectSpawn(cur.userData.spawnIndex, false);
        return;
      }
    }
  }

  const cformMeshes = getCformMeshes();
  if (cformMeshes[1] && cformMeshes[1].visible && !e.altKey) {
    const bldgHits = raycaster.intersectObject(cformMeshes[1], false);
    if (bldgHits.length > 0) {
      if (window.highlightTriMesh) window.highlightTriMesh.visible = false;
      if (getStaticVisual().selectStaticLevelVisualFromHit(bldgHits[0])) {
        return;
      }
    }
  }

  if (!e.altKey) {
    if (window.highlightTriMesh) window.highlightTriMesh.visible = false;
    return;
  }
  const visibleCform = cformMeshes.filter((m, idx) => m && m.visible && idx <= 2);
  if (visibleCform.length > 0) {
    const cHits = raycaster.intersectObjects(visibleCform, false);
    if (cHits.length > 0) {
      const hit = cHits[0];
      const cat = hit.object.userData.cformCategory ?? 0;
      const faceIdx = hit.faceIndex;
      const pt = hit.point;
      if (window.highlightTriMesh && hit.face) {
        const posAttr = hit.object.geometry.getAttribute('position');
        const a = hit.face.a, b = hit.face.b, c = hit.face.c;
        const hlPos = window.highlightTriMesh.geometry.getAttribute('position');
        hlPos.setXYZ(0, posAttr.getX(a), posAttr.getY(a), posAttr.getZ(a));
        hlPos.setXYZ(1, posAttr.getX(b), posAttr.getY(b), posAttr.getZ(b));
        hlPos.setXYZ(2, posAttr.getX(c), posAttr.getY(c), posAttr.getZ(c));
        hlPos.needsUpdate = true;
        window.highlightTriMesh.visible = true;
      }
      if (window.selectionRingMesh) {
        window.selectionRingMesh.position.set(pt.x, pt.y + 0.12, pt.z);
        window.selectionRingMesh.visible = true;
      }
      const CAT_NAMES = [
        'Terrain & Roads (CFORM)',
        'Buildings, Walls, Roofs & Props (CFORM)',
        'Water Surface (CFORM)',
        'Baum-Geometrie (CFORM)',
        'Busch-Kollisionskapsel (CFORM)',
        'Unsichtbare Level-Grenze / Fake-Wall (CFORM)'
      ];
      const matId = (window.cformTriMats && window.cformTriMats[cat] && faceIdx !== undefined) ? window.cformTriMats[cat][faceIdx] : 0;
      const sectorId = (window.cformTriSectors && window.cformTriSectors[cat] && faceIdx !== undefined) ? window.cformTriSectors[cat][faceIdx] : 0;
      const matInfo = (window.overviewData?.materials && window.overviewData.materials[String(matId)]) || {
        id: matId, name: `material_${matId}`, flags: '—', friction: '—', damping: '—'
      };
      window.updateUniversalPickCard(
        `LEVEL GEOMETRY (${CAT_NAMES[cat] || 'CFORM'})`,
        `${pt.x.toFixed(2)}, ${pt.y.toFixed(2)}, ${pt.z.toFixed(2)}`,
        `Material: ${matInfo.name} (ID ${matId})`,
        `Sector #${sectorId} · Triangle #${faceIdx} · Friction: ${matInfo.friction}`,
        {
          category_layer: CAT_NAMES[cat],
          cform_triangle_index: faceIdx,
          hit_world_position: [Number(pt.x.toFixed(3)), Number(pt.y.toFixed(3)), Number(pt.z.toFixed(3))],
          face_normal: hit.face ? [Number(hit.face.normal.x.toFixed(3)), Number(hit.face.normal.y.toFixed(3)), Number(hit.face.normal.z.toFixed(3))] : null,
          sector_id: sectorId,
          gamemtl: matInfo
        }
      );
    }
  }
}

export function onMapPointerUp(e) {
  if (e.button !== 0) return;
  if (window._transformDragging || (window.transformControl && window.transformControl.axis) || (performance.now() - (window._lastTransformDragEnd || 0) < 120)) return;
  const dx = e.clientX - window.pointerDownPos.x;
  const dy = e.clientY - window.pointerDownPos.y;
  if (Math.hypot(dx, dy) > 5) return;

  const rect = window.mapRenderer.domElement.getBoundingClientRect();
  mouse.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
  mouse.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
  raycaster.setFromCamera(mouse, window.mapCamera);

  const visibleCform = getCformMeshes().filter((m, idx) => m && m.visible && idx <= 2);
  if (window.quest3DPickState && window.quest3DPickState.active) {
    const qhits = raycaster.intersectObjects(visibleCform, false);
    if (qhits.length > 0 && typeof window.completeQuest3DPickAtPoint === 'function') {
      window.completeQuest3DPickAtPoint(qhits[0].point);
      return;
    }
  }
  if (getEditorMode() === 'place') {
    const chits = raycaster.intersectObjects(visibleCform, false);
    if (chits.length > 0) {
      let coords;
      if (window.studioGhostGroup3D && window.studioGhostGroup3D.visible) {
        const gp = window.studioGhostGroup3D.position;
        coords = { x: gp.x, y: gp.y, z: gp.z };
      } else if (typeof window.computePlacementSnapPoint === 'function') {
        coords = window.computePlacementSnapPoint(chits[0].point);
      } else {
        const pt = chits[0].point;
        coords = { x: pt.x, y: pt.y, z: pt.z };
      }
      if (typeof window.placeStudio3DObject === 'function') {
        window.placeStudio3DObject({
          x: coords.x, y: coords.y, z: coords.z,
          rot_y: window.studioGhostRotY || 0,
          fromMapClick: true,
          stayInPlaceMode: e.shiftKey
        });
        return;
      }
    }
  }

  const pickCandidates = [];
  if (window.studioPlacementGroup3D && window.studioPlacementGroup3D.visible) pickCandidates.push(...window.studioPlacementGroup3D.children.filter(c => c.visible));
  if (getSpawnOgfGroup() && getSpawnOgfGroup().visible) pickCandidates.push(...getSpawnOgfGroup().children.filter(c => c.visible));
  if (getSpawnGroup() && getSpawnGroup().visible) pickCandidates.push(...getSpawnGroup().children.filter(c => c.visible));

  const objHits = raycaster.intersectObjects(pickCandidates, true);
  if (objHits.length > 0) {
    for (const h of objHits) {
      let cur = h.object;
      while (cur && cur.userData?.studioObjectId === undefined && cur.userData?.spawnIndex === undefined) {
        cur = cur.parent;
      }
      if (cur && cur.userData?.studioObjectId !== undefined) {
        if (window.highlightTriMesh) window.highlightTriMesh.visible = false;
        if (e.shiftKey || e.ctrlKey || e.metaKey) {
          window.applyPlacedOutlinerPointerSelect?.(cur.userData.studioObjectId, e);
        } else if (typeof window.selectStudioPlaced3DObject === 'function') {
          window.selectStudioPlaced3DObject(cur.userData.studioObjectId, false);
        }
        return;
      }
      if (cur && cur.userData?.spawnIndex !== undefined) {
        if (window.highlightTriMesh) window.highlightTriMesh.visible = false;
        selectSpawn(cur.userData.spawnIndex, false);
        return;
      }
    }
  }

  if (getCformMeshes()[1] && getCformMeshes()[1].visible && !e.altKey) {
    const bldgHits = raycaster.intersectObject(getCformMeshes()[1], false);
    if (bldgHits.length > 0) {
      if (window.highlightTriMesh) window.highlightTriMesh.visible = false;
      if (getStaticVisual().selectStaticLevelVisualFromHit(bldgHits[0])) {
        return;
      }
    }
  }

  if (!e.altKey) {
    if (window.highlightTriMesh) window.highlightTriMesh.visible = false;
    return;
  }
}

// --- World toolbar popover toggle (View / Snap / Camera bookmarks) ---
export function toggleStudioMenu(menuId) {
  const menu = document.getElementById(menuId);
  if (!menu) return;
  const alreadyOpen = menu.style.display === 'grid' || menu.style.display === 'block';
  document.querySelectorAll('.studio-popover').forEach((m) => { m.style.display = 'none'; });
  const btn = document.querySelector(`[onclick*="${menuId}"]`);
  if (btn) btn.setAttribute('aria-expanded', String(!alreadyOpen));
  if (!alreadyOpen) menu.style.display = 'grid';
}
window.addEventListener('click', (e) => {
  if (!e.target.closest('.tgroup')) {
    document.querySelectorAll('.studio-popover').forEach((m) => { m.style.display = 'none'; });
    document.querySelectorAll('[aria-expanded="true"]').forEach((b) => { b.setAttribute('aria-expanded', 'false'); });
  }
});
