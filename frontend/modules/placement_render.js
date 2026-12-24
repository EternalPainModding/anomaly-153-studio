/** frontend/modules/placement_render.js (M2.3 placement split)
 * 3D viewport rendering of placed objects: ground ring/direction cone,
 * fallback cage, role placeholder sprite, real .OGF model load, and the
 * frame-selection camera fit. All Three.js/DOM access via `window.*`.
 */
"use strict";

function placedSharedAssets(THREE) {
  const ringGeom = new THREE.RingGeometry(0.45, 0.68, 28);
  ringGeom.rotateX(-Math.PI / 2);
  const dirGeom = new THREE.ConeGeometry(0.14, 0.38, 8);
  dirGeom.rotateX(Math.PI / 2);
  const mk = (params) => {
    const { line, ...rest } = params;
    const m = line ? new THREE.LineBasicMaterial(rest) : new THREE.MeshBasicMaterial(rest);
    m.userData = { shared: true };
    return m;
  };
  [ringGeom, dirGeom].forEach((g) => { g.userData = { shared: true }; });
  const cageGeom = new THREE.EdgesGeometry(new THREE.BoxGeometry(0.75, 1.2, 0.75));
  cageGeom.userData = { shared: true };
  return {
    ringGeom,
    dirGeom,
    cageGeom,
    ringMat: mk({ color: 0x8ab8b8, side: THREE.DoubleSide, depthTest: false, transparent: true, opacity: 0.7 }),
    ringMatSel: mk({ color: 0xc58a3a, side: THREE.DoubleSide, depthTest: false, transparent: true, opacity: 0.95 }),
    dirMat: mk({ color: 0x8ab8b8, depthTest: false }),
    dirMatSel: mk({ color: 0x7d8a5f, depthTest: false }),
    cageMat: mk({ line: true, color: 0x8ab8b8, transparent: true, opacity: 0.25 }),
    cageMatSel: mk({ line: true, color: 0xc58a3a, transparent: true, opacity: 0.95, depthTest: false }),
    cageMatHidden: mk({ line: true, color: 0x8ab8b8, transparent: true, opacity: 0.0 }),
    cageMatSelLoaded: mk({ line: true, color: 0xc58a3a, transparent: true, opacity: 0.95, depthTest: false }),
    // Paket AC: non-primary multi-selected objects get their own colour
    // (violet) instead of looking unselected -- only the primary (green)
    // carries the gizmo/inspector.
    ringMatMulti: mk({ color: 0xa9b287, side: THREE.DoubleSide, depthTest: false, transparent: true, opacity: 0.95 }),
    dirMatMulti: mk({ color: 0xa9b287, depthTest: false }),
    cageMatMulti: mk({ line: true, color: 0xa9b287, transparent: true, opacity: 0.5 }),
    cageMatMultiLoaded: mk({ line: true, color: 0xa9b287, transparent: true, opacity: 0.6 }),
    ringMatLocked: mk({ color: 0x777873, side: THREE.DoubleSide, depthTest: false, transparent: true, opacity: 0.8 }),
    dirMatLocked: mk({ color: 0x777873, depthTest: false }),
    cageMatLocked: mk({ line: true, color: 0x777873, transparent: true, opacity: 0.35 }),
  };
}

function placedRoleLabel(o) {
  const s = `${o.role || ""} ${o.category || ""} ${o.section || ""} ${o.name || ""}`.toLowerCase();
  if (s.includes("trader")) return "NPC · Trader";
  if (s.includes("mechanic")) return "NPC · Mechanic";
  if (s.includes("guard")) return "NPC · Guard";
  if (s.includes("patrol")) return "NPC · Patrol";
  if (s.includes("campfire")) return "Campfire";
  if (s.includes("personal_box") || s.includes("inventory_box") || s.includes("stash")) return "Personal stash";
  if (s.includes("sleep")) return "Sleeping place";
  if (s.includes("workbench") || s.includes("toolkit")) return "Workbench";
  if ((o.category || "") === "npc" || s.includes("stalker")) return "NPC · Stalker";
  return (o.category || "Item").replace(/^./, (c) => c.toUpperCase());
}

