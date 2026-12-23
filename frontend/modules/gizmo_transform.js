/** frontend/modules/gizmo_transform.js (M2.3 slice: extract gizmo/normal/ground helpers from map_viewport.js)
 * Plain ES module.  All browser/3D access is injected via options, so the
 * module loads and is exercised for real headless under Node with a fake
 * window + THREE stub.  Extracted verbatim (behaviour-wise) from
 * frontend/modules/map_viewport.js lines 2505-2657.
 */
export function createStudioGizmoTransform(opts = {}) {
  const {
    THREE = typeof window !== 'undefined' ? window.THREE : undefined,
    getTransformControl = () => null,
    getEditorMode = () => 'translate',
    setEditorMode = () => {},
    getSelectedSpawnIndex = () => -1,
    selectSpawn = () => {},
    getSelectedStudioObjectId = () => null,
    getStudioPlacementGroup3D = () => null,
    onGizmoModeChanged = () => {},
    getElementById = (id) => (typeof document !== 'undefined' && document)
      ? document.getElementById(id)
      : undefined,
    getCformMeshes = () => [],
    fetchFn = typeof fetch !== 'undefined' ? fetch : undefined,
    RAD2DEG = 180 / Math.PI,
  } = opts;

  let sdkAxisLock = 'XYZ';
  let editorMode = getEditorMode();

  function applySdkAxisLock(axisMode) {
    sdkAxisLock = axisMode || 'XYZ';
    if (typeof window !== 'undefined') window._sdkAxisLock = sdkAxisLock;
    const tc = getTransformControl();
    if (!tc) return;
    tc.showX = sdkAxisLock.includes('X');
    tc.showY = sdkAxisLock.includes('Y');
    tc.showZ = sdkAxisLock.includes('Z');
  }

  function alignSpawnRotationToNormal(sp, normalVec) {
    if (!normalVec || !sp) return;
    const up = new THREE.Vector3(0, 1, 0);
    const n = normalVec.clone().normalize();
    if (n.y < 0) n.negate();
    const q = new THREE.Quaternion().setFromUnitVectors(up, n);
    const yaw = (sp.rotation && sp.rotation[1]) ? sp.rotation[1] : 0;
    const qYaw = new THREE.Quaternion().setFromAxisAngle(up, yaw);
    q.multiply(qYaw);
    const eul = new THREE.Euler().setFromQuaternion(q, 'YXZ');
    sp.rotation = sp.angle = [Number(eul.x.toFixed(3)), Number(eul.y.toFixed(3)), Number(eul.z.toFixed(3))];
    const rx = getElementById('inspRotX'), ry = getElementById('inspRotY'), rz = getElementById('inspRotZ');
    if (rx) rx.value = Number((sp.rotation[0] * RAD2DEG).toFixed(1));
    if (ry) ry.value = Number((sp.rotation[1] * RAD2DEG).toFixed(1));
    if (rz) rz.value = Number((sp.rotation[2] * RAD2DEG).toFixed(1));
  }

  function applyGizmoScaleAxisPolicy() {
    const tc = getTransformControl();
    if (!tc || tc.getMode() !== 'scale') return;
    const obj = tc.object;
    const uniformPlaced = Boolean(obj?.userData?.studioObjectId);
    tc.showX = true;
    tc.showY = !uniformPlaced;
    tc.showZ = !uniformPlaced;
  }

  function reattachActiveObjectToGizmo() {
    const tc = getTransformControl();
    if (!tc || editorMode === 'place') return;
    if (tc.object) {
      applyGizmoScaleAxisPolicy();
      return;
    }
    if (getSelectedStudioObjectId() && getStudioPlacementGroup3D()) {
      const g = getStudioPlacementGroup3D().children.find(
        (c) => c.userData?.studioObjectId === getSelectedStudioObjectId()
      );
      if (g) { tc.attach(g); return; }
    }
    if (getSelectedSpawnIndex() >= 0) {
      selectSpawn(getSelectedSpawnIndex(), false);
    }
  }

  function setGizmoMode(mode) {
    editorMode = mode;
    setEditorMode(mode);
    if (typeof onGizmoModeChanged === 'function') onGizmoModeChanged(mode);
    ['btnModeSelect', 'btnModeRotate', 'btnModeScale', 'btnModePlace'].forEach((id) => {
      const el = getElementById(id);
      if (el) el.classList.remove('btn-primary');
    });
    const tc = getTransformControl();
    if (!tc) return;
    if (mode === 'translate') {
      getElementById('btnModeSelect')?.classList.add('btn-primary');
      tc.setMode('translate');
      applySdkAxisLock(sdkAxisLock);
      reattachActiveObjectToGizmo();
      tc.showX = true;
      tc.showY = true;
      tc.showZ = true;
    } else if (mode === 'rotate') {
      getElementById('btnModeRotate')?.classList.add('btn-primary');
      tc.setMode('rotate');
      applySdkAxisLock(sdkAxisLock);
      reattachActiveObjectToGizmo();
      tc.showX = true;
      tc.showY = true;
      tc.showZ = true;
    } else if (mode === 'scale') {
      getElementById('btnModeScale')?.classList.add('btn-primary');
      tc.setMode('scale');
      applySdkAxisLock(sdkAxisLock);
      reattachActiveObjectToGizmo();
      applyGizmoScaleAxisPolicy();
    } else if (mode === 'place') {
      getElementById('btnModePlace')?.classList.add('btn-primary');
      tc.detach();
    }
  }

  function raycastGroundAt(x, y, z, includeStatic = true) {
    const meshes = getCformMeshes();
    const targets = [];
    if (meshes[0]) targets.push(meshes[0]);
    if (includeStatic && meshes[1]) targets.push(meshes[1]);
    if (includeStatic && meshes[2]) targets.push(meshes[2]);
    if (targets.length === 0) return null;
    const curY = Number.isFinite(y) ? y : 50.0;
    const downDir = new THREE.Vector3(0, -1, 0);
    const ray = new THREE.Raycaster(new THREE.Vector3(x, curY + 120.0, z), downDir, 0.01, 500.0);
    ray.firstHitOnly = false;
    const hits = ray.intersectObjects(targets, false);
    if (!hits || hits.length === 0) return null;
    const belowHits = hits.filter((h) => h.point && h.point.y <= curY + 0.45);
    if (belowHits.length > 0) {
      belowHits.sort((a, b) => b.point.y - a.point.y);
      return belowHits[0];
    }
    const sortedAsc = hits.slice().sort((a, b) => a.point.y - b.point.y);
    return sortedAsc[0];
  }

  function alignThreeObjectToNormal(threeObj, normalVec, yawRad) {
    if (!threeObj || !normalVec) return;
    const up = new THREE.Vector3(0, 1, 0);
    const n = normalVec.clone().normalize();
    if (n.y < 0) n.negate();
    const q = new THREE.Quaternion().setFromUnitVectors(up, n);
    const qYaw = new THREE.Quaternion().setFromAxisAngle(up, yawRad || 0);
    q.multiply(qYaw);
    threeObj.quaternion.copy(q);
  }

  const AI_NODE_SNAP_MAX_DIST = 10.0;

  async function fetchAiNodeSnap(level, x, y, z) {
    const res = await fetchFn(`/api/nearest_ai_node/${encodeURIComponent(level)}?x=${x}&y=${y}&z=${z}`);
    const data = await res.json().catch(() => ({}));
    if (!res.ok || data.error) {
      throw new Error(data.error || `nearest AI node request failed (HTTP ${res.status})`);
    }
    const pos = data.node_pos;
    if (!Array.isArray(pos) || pos.length !== 3 || !pos.every(Number.isFinite)
        || !Number.isFinite(data.distance)) {
      throw new Error('nearest AI node response has no usable node position');
    }
    if (data.distance > AI_NODE_SNAP_MAX_DIST) {
      throw new Error(`nearest AI node is ${data.distance.toFixed(1)}m away (limit ${AI_NODE_SNAP_MAX_DIST}m) -- selection is off the navmesh, nothing moved`);
    }
    return { x: pos[0], y: pos[1], z: pos[2], distance: data.distance, lvid: data.level_vertex_id };
  }

  return {
    applySdkAxisLock,
    alignSpawnRotationToNormal,
    applyGizmoScaleAxisPolicy,
    reattachActiveObjectToGizmo,
    setGizmoMode,
    raycastGroundAt,
    alignThreeObjectToNormal,
    fetchAiNodeSnap,
    getSdkAxisLock: () => sdkAxisLock,
    getEditorMode: () => editorMode,
    AI_NODE_SNAP_MAX_DIST,
  };
}
