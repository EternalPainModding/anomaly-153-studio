/** frontend/modules/placement_crud.js (M2.3 placement split)
 * Placed-object create / move / rotate / delete with optimistic UI sync
 * (B-09/B-10: list + inspector update immediately, reconcile with the
 * backend round-trip, roll back on failure). All browser/backend access via
 * injected `window.*` globals.
 */
"use strict";

async function postPlacementAction(body) {
  try {
    return await window.studioFetchJson("/api/placement/action", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch (e) {
    return { ok: false, error: String((e && e.message) || e) };
  }
}

window.postPlacementAction = postPlacementAction;

function raycastCameraCenterTerrain() {
  const THREE = window.THREE;
  const cam = window.mapCamera;
  const cform = (window.cformMeshes || []).filter((m) => m && m.visible);
  if (THREE && cam && cform.length > 0) {
    const rc = new THREE.Raycaster();
    rc.setFromCamera(new THREE.Vector2(0, 0), cam);
    const hits = rc.intersectObjects(cform, false);
    if (hits.length > 0) {
      return hits[0].point;
    }
  }
  return window.mapControls?.target || { x: -145.0, y: -19.8, z: -145.0 };
}

function syncPlacedObjectUI(obj) {
  if (obj) {
    window.selectedStudioObjectId = obj.id;
    window.selectedStudioObjectIds = [obj.id];
    window.syncInspectorToStudioObject(obj);
  }
  window.renderPlaced3DObjectsOnMap();
}

window.placeStudio3DObject = async function (customParams) {
  const spec = window.getActivePlacementSpec();
  if (!customParams?.section && spec.cloneUnavailable) {
    window.showStudioToast?.(
      "Clone Selected: nothing selected to clone — select a spawn/object first, or pick a preset in the toolbar / inspector (right).",
      true
    );
    return { ok: false, error: "clone_unavailable" };
  }
  const section = spec.section;
  const mesh = spec.mesh;
  const category = spec.category;
  // Normalize Windows separators to POSIX before storing/posting: the .db0
  // VFS and pre-flight validator resolve POSIX paths, and a backslash here
  // produced SPAWN_MESH_MISSING / failed exports.
  const posixMesh = (p) => (window.toPosixMeshPath || ((x) => String(x ?? "").replace(/\\/g, "/")))(p);
  const meshPosix = posixMesh(customParams?.mesh || mesh);
  const hitPt = customParams?.x !== undefined ? customParams : raycastCameraCenterTerrain();
  const snapped = window.computePlacementSnapPoint(hitPt);
  const x = snapped.x;
  const y = snapped.y;
  const z = snapped.z;
  const rotY = customParams?.rot_y ?? (window.studioGhostRotY || 0);

  // Paket I: new placements join the group from the group field.
  const placeGroup = (customParams?.group ??
    document.getElementById("inpPlacedGroup")?.value ?? "")
    .trim().slice(0, 64);
  if (window.placedGroupEntryUI(window.currentLevel || "l01_escape", placeGroup).locked) {
    window.showStudioToast?.(
      `Place refused: group '${placeGroup || "(ungrouped)"}' is locked in the editor. Unlock it first or clear the group field.`,
      true);
    return { ok: false, error: "group_locked" };
  }
  // Optimistic entry: list + inspector update immediately (B-09).
  const pendingObj = {
    id: `pending_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
    name: `${customParams?.section || section} (placing…)`,
    section: customParams?.section || section,
    mesh: meshPosix,
    category: customParams?.category || category,
    group: placeGroup,
    level: window.currentLevel || "l01_escape",
    x, y, z, rot_y: rotY, scale: 1.0,
  };
  window.placedStudioObjects = [...(window.placedStudioObjects || []), pendingObj];
  syncPlacedObjectUI(pendingObj);

  const res = await postPlacementAction({
    op: "place",
    level: window.currentLevel || "l01_escape",
    section: customParams?.section || section,
    mesh: meshPosix,
    category: customParams?.category || category,
    group: placeGroup,
    x,
    y,
    z,
    rot_y: rotY,
    snap_to_ai_y: customParams?.x === undefined,
  });

  if (res.ok) {
    window.placedStudioObjects = window.mergePlacedObjects(res.objects, res.object);
    // Keep the in-memory/UI list POSIX even if the backend echoed a legacy path.
    const posixAny = (p) => (window.toPosixMeshPath || ((x) => String(x ?? "").replace(/\\/g, "/")))(p);
    if (Array.isArray(window.placedStudioObjects)) {
      window.placedStudioObjects = window.placedStudioObjects.map((o) => (o ? { ...o, mesh: posixAny(o.mesh) } : o));
    }
    window.syncPlacedGroupState(res);
    if (!window.placedGroupEntryUI(window.currentLevel || "l01_escape", placeGroup).visible) {
      window.showStudioToast?.(
        `Placed into group '${placeGroup}', which is hidden in 3D (still in the list and exports).`,
        false);
    }
    window.recordPlacedObjectHistory?.(`Place 3D object '${res.object?.name || section}' (${customParams?.section || section})`);
    syncPlacedObjectUI(res.object || null);
    const stayInPlaceMode = Boolean(customParams?.stayInPlaceMode);
    if (!stayInPlaceMode) {
      if (window.editorMode === "place" && typeof window.setGizmoMode === "function") {
        window.setGizmoMode("translate");
      } else if (res.object?.id) {
        window.attachTransformControlToPlacedObject(res.object.id);
      }
    }
    window.refreshActiveProjectBadge?.();
    await window.pollConsoleLogs?.();
  } else {
    // Roll back the optimistic entry; never leave a phantom object.
    window.placedStudioObjects = (window.placedStudioObjects || []).filter((o) => o.id !== pendingObj.id);
    if (window.selectedStudioObjectId === pendingObj.id) window.selectedStudioObjectId = null;
    window.renderPlaced3DObjectsOnMap();
    window.showStudioToast?.(`Place failed: ${window.studioBackendError(res)}`, true);
  }
  window.renderPlacedList?.();
  return res;
};

window.moveSelectedStudio3DObject = async function (dx = 2.0, dy = 0.0, dz = 2.0) {
  if (!window.guardSingleUnlockedSelection("Move")) return { ok: false };
  const id = window.selectedStudioObjectId || window.placedStudioObjects[window.placedStudioObjects.length - 1]?.id;
  const obj = window.placedStudioObjects.find((o) => o.id === id);
  if (!obj) return { ok: false };
  if (String(obj.id).startsWith("pending_")) {
    window.showStudioToast?.("Object is still being placed — try again in a moment.", true);
    return { ok: false, error: "placing" };
  }
  // B-10: apply + sync inspector/list synchronously, then confirm.
  const prev = { x: obj.x, y: obj.y, z: obj.z };
  obj.x = Number((obj.x + dx).toFixed(3));
  obj.y = Number((obj.y + dy).toFixed(3));
  obj.z = Number((obj.z + dz).toFixed(3));
  syncPlacedObjectUI(obj);
  const res = await postPlacementAction({
    op: "move",
    id: obj.id,
    level: obj.level || window.currentLevel || "l01_escape",
    x: obj.x, y: obj.y, z: obj.z,
  });
  if (res.ok) {
    window.placedStudioObjects = window.mergePlacedObjects(res.objects, res.object);
    window.syncPlacedGroupState(res);
    if (res.changed) window.recordPlacedObjectHistory?.(`Move placed object '${obj.name || obj.id}'`);
    syncPlacedObjectUI(res.object || obj);
    window.refreshActiveProjectBadge?.();
    await window.pollConsoleLogs?.();
  } else {
    Object.assign(obj, prev);
    syncPlacedObjectUI(obj);
    window.showStudioToast?.(`Move failed: ${window.studioBackendError(res)}`, true);
  }
  return res;
};

window.rotateSelectedStudio3DObject = async function (dRot = 45.0, scaleMult = 1.1) {
  if (!window.guardSingleUnlockedSelection("Rotate/scale")) return { ok: false };
  const id = window.selectedStudioObjectId || window.placedStudioObjects[window.placedStudioObjects.length - 1]?.id;
  const obj = window.placedStudioObjects.find((o) => o.id === id);
  if (!obj) return { ok: false };
  if (String(obj.id).startsWith("pending_")) {
    window.showStudioToast?.("Object is still being placed — try again in a moment.", true);
    return { ok: false, error: "placing" };
  }
  // B-10: rotation/scale in the inspector must change with the click.
  const prev = { rot_y: obj.rot_y || 0, scale: obj.scale || 1.0 };
  obj.rot_y = Number((((obj.rot_y || 0) + dRot) % 360).toFixed(2));
  obj.scale = Number(((obj.scale || 1.0) * scaleMult).toFixed(2));
  syncPlacedObjectUI(obj);
  const res = await postPlacementAction({
    op: "rotate_scale",
    id: obj.id,
    level: obj.level || window.currentLevel || "l01_escape",
    rot_y: obj.rot_y,
    scale: obj.scale,
  });
  if (res.ok) {
    window.placedStudioObjects = window.mergePlacedObjects(res.objects, res.object);
    window.syncPlacedGroupState(res);
    if (res.changed) window.recordPlacedObjectHistory?.(`Rotate/scale placed object '${obj.name || obj.id}'`);
    syncPlacedObjectUI(res.object || obj);
    window.refreshActiveProjectBadge?.();
    if (Math.abs((obj.scale || 1) - 1) > 0.0005) {
      window.showStudioToast?.(
        `Scale is now ${obj.scale} (editor-only: the engine spawn has no scale, this object spawns at scale 1 in-game).`,
        true);
    }
    await window.pollConsoleLogs?.();
  } else {
    Object.assign(obj, prev);
    syncPlacedObjectUI(obj);
    window.showStudioToast?.(`Rotate failed: ${window.studioBackendError(res)}`, true);
  }
  return res;
};

window.deleteSelectedStudio3DObject = async function () {
  if (!window.guardSingleUnlockedSelection("Delete")) return { ok: false };
  const id = window.selectedStudioObjectId || window.placedStudioObjects[window.placedStudioObjects.length - 1]?.id;
  if (!id) return { ok: false };
  const res = await postPlacementAction({
    op: "delete",
    id,
    level: window.currentLevel || "l01_escape",
  });
  if (res.ok) {
    window.placedStudioObjects = res.objects || [];
    window.syncPlacedGroupState(res);
    window.recordPlacedObjectHistory?.(`Delete placed object '${id}'`);
    window.selectedStudioObjectId = window.placedStudioObjects[0]?.id || null;
    window.selectedStudioObjectIds =
      window.selectedStudioObjectId ? [window.selectedStudioObjectId] : [];
    window.renderPlaced3DObjectsOnMap();
    window.refreshActiveProjectBadge?.();
    await window.pollConsoleLogs?.();
  } else {
    window.showStudioToast?.(
      `Delete failed: ${window.studioBackendError ? window.studioBackendError(res) : "backend error"}`,
      true);
  }
  window.renderPlacedList?.();
  return res;
};

export {
  postPlacementAction,
  raycastCameraCenterTerrain,
  syncPlacedObjectUI,
};