function placedLabelSprite(THREE, text) {
  const canvas = document.createElement("canvas");
  canvas.width = 512; canvas.height = 96;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "rgba(41,45,48,0.88)";
  ctx.fillRect(0, 0, 512, 96);
  ctx.strokeStyle = "#c58a3a"; ctx.lineWidth = 6;
  ctx.strokeRect(3, 3, 506, 90);
  ctx.fillStyle = "#f2ede3";
  ctx.font = "bold 40px sans-serif";
  ctx.textAlign = "center"; ctx.textBaseline = "middle";
  ctx.fillText(text, 256, 50, 480);
  const tex = new THREE.CanvasTexture(canvas);
  const spr = new THREE.Sprite(new THREE.SpriteMaterial(
    { map: tex, depthTest: false, transparent: true }));
  spr.scale.set(1.7, 0.32, 1);
  spr.renderOrder = 995;
  return spr;
}

function buildPlacedPlaceholder(THREE, o) {
  const label = placedRoleLabel(o);
  const g = new THREE.Group();
  g.name = "PlacedPlaceholder";
  const mat = (c) => new THREE.MeshBasicMaterial({ color: c });
  const olive = mat(0x51583b), petrol = mat(0x174b50),
    amber = mat(0xc58a3a), concrete = mat(0x777873),
    graphite = mat(0x292d30);
  const add = (geom, material, x, y, z, rx, ry, rz) => {
    const m = new THREE.Mesh(geom, material);
    m.position.set(x, y, z);
    if (rx) m.rotation.x = rx;
    if (ry) m.rotation.y = ry;
    if (rz) m.rotation.z = rz;
    m.userData = { studioObjectId: o.id, placedObject: o };
    g.add(m); return m;
  };
  if (label.startsWith("NPC")) {
    // Humanoid silhouette ~1.8 m: legs, torso, arms, head, backpack.
    add(new THREE.BoxGeometry(0.18, 0.8, 0.22), graphite, -0.13, 0.4, 0);
    add(new THREE.BoxGeometry(0.18, 0.8, 0.22), graphite, 0.13, 0.4, 0);
    add(new THREE.BoxGeometry(0.52, 0.68, 0.3), olive, 0, 1.14, 0);
    add(new THREE.BoxGeometry(0.14, 0.62, 0.18), olive, -0.36, 1.12, 0, 0, 0, 0.12);
    add(new THREE.BoxGeometry(0.14, 0.62, 0.18), olive, 0.36, 1.12, 0, 0, 0, -0.12);
    add(new THREE.SphereGeometry(0.17, 12, 10), concrete, 0, 1.66, 0);
    add(new THREE.ConeGeometry(0.21, 0.3, 12), petrol, 0, 1.82, 0);
    add(new THREE.BoxGeometry(0.42, 0.55, 0.2), petrol, 0, 1.18, -0.26);
    add(new THREE.BoxGeometry(0.56, 0.1, 0.34), amber, 0, 1.46, 0);
  } else if (label === "Campfire") {
    for (let i = 0; i < 5; i++) {
      const a = (i / 5) * Math.PI * 2;
      add(new THREE.CylinderGeometry(0.05, 0.05, 0.9, 6), graphite,
        Math.cos(a) * 0.22, 0.1, Math.sin(a) * 0.22,
        Math.PI / 2.4, 0, a);
    }
    add(new THREE.ConeGeometry(0.34, 0.95, 10),
      new THREE.MeshBasicMaterial({ color: 0xc58a3a, transparent: true, opacity: 0.9 }),
      0, 0.62, 0);
    add(new THREE.ConeGeometry(0.18, 0.6, 10),
      new THREE.MeshBasicMaterial({ color: 0xf2c14e, transparent: true, opacity: 0.95 }),
      0, 0.55, 0);
  } else if (label === "Sleeping place") {
    add(new THREE.BoxGeometry(0.75, 0.18, 2.0), petrol, 0, 0.1, 0);
    add(new THREE.BoxGeometry(0.6, 0.14, 0.45), concrete, 0, 0.16, -0.72);
    add(new THREE.BoxGeometry(0.78, 0.06, 0.5), amber, 0, 0.2, 0.55);
  } else if (label === "Workbench") {
    add(new THREE.BoxGeometry(1.5, 0.12, 0.8), concrete, 0, 0.82, 0);
    [[-0.65, -0.3], [0.65, -0.3], [-0.65, 0.3], [0.65, 0.3]].forEach(([x, z]) =>
      add(new THREE.BoxGeometry(0.1, 0.82, 0.1), graphite, x, 0.41, z));
    add(new THREE.BoxGeometry(0.55, 0.28, 0.4), amber, 0.25, 1.02, 0);
  } else {
    // Stash / generic item: solid crate with amber lid stripe.
    add(new THREE.BoxGeometry(0.85, 0.6, 0.65), olive, 0, 0.3, 0);
    add(new THREE.BoxGeometry(0.9, 0.12, 0.7), petrol, 0, 0.66, 0);
    add(new THREE.BoxGeometry(0.92, 0.08, 0.18), amber, 0, 0.45, 0);
  }
  const spr = placedLabelSprite(THREE, label);
  spr.position.y = label.startsWith("NPC") ? 2.2 : 1.15;
  spr.userData = { studioObjectId: o.id, placedObject: o };
  g.add(spr);
  g.traverse((c) => { c.userData = { studioObjectId: o.id, placedObject: o }; });
  return g;
}

