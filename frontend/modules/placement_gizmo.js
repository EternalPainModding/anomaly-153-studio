/** frontend/modules/placement_gizmo.js (M2.3 placement split)
 * Placed-object selection, transform gizmo (attach/begin/commit drag), and
 * inspector sync after transform. Reads/writes `window.*` placement state
 * and delegates rendering to the placement render module.
 */
"use strict";

function findPlacedThreeGroup(objectId) {
  if (!objectId || !window.studioPlacementGroup3D) return null;
  return window.studioPlacementGroup3D.children.find(
    (c) => c.userData?.studioObjectId === objectId) || null;
}
window.findPlacedThreeGroup = findPlacedThreeGroup;

function applyStudioObjectDataToGroup(obj, threeGroup) {
  if (!obj || !threeGroup) return;
  threeGroup.position.set(obj.x || 0, obj.y || 0, obj.z || 0);
  threeGroup.rotation.y = ((obj.rot_y || 0) * Math.PI) / 180;
  const sc = obj.scale || 1.0;
  threeGroup.scale.set(sc, sc, sc);
}
window.applyStudioObjectDataToGroup = applyStudioObjectDataToGroup;

function readStudioObjectTransformFromGroup(threeGroup, obj) {
  if (!threeGroup || !obj) return false;
  obj.x = Number(threeGroup.position.x.toFixed(3));
  obj.y = Number(threeGroup.position.y.toFixed(3));
  obj.z = Number(threeGroup.position.z.toFixed(3));
  obj.rot_y = Number((((threeGroup.rotation.y * 180) / Math.PI) % 360).toFixed(1));
  const sx = threeGroup.scale.x || 1.0;
  const sy = threeGroup.scale.y || 1.0;
  const sz = threeGroup.scale.z || 1.0;
  const uniform = Number((((sx + sy + sz) / 3) || 1.0).toFixed(2));
  obj.scale = uniform;
  if (Math.abs(sx - uniform) > 0.0005 || Math.abs(sy - uniform) > 0.0005
      || Math.abs(sz - uniform) > 0.0005) {
    threeGroup.scale.set(uniform, uniform, uniform);
  }
  return true;
}
window.readStudioObjectTransformFromGroup = readStudioObjectTransformFromGroup;

function refreshPlacedObjectUiAfterTransform(obj, opts) {
  if (!obj) return;
  window.syncInspectorToStudioObject(obj);
  window.refreshPlacedEntityListDropdown();
  const ring = window.selectionRingMesh;
  if (ring) {
    ring.position.set(obj.x, obj.y + 0.12, obj.z);
    ring.visible = true;
  }
  if (opts && opts.reattachGizmo) {
    window.attachTransformControlToPlacedObject(obj.id);
  }
}
window.refreshPlacedObjectUiAfterTransform = refreshPlacedObjectUiAfterTransform;

function attachTransformControlToPlacedObject(objectId) {
  if (!objectId || !window.transformControl) return;
  if (window.editorMode === "place") return;
  if (!window.guardSingleUnlockedSelection("Transform")) return;
  const obj = (window.placedStudioObjects || []).find((o) => o.id === objectId);
  if (!obj || window.isPlacedLockedUI(obj)) return;
  if (window.effectiveSelectedPlacedIds().length > 1) return;
  const g = window.findPlacedThreeGroup(objectId);
  if (!g) return;
  const mode = window.editorMode === "rotate" ? "rotate"
    : window.editorMode === "scale" ? "scale" : "translate";
  window.transformControl.attach(g);
  window.transformControl.setMode(mode);
}
window.attachTransformControlToPlacedObject = attachTransformControlToPlacedObject;

window.selectStudioPlaced3DObject = selectStudioPlaced3DObject;
function selectStudioPlaced3DObject(id, flyTo = false, opts) {
  window.studioStaticLevelVisual?.clearSelectedStaticVisual();
  window.selectedStudioObjectId = id;
  if (!opts || !opts.keepMulti) {
    window.selectedStudioObjectIds = id ? [id] : [];
  }
  const obj = (window.placedStudioObjects || []).find((o) => o.id === id);
  if (obj) {
    window.applyInspectorTransformFieldsReadOnly?.(false);
    window.syncInspectorToStudioObject(obj);
    if (typeof window.updateUniversalPickCard === "function") {
      window.updateUniversalPickCard(
        "PLACED 3D OBJECT (SDK 0.7)",
        `${Number(obj.x || 0).toFixed(2)}, ${Number(obj.y || 0).toFixed(2)}, ${Number(obj.z || 0).toFixed(2)}`,
        `${obj.name || obj.id} [${obj.section}]`,
        `3D OGF: ${obj.mesh || "dynamics/equipments/quest/box_black.ogf"} · Yaw: ${obj.rot_y || 0}°`,
        obj
      );
    }
    if (flyTo && window.mapControls && window.mapCamera) {
      window.framePlacedSelection(obj);
    }
  }
  window.renderPlaced3DObjectsOnMap();
  window.renderPlacedList?.();
  if (typeof window.syncPlacedSelectionToStore === "function") {
    window.syncPlacedSelectionToStore(id);
  } else if (id && typeof window.studioStore?.select === "function") {
    const placedId = `placed:${id}`;
    window.studioStore.select([placedId], {
      active: placedId,
      mode: window.editorMode || "translate",
      kind: "placed",
    });
  } else if (!id) {
    window.studioStore?.clearSelection?.();
  }
};

