/**
 * frontend/modules/static_level_visual.js  (M2.3 slice: static level visual selection)
 *
 * Owns the "select a connected component of static level.geom geometry from a
 * raycaster hit" algorithm for the World tab (read-only inspector for static
 * level geometry). All browser / Three.js / DOM access is injected via opts so
 * the module loads headless under Node. Exposed as
 * `window.createStudioStaticLevelVisual`; the viewport builds one lazy
 * singleton `window.studioStaticLevelVisual` and delegates live to it.
 */
"use strict";

export function createStudioStaticLevelVisual(opts = {}) {
  const {
    getGeomGroups = () => (typeof window !== "undefined" ? window._currentLevelGeomGroups : undefined),
    getTransformControl = () => undefined,
    getMapScene = () => undefined,
    disposeObject3D = () => {},
    getSelectedStudioObjectId = () => undefined,
    setSelectedStudioObjectId = () => {},
    setSelectedStudioObjectIds = () => {},
    renderPlacedList,
    renderPlaced3DObjectsOnMap,
    setSelectedSpawnIndex = () => {},
    setInspectorField = (id, value) => {},
    getSaveSpawnStatusEl = () => undefined,
    getSelectionRingMesh = () => undefined,
    updateUniversalPickCard = () => {},
    getEl = (id) => (typeof document !== "undefined" ? document.getElementById(id) : undefined),
    THREE,
  } = opts;

  let _selectedStaticVisual = null;

  const STATIC_LEVEL_GEOM_READ_ONLY_NOTICE =
    "Read-only: static level.geom geometry is baked into the level and cannot be moved or saved. Use spawns or placed Studio objects for movable content.";

  function applyInspectorTransformFieldsReadOnly(readOnly) {
    const ids = [
      "inspName",
      "inspSection",
      "inspPosX",
      "inspPosY",
      "inspPosZ",
      "inspRotX",
      "inspRotY",
      "inspRotZ",
    ];
    ids.forEach((id) => {
      const el = getEl(id);
      if (el) el.readOnly = readOnly;
    });
  }

  function clearSelectedStaticVisual() {
    if (!_selectedStaticVisual) return;
    const tc = getTransformControl();
    if (tc && tc.object === _selectedStaticVisual.proxyGroup) tc.detach();
    const scene = getMapScene();
    if (scene && _selectedStaticVisual.proxyGroup) scene.remove(_selectedStaticVisual.proxyGroup);
    disposeObject3D(_selectedStaticVisual.proxyGroup);
    _selectedStaticVisual = null;
    applyInspectorTransformFieldsReadOnly(false);
  }

  function getSelectedStaticVisual() {
    return _selectedStaticVisual;
  }

  function selectStaticLevelVisualFromHit(hit) {
    if (!hit || !hit.object || hit.faceIndex === undefined) return false;
    const groupsMeta = getGeomGroups();
    const geom = hit.object.geometry;
    if (!Array.isArray(groupsMeta) || !geom || !geom.index) return false;
    const triIdx3 = hit.faceIndex * 3;
    let foundGroup = null;
    let foundDraw = null;
    let drawIdxInGroup = -1;
    for (let gi = 0; gi < groupsMeta.length; gi++) {
      const g = groupsMeta[gi];
      if (triIdx3 >= g.start && triIdx3 < g.start + g.count) {
        foundGroup = { ...g, groupIndex: gi };
        if (Array.isArray(g.draws)) {
          for (let di = 0; di < g.draws.length; di++) {
            const dr = g.draws[di];
            if (triIdx3 >= dr[0] && triIdx3 < dr[0] + dr[1]) {
              foundDraw = dr;
              drawIdxInGroup = di;
              break;
            }
          }
        }
        break;
      }
    }
    if (!foundGroup) return false;

    const dStart = foundDraw ? foundDraw[0] : foundGroup.start;
    const dCount = foundDraw ? foundDraw[1] : foundGroup.count;
    const posAttr = geom.getAttribute("position");
    const normAttr = geom.getAttribute("normal");
    const uvAttr = geom.getAttribute("uv");
    const idxArr = geom.index.array;

    // Extract the exact connected 3D object component starting from the clicked
    // triangle (merging across UV/normal seams via 5cm spatial quantization,
    // capped at 16m radius from hit.point so long fences/roads stay local).
    const numTris = Math.floor(dCount / 3);
    const clickedLocalTri = Math.floor((triIdx3 - dStart) / 3);
    const vKey = (vi) => `${Math.round(posAttr.getX(vi) * 20)},${Math.round(posAttr.getY(vi) * 20)},${Math.round(posAttr.getZ(vi) * 20)}`;

    let selectedTriIndices = [];
    if (numTris > 0 && clickedLocalTri >= 0 && clickedLocalTri < numTris && numTris <= 25000) {
      const vertToTris = new Map();
      for (let t = 0; t < numTris; t++) {
        const base = dStart + t * 3;
        const k0 = vKey(idxArr[base]);
        const k1 = vKey(idxArr[base + 1]);
        const k2 = vKey(idxArr[base + 2]);
        let l0 = vertToTris.get(k0);
        if (!l0) {
          l0 = [];
          vertToTris.set(k0, l0);
        }
        l0.push(t);
        let l1 = vertToTris.get(k1);
        if (!l1) {
          l1 = [];
          vertToTris.set(k1, l1);
        }
        l1.push(t);
        let l2 = vertToTris.get(k2);
        if (!l2) {
          l2 = [];
          vertToTris.set(k2, l2);
        }
        l2.push(t);
      }
      const visited = new Uint8Array(numTris);
      const queue = [clickedLocalTri];
      visited[clickedLocalTri] = 1;
      const hx = hit.point.x, hy = hit.point.y, hz = hit.point.z;
      const maxDistSq = 16.0 * 16.0;
      while (queue.length > 0 && selectedTriIndices.length < 6000) {
        const curr = queue.pop();
        selectedTriIndices.push(curr);
        const base = dStart + curr * 3;
        const keys = [vKey(idxArr[base]), vKey(idxArr[base + 1]), vKey(idxArr[base + 2])];
        for (let ki = 0; ki < 3; ki++) {
          const nbrs = vertToTris.get(keys[ki]);
          if (!nbrs) continue;
          for (let ni = 0; ni < nbrs.length; ni++) {
            const nb = nbrs[ni];
            if (!visited[nb]) {
              const nbVi = idxArr[dStart + nb * 3];
              const dx = posAttr.getX(nbVi) - hx, dy = posAttr.getY(nbVi) - hy, dz = posAttr.getZ(nbVi) - hz;
              if (dx * dx + dy * dy + dz * dz <= maxDistSq) {
                visited[nb] = 1;
                queue.push(nb);
              }
            }
          }
        }
      }
    }

    let minX = Infinity, minY = Infinity, minZ = Infinity;
    let maxX = -Infinity, maxY = -Infinity, maxZ = -Infinity;
    const vertMap = new Map();
    const subPos = [];
    const subNorm = [];
    const subUv = [];
    const subIdx = [];

    const addVertexIndex = (vi) => {
      let localVi = vertMap.get(vi);
      if (localVi === undefined) {
        localVi = subPos.length / 3;
        vertMap.set(vi, localVi);
        const vx = posAttr.getX(vi), vy = posAttr.getY(vi), vz = posAttr.getZ(vi);
        subPos.push(vx, vy, vz);
        if (normAttr) subNorm.push(normAttr.getX(vi), normAttr.getY(vi), normAttr.getZ(vi));
        if (uvAttr) subUv.push(uvAttr.getX(vi), uvAttr.getY(vi));
        if (vx < minX) minX = vx;
        if (vx > maxX) maxX = vx;
        if (vy < minY) minY = vy;
        if (vy > maxY) maxY = vy;
        if (vz < minZ) minZ = vz;
        if (vz > maxZ) maxZ = vz;
      }
      subIdx.push(localVi);
    };

    if (selectedTriIndices.length > 0) {
      for (let ti = 0; ti < selectedTriIndices.length; ti++) {
        const base = dStart + selectedTriIndices[ti] * 3;
        addVertexIndex(idxArr[base]);
        addVertexIndex(idxArr[base + 1]);
        addVertexIndex(idxArr[base + 2]);
      }
    } else {
      for (let i = dStart; i < dStart + dCount; i++) {
        addVertexIndex(idxArr[i]);
      }
    }
    if (!subPos.length) return false;

    const cx = (minX + maxX) * 0.5;
    const cy = (minY + maxY) * 0.5;
    const cz = (minZ + maxZ) * 0.5;
    const sx = Math.max(0.25, maxX - minX);
    const sy = Math.max(0.25, maxY - minY);
    const sz = Math.max(0.25, maxZ - minZ);

    for (let i = 0; i < subPos.length; i += 3) {
      subPos[i] -= cx;
      subPos[i + 1] -= cy;
      subPos[i + 2] -= cz;
    }

    // Deselect any active Studio placed object or spawn so only this clicked
    // 3D object is selected.
    if (getSelectedStudioObjectId()) {
      setSelectedStudioObjectId(null);
      setSelectedStudioObjectIds([]);
      renderPlacedList?.();
      renderPlaced3DObjectsOnMap?.();
    }
    setSelectedSpawnIndex(-1);

    const boxWire = new THREE.Mesh(
      new THREE.BoxGeometry(sx + 0.08, sy + 0.08, sz + 0.08),
      new THREE.MeshBasicMaterial({
        color: 0x7d8a5f,
        wireframe: true,
        transparent: true,
        opacity: 0.9,
        depthTest: false,
      })
    );
    boxWire.renderOrder = 995;

    const proxyGroup = new THREE.Group();
    proxyGroup.position.set(cx, cy, cz);
    const objName = `level_visual_${(foundGroup.tex || "obj").split("/").pop()}_${drawIdxInGroup >= 0 ? drawIdxInGroup : foundGroup.groupIndex}`;
    const triCount = Math.round(subIdx.length / 3);
    proxyGroup.userData = {
      isStaticLevelVisual: true,
      name: objName,
      tex: foundGroup.tex || "unknown",
      dStart,
      dCount,
      triangles: triCount,
      bboxSize: [sx, sy, sz],
    };
    proxyGroup.add(boxWire);
    const scene = getMapScene();
    if (scene) scene.add(proxyGroup);

    _selectedStaticVisual = {
      proxyGroup,
      name: objName,
      tex: foundGroup.tex || "unknown",
      dStart,
      dCount,
      triangles: triCount,
      bboxSize: [sx, sy, sz],
    };

    applyInspectorTransformFieldsReadOnly(true);
    setInspectorField("inspName", objName);
    setInspectorField("inspSection", "static_level_visual");
    setInspectorField("inspVisual", `textures/${foundGroup.tex}.dds`);
    setInspectorField("inspPosX", Number(cx.toFixed(2)));
    setInspectorField("inspPosY", Number(cy.toFixed(2)));
    setInspectorField("inspPosZ", Number(cz.toFixed(2)));
    setInspectorField("inspRotX", 0);
    setInspectorField("inspRotY", 0);
    setInspectorField("inspRotZ", 0);

    const statusEl = getSaveSpawnStatusEl();
    if (statusEl) {
      statusEl.style.color = "var(--text-muted)";
      statusEl.textContent = STATIC_LEVEL_GEOM_READ_ONLY_NOTICE;
    }

    updateUniversalPickCard(
      "STATIC LEVEL GEOMETRY (read-only)",
      `${cx.toFixed(2)}, ${cy.toFixed(2)}, ${cz.toFixed(2)}`,
      `${objName} [${foundGroup.tex}]`,
      `${STATIC_LEVEL_GEOM_READ_ONLY_NOTICE} Tris: ${triCount}; size ${sx.toFixed(1)} x ${sy.toFixed(1)} x ${sz.toFixed(1)} m; texture ${foundGroup.tex}.dds.`,
      {
        type: "static_level_visual",
        name: objName,
        texture: foundGroup.tex,
        triangles: triCount,
        center: [Number(cx.toFixed(2)), Number(cy.toFixed(2)), Number(cz.toFixed(2))],
        dimensions_m: [Number(sx.toFixed(2)), Number(sy.toFixed(2)), Number(sz.toFixed(2))],
      }
    );

    const ring = getSelectionRingMesh();
    if (ring) {
      ring.position.set(cx, minY + 0.08, cz);
      ring.visible = true;
    }
    const tc = getTransformControl();
    if (tc) tc.detach();
    return true;
  }

  return {
    selectStaticLevelVisualFromHit,
    clearSelectedStaticVisual,
    getSelectedStaticVisual,
    applyInspectorTransformFieldsReadOnly,
  };
}

if (typeof window !== "undefined") {
  window.createStudioStaticLevelVisual = createStudioStaticLevelVisual;
}