window.buildPlacedPlaceholder = buildPlacedPlaceholder;
window.placedRoleLabel = placedRoleLabel;

window.renderPlaced3DObjectsOnMap = renderPlaced3DObjectsOnMap;
function renderPlaced3DObjectsOnMap() {
  window.refreshPlacedEntityListDropdown();
  const scene = window.mapScene;
  const THREE = window.THREE;
  if (!scene || !THREE) return;
  if (window.transformControl && window.transformControl.object?.userData?.studioObjectId) {
    window.transformControl.detach();
  }
  if (window.studioPlacementGroup3D) {
    scene.remove(window.studioPlacementGroup3D);
    window.disposeStudioObject3D?.(window.studioPlacementGroup3D);
  }
  window.studioPlacementGroup3D = new THREE.Group();
  window.studioPlacementGroup3D.name = "StudioPlacedObjects3D";

  // Paket N: hidden groups leave the 3D viewport (they stay in the list
  // above and in exports), on top of the layer filter.
  const filtered = window.filteredPlacedObjects();
  const wire3d = window.StudioQuestWire;
  const shownIn3D = wire3d
    ? wire3d.placedObjectsShownIn3D(
        window.placedFilterState().hideNonMatching
          ? filtered : (window.placedStudioObjects || []),
        window.placedGroupState || {})
    : (window.placedFilterState().hideNonMatching
        ? filtered : (window.placedStudioObjects || []));
  const selectedIdSet = new Set(window.effectiveSelectedPlacedIds());
  const multiSelected = selectedIdSet.size > 1;
  shownIn3D.forEach((o) => {
    const isSel = o.id === window.selectedStudioObjectId;
    const isMulti = !isSel && selectedIdSet.has(o.id);
    const g = new THREE.Group();
    g.position.set(o.x || 0, o.y || 0, o.z || 0);
    g.rotation.y = ((o.rot_y || 0) * Math.PI) / 180;
    const sc = o.scale || 1.0;
    g.scale.set(sc, sc, sc);
    g.userData = { studioObjectId: o.id, placedObject: o };

    // 1. SDK Ground Ring + Facing Direction Cone (shared geom/materials)
    const shared = placedSharedAssets(THREE);
    const isLocked = window.isPlacedLockedUI(o);
    const ringMesh = new THREE.Mesh(
      shared.ringGeom,
      isSel ? shared.ringMatSel
        : isMulti ? shared.ringMatMulti
        : isLocked ? shared.ringMatLocked : shared.ringMat);
    ringMesh.position.y = 0.03;
    ringMesh.renderOrder = 990;
    ringMesh.userData = { studioObjectId: o.id, placedObject: o };
    g.add(ringMesh);

    const dirMesh = new THREE.Mesh(
      shared.dirGeom,
      isSel ? shared.dirMatSel
        : isMulti ? shared.dirMatMulti
        : isLocked ? shared.dirMatLocked : shared.dirMat);
    dirMesh.position.set(0, 0.08, 0.78);
    dirMesh.renderOrder = 991;
    dirMesh.userData = { studioObjectId: o.id, placedObject: o };
    g.add(dirMesh);

    // 2. Fallback wireframe cage (shown immediately and kept as subtle selection bounds)
    const fallbackCage = new THREE.LineSegments(
      shared.cageGeom,
      isSel ? shared.cageMatSel
        : isMulti ? shared.cageMatMulti
        : isLocked ? shared.cageMatLocked : shared.cageMat);
    fallbackCage.position.y = 0.6;
    fallbackCage.userData = { studioObjectId: o.id, placedObject: o };
    g.add(fallbackCage);

    // 2b. Visible role placeholder until the real mesh loads;
    // kept (with label) when the mesh is missing from mounted data.
    const placeholder = window.buildPlacedPlaceholder(THREE, o);
    g.add(placeholder);

    // 3. Load and attach the REAL 3D .OGF Model + DDS Texture from VFS!
    const meshPath = (o.mesh || "").replace(/\\/g, "/");
    if (meshPath && typeof window.fetchOgfCached === "function" && typeof window.createThreeObjectFromOgfData === "function") {
      const placedLevel = o.level || window.currentLevel || "l01_escape";
      const placedModelFailed = () => {
        // Paket AR: placed objects silently stayed wireframe cages when
        // their model failed. Once per level, not per object.
        if (window._placedModelToastLevel !== placedLevel) {
          window._placedModelToastLevel = placedLevel;
          window.showStudioToast?.(
            "Some placed-object models failed to load -- affected " +
            "objects show a wireframe cage placeholder. See console.",
            true);
        }
      };
      window.fetchOgfCached(meshPath, placedLevel).then((data) => {
        if (!data || data.error) { placedModelFailed(); return; }
        const ogfObj = window.createThreeObjectFromOgfData(data, o.level || window.currentLevel || "l01_escape", true, false);
        ogfObj.userData = { ...ogfObj.userData, studioObjectId: o.id, placedObject: o };
        ogfObj.traverse((child) => {
          // traverse includes ogfObj itself: merge, never replace,
          // or invisibleVisual is lost before the check below.
          child.userData = { ...child.userData, studioObjectId: o.id, placedObject: o };
        });
        if (ogfObj.userData.invisibleVisual) {
          // Engine-invisible visual (glow texture): keep the role
          // placeholder so the placed object stays visible/selectable.
          window.disposeStudioObject3D?.(ogfObj);
        } else {
          g.add(ogfObj);
          g.remove(placeholder);
          window.disposeStudioObject3D?.(placeholder);
        }
        window.toggleMapLayers?.(); // wireframe/plain also for late OGFs
        // Adjust selection box to fit real OGF bounding box
        const box = new THREE.Box3().setFromObject(ogfObj);
        if (!box.isEmpty()) {
          const sz = new THREE.Vector3();
          const center = new THREE.Vector3();
          box.getSize(sz);
          box.getCenter(center);
          g.worldToLocal(center);
          fallbackCage.scale.set(
            Math.max(sz.x, 0.35) / 0.75,
            Math.max(sz.y, 0.35) / 1.2,
            Math.max(sz.z, 0.35) / 0.75
          );
          fallbackCage.position.copy(center);
          fallbackCage.material = isSel ? shared.cageMatSelLoaded
            : isMulti ? shared.cageMatMultiLoaded : shared.cageMatHidden;
        }
      }).catch((err) => {
        console.warn("Placed-object model failed:", meshPath, err);
        placedModelFailed();
      });
    }

    window.studioPlacementGroup3D.add(g);

    // No gizmo for a locked primary or a multi-selection:
    // dragging would move one object the user did not single out
    // (or one the backend refuses to move).
    if (isSel && !multiSelected && !isPlacedLockedUI(o)
        && window.transformControl && window.editorMode !== "place") {
      window.transformControl.attach(g);
    }
  });
  scene.add(window.studioPlacementGroup3D);
}
window.renderPlaced3DObjectsOnMap = renderPlaced3DObjectsOnMap;