window.beginStudioObjectGizmoDrag = beginStudioObjectGizmoDrag;
async function beginStudioObjectGizmoDrag(threeGroup) {
  if (!window.guardSingleUnlockedSelection("Transform")) {
    window.renderPlaced3DObjectsOnMap();
    return false;
  }
  const id = threeGroup?.userData?.studioObjectId;
  const obj = (window.placedStudioObjects || []).find((o) => o.id === id);
  if (!obj) return false;
  window._studioGizmoDragPrev = {
    x: obj.x, y: obj.y, z: obj.z, rot_y: obj.rot_y, scale: obj.scale,
  };
  return true;
};

window.syncStudioObjectGizmoLive = syncStudioObjectGizmoLive;
async function syncStudioObjectGizmoLive(threeGroup, opts) {
  const force = Boolean(opts && opts.force);
  if (!force && !window._transformDragging) return;
  if (!window.guardSingleUnlockedSelection("Transform")) return;
  const id = threeGroup?.userData?.studioObjectId;
  const obj = (window.placedStudioObjects || []).find((o) => o.id === id);
  if (!obj) return;
  window.readStudioObjectTransformFromGroup(threeGroup, obj);
  window.syncInspectorToStudioObject(obj);
  const ring = window.selectionRingMesh;
  if (ring) {
    ring.position.set(obj.x, obj.y + 0.12, obj.z);
    ring.visible = true;
  }
};

window.commitStudioObjectGizmoTransform = commitStudioObjectGizmoTransform;
async function commitStudioObjectGizmoTransform(threeGroup, opts) {
  if (!window.guardSingleUnlockedSelection("Transform")) {
    window.renderPlaced3DObjectsOnMap();
    return { ok: false, error: "locked_or_multi" };
  }
  const id = threeGroup?.userData?.studioObjectId;
  const obj = (window.placedStudioObjects || []).find((o) => o.id === id);
  if (!obj) return { ok: false };
  const prevTransform = window._studioGizmoDragPrev || {
    x: obj.x, y: obj.y, z: obj.z, rot_y: obj.rot_y, scale: obj.scale,
  };
  window.readStudioObjectTransformFromGroup(threeGroup, obj);
  const o = opts || {};
  const res = await window.postPlacementAction({
    op: "update",
    id: obj.id,
    level: obj.level || window.currentLevel || "l01_escape",
    name: obj.name,
    section: obj.section,
    x: obj.x,
    y: obj.y,
    z: obj.z,
    rot_y: obj.rot_y || 0,
    scale: obj.scale || 1.0,
  });
  if (res && res.ok && res.changed) {
    window.recordPlacedObjectHistory?.(o.label || `Transform placed object '${obj.name || obj.id}'`, {
      coalesceKey: o.coalesceKey || null,
    });
    window.refreshPlacedObjectUiAfterTransform(obj, { reattachGizmo: true });
  } else if (res && !res.ok) {
    Object.assign(obj, prevTransform);
    window.applyStudioObjectDataToGroup(obj, threeGroup);
    window.refreshPlacedObjectUiAfterTransform(obj, { reattachGizmo: true });
    window.showStudioToast?.(
      `Transform failed: ${window.studioBackendError(res)}`
      + " -- object restored to its previous position.", true);
  }
  window._studioGizmoDragPrev = null;
  await window.pollConsoleLogs?.();
  return res;
};

export {
  findPlacedThreeGroup,
  applyStudioObjectDataToGroup,
  readStudioObjectTransformFromGroup,
  refreshPlacedObjectUiAfterTransform,
  attachTransformControlToPlacedObject,
  selectStudioPlaced3DObject,
  beginStudioObjectGizmoDrag,
  syncStudioObjectGizmoLive,
  commitStudioObjectGizmoTransform,
};