window.framePlacedSelection = framePlacedSelection;
function framePlacedSelection(primaryObj) {
  if (!window.mapControls || !window.mapCamera) return;
  const THREE = window.THREE;
  const ids = new Set(window.effectiveSelectedPlacedIds());
  const sel = (window.placedStudioObjects || [])
    .filter((o) => ids.has(o.id)
      && [o.x, o.y, o.z].every(Number.isFinite));
  const objs = sel.length ? sel : (primaryObj ? [primaryObj] : []);
  if (!objs.length) return;
  let center = null;
  let radius = 0;
  if (THREE && window.studioPlacementGroup3D) {
    const box = new THREE.Box3();
    const tmp = new THREE.Box3();
    objs.forEach((o) => {
      const g = window.studioPlacementGroup3D.children
        .find((c) => c.userData?.studioObjectId === o.id);
      if (!g) return;
      g.children.forEach((child) => {
        if (!child.isGroup) return;
        child.traverse((m) => {
          if (!m.isMesh) return;
          tmp.setFromObject(m);
          if (!tmp.isEmpty()) box.union(tmp);
        });
      });
    });
    if (!box.isEmpty()) {
      center = box.getCenter(new THREE.Vector3());
      radius = box.getSize(new THREE.Vector3()).length() / 2;
    }
  }
  if (!center) {
    const xs = objs.map((o) => o.x), ys = objs.map((o) => o.y),
      zs = objs.map((o) => o.z);
    center = new THREE.Vector3(
      (Math.min(...xs) + Math.max(...xs)) / 2,
      (Math.min(...ys) + Math.max(...ys)) / 2 + 0.8,
      (Math.min(...zs) + Math.max(...zs)) / 2);
    radius = Math.max(0.6, Math.hypot(
      Math.max(...xs) - Math.min(...xs),
      Math.max(...zs) - Math.min(...zs)) / 2 + 0.6);
  }
  const cam = window.mapCamera;
  const vFov = THREE.MathUtils.degToRad(cam.fov || 60);
  const hFov = 2 * Math.atan(Math.tan(vFov / 2) * (cam.aspect || 1.6));
  const fit = radius / Math.sin(Math.min(vFov, hFov) / 2);
  const dist = Math.min(600, Math.max(4.2, fit * 1.35));
  const dir = cam.position.clone()
    .sub(window.mapControls.target);
  if (dir.lengthSq() < 0.01) dir.set(1, 0.7, 1);
  dir.normalize();
  if (dir.y < 0.32) { dir.y = 0.32; dir.normalize(); }
  window.mapControls.target.copy(center);
  cam.position.copy(center).addScaledVector(dir, dist);
  window.mapControls.update();
  return { center: center.toArray(), radius, distance: dist };
};

export {
  placedSharedAssets,
  placedRoleLabel,
  placedLabelSprite,
  buildPlacedPlaceholder,
  renderPlaced3DObjectsOnMap,
  framePlacedSelection,
};
