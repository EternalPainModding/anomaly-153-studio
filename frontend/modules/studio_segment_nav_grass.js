/**
 * Anomaly 1.5.3 Studio — Segment Nav 3D Grass Toggle
 *
 * Extracted from `frontend/studio_segment_nav.js` (whole-file M2.3 split).
 *
 * Owns the real detail textures / 3D grass live toggle:
 * `toggleRealTexturesAndGrass(forceState)` (fetches `/api/level_details/<level>`,
 * builds crossed-billboard grass tufts from `level.details` +
 * `build_details.dds`, honest revert-on-failure) and
 * `injectGrassToggleUI()` (toolbar button + layer-menu checkbox).
 *
 * All browser/Three.js/DOM access goes through injected globals
 * (`window.showStudioToast`, `getThreeTexture`, `window.currentLevel`,
 * `cformMeshes`, `mapScene`, `THREE`) so the module loads headless under
 * Node. English (EN) only.
 */

// Persistent toggle state (mirrors the former module-level globals).
window._realTexturesEnabled = false;
window._grass3DGroup = null;
window._grassLoadedForLevel = null;
window._grassToggleSeq = 0;

function syncRealTexToggleUI() {
  const btn = document.getElementById("btnToggleRealGrassTex");
  const chk = document.getElementById("chkRealGrassDetails");
  if (btn) {
    btn.style.background = window._realTexturesEnabled ? "#7d8a5f" : "#3b4044";
    btn.style.borderColor = window._realTexturesEnabled ? "#a9b287" : "#777873";
    btn.innerHTML = window._realTexturesEnabled
      ? "3D Grass (level.details): ON"
      : "3D Grass (level.details): OFF";
  }
  if (chk) chk.checked = window._realTexturesEnabled;
}

export async function toggleRealTexturesAndGrass(forceState) {
  window._realTexturesEnabled = (typeof forceState === "boolean") ? forceState : !window._realTexturesEnabled;
  // Sequence token: a slow fetch must not resurrect grass after the
  // user toggled OFF again or switched levels mid-load.
  const seq = ++window._grassToggleSeq;
  const lvl = (typeof currentLevel !== "undefined" && currentLevel) ? currentLevel : "l01_escape";
  syncRealTexToggleUI();

  // 1. Keep authentic 5-group building DDS textures (briks_br2, wood_walls8, roof_schiffer_01, mtl_rja_01, crete_beton_lom)
  // and toggle between the full-level shaders.xr terrain_splat map (Satellite) and close-up ground_grass_02 detail map!
  if (typeof cformMeshes !== "undefined" && cformMeshes && cformMeshes[0] && cformMeshes[0].material) {
    if (window._cformSplatUVAttr) {
      cformMeshes[0].geometry.setAttribute("uv", window._cformSplatUVAttr);
      cformMeshes[0].geometry.attributes.uv.needsUpdate = true;
    }
    if (window._currentTerrainSplatTex) {
      cformMeshes[0].material.map = window._currentTerrainSplatTex;
    }
    // Never use vertexColors on terrain (cform vertex colors have per-vertex lighting variations that look blotchy);
    // instead slightly warm/saturate material.color in Detail+Grass mode so 3D grass + splat terrain look natural and distinct!
    cformMeshes[0].material.vertexColors = false;
    cformMeshes[0].material.color.setHex(window._realTexturesEnabled ? 0xe9e7de : 0xffffff);
    cformMeshes[0].material.needsUpdate = true;
  }

  // 2. Toggle or build 3D Instanced Grass from level.details + build_details.dds
  if (!window._realTexturesEnabled) {
    if (window._grass3DGroup) window._grass3DGroup.visible = false;
    return;
  }

  if (window._grass3DGroup && window._grassLoadedForLevel === lvl) {
    window._grass3DGroup.visible = true;
    return;
  }

  if (typeof mapScene === "undefined" || !mapScene || typeof THREE === "undefined") {
    // Paket AO: was console-only -- the toggle flipped back OFF
    // with no explanation.
    console.warn("Real textures/grass: 3D map not initialized yet");
    window._realTexturesEnabled = false;
    syncRealTexToggleUI();
    if (typeof showStudioToast === "function") {
      showStudioToast("3D Grass",
        "Not enabled: the 3D map is not initialized yet -- "
        + "load a level first, then toggle again.", true);
    }
    return;
  }
  if (window._grass3DGroup) {
    mapScene.remove(window._grass3DGroup);
    window._grass3DGroup = null;
  }

  const revertOnFailure = (why) => {
    // Honest state: if grass cannot load, the toggle goes back OFF
    // instead of showing ON while nothing changed (next click retries
    // instead of toggling off a mode that never turned on).
    if (seq !== window._grassToggleSeq) return;
    console.warn("Real textures/grass not enabled:", why);
    window._realTexturesEnabled = false;
    syncRealTexToggleUI();
    // Paket AO: the revert was console-only; name the reason.
    if (typeof showStudioToast === "function") {
      showStudioToast("3D Grass",
        `Not enabled (${why}) -- toggle is OFF again; `
        + "click it to retry.", true);
    }
  };
  try {
    const resp = await fetch(`/api/level_details/${encodeURIComponent(lvl)}?max_instances=22000`);
    const data = await resp.json().catch(() => null);
    if (!resp.ok && !(data && (data.message || data.error))) {
      revertOnFailure(`HTTP ${resp.status}`);
      return;
    }
    if (seq !== window._grassToggleSeq || !window._realTexturesEnabled) return;
    if ((typeof currentLevel !== "undefined" && currentLevel) && currentLevel !== lvl) return;
    if (!data || !data.ok || !data.positions || !data.positions.length) {
      revertOnFailure((data && (data.message || data.error))
        || "no level.details data for " + lvl);
      return;
    }

    const atlasTex = (typeof getThreeTexture === "function")
      ? getThreeTexture(data.atlas_texture || "build_details", lvl)
      : null;

    // Build crossed-billboard grass tuft geometry with UVs mapped to the first detail mesh in build_details.dds
    const dm = (data.meshes && data.meshes[0]) ? data.meshes[0] : null;
    let uMin = 0.0, uMax = 0.078, vMin = 0.190, vMax = 0.253;
    if (dm && dm.uvs && dm.uvs.length >= 4) {
      const us = [], vs = [];
      for (let i = 0; i < dm.uvs.length; i += 2) {
        us.push(dm.uvs[i]);
        vs.push(dm.uvs[i + 1]);
      }
      uMin = Math.min(...us); uMax = Math.max(...us);
      vMin = Math.min(...vs); vMax = Math.max(...vs);
    }

    const tuftGeom = new THREE.BufferGeometry();
    // getThreeTexture sets flipY=false (DirectX v=0 = image top), so
    // UVs are used as-is: bottom vertex -> vMax, top vertex -> vMin.
    // The old 1.0-v pre-flip sampled the mirrored atlas region.
    const hw = 0.85, hh = 1.05;
    const glVBottom = vMax;
    const glVTop    = vMin;
    const verts = new Float32Array([
      // Plane 1 (X)
      -hw, 0,  0,   hw, 0,  0,   hw, hh,  0,  -hw, hh,  0,
      // Plane 2 (Z)
       0,  0, -hw,  0,  0,  hw,  0,  hh,  hw,   0, hh, -hw,
      // Plane 3 (Diagonal 45 deg)
      -hw*0.7, 0, -hw*0.7,  hw*0.7, 0, hw*0.7,  hw*0.7, hh*0.9, hw*0.7,  -hw*0.7, hh*0.9, -hw*0.7
    ]);
    const uvs = new Float32Array([
      uMin, glVBottom,  uMax, glVBottom,  uMax, glVTop,  uMin, glVTop,
      uMin, glVBottom,  uMax, glVBottom,  uMax, glVTop,  uMin, glVTop,
      uMin, glVBottom,  uMax, glVBottom,  uMax, glVTop,  uMin, glVTop
    ]);
    const indices = [0,1,2, 0,2,3, 4,5,6, 4,6,7, 8,9,10, 8,10,11];
    tuftGeom.setAttribute("position", new THREE.BufferAttribute(verts, 3));
    tuftGeom.setAttribute("uv", new THREE.BufferAttribute(uvs, 2));
    tuftGeom.setIndex(indices);
    tuftGeom.computeVertexNormals();

    const grassMat = new THREE.MeshLambertMaterial({
      map: atlasTex,
      color: atlasTex ? 0xffffff : 0x51583b,
      alphaTest: 0.28,
      // Cutout only: transparent+alphaTest double-blends edges and
      // breaks instanced depth sorting (halos / see-through tufts).
      transparent: false,
      side: THREE.DoubleSide
    });

    const count = data.scales.length;
    const instMesh = new THREE.InstancedMesh(tuftGeom, grassMat, count);
    const dummy = new THREE.Object3D();
    const instColor = new THREE.Color();
    const hasTopoColors = Array.isArray(data.colors) && data.colors.length >= count * 3;
    for (let i = 0; i < count; i++) {
      const px = data.positions[i * 3];
      const py = data.positions[i * 3 + 1];
      const pz = data.positions[i * 3 + 2];
      const sc = data.scales[i] || 1.0;
      dummy.position.set(px, py, pz);
      dummy.rotation.set(0, (i * 1.6180339) % (Math.PI * 2), 0);
      dummy.scale.set(sc, sc, sc);
      dummy.updateMatrix();
      instMesh.setMatrixAt(i, dummy.matrix);
      if (hasTopoColors) {
        instColor.setRGB(
          Math.min(1.0, data.colors[i * 3] * 1.12),
          Math.min(1.0, data.colors[i * 3 + 1] * 1.18),
          Math.min(1.0, data.colors[i * 3 + 2] * 0.95)
        );
      } else {
        const t = Math.max(0, Math.min(1, (py + 25) / 45));
        instColor.setRGB(0.28 + t * 0.42, 0.54 + t * 0.12, 0.20 + t * 0.10);
      }
      instMesh.setColorAt(i, instColor);
    }
    instMesh.instanceMatrix.needsUpdate = true;
    if (instMesh.instanceColor) instMesh.instanceColor.needsUpdate = true;

    const grp = new THREE.Group();
    grp.name = "levelDetailsGrass3D";
    grp.add(instMesh);
    mapScene.add(grp);
    window._grass3DGroup = grp;
    window._grassLoadedForLevel = lvl;
  } catch (e) {
    revertOnFailure(e && e.message ? e.message : String(e));
  }
}

export function injectGrassToggleUI() {
  // 1. Add prominent button in the 3D Map top toolbar
  const mapToolbar = document.querySelector("#tab-map .viewport-toolbar");
  if (mapToolbar && !document.getElementById("btnToggleRealGrassTex")) {
    const btn = document.createElement("button");
    btn.id = "btnToggleRealGrassTex";
    btn.type = "button";
    btn.className = "btn";
    btn.style.cssText = "padding:5px 10px;background:#3b4044;color:#f0eee6;border:1px solid #777873;border-radius:5px;cursor:pointer;font-size:12px;font-weight:600;";
    btn.innerHTML = "3D Grass (level.details): OFF";
    btn.title = "Toggle 3D grass instances from level.details. The terrain texture (splat) does not change.";
    btn.onclick = () => toggleRealTexturesAndGrass();
    mapToolbar.appendChild(btn);
  }

  // 2. Also add checkbox inside Layer & Sichtbarkeit menu (#layerMenu)
  const chkTerrain = document.getElementById("chkTerrain");
  if (chkTerrain && chkTerrain.parentElement && chkTerrain.parentElement.parentElement && !document.getElementById("chkRealGrassDetails")) {
    const menuGrid = chkTerrain.parentElement.parentElement;
    const lbl = document.createElement("label");
    lbl.innerHTML = `<input type="checkbox" id="chkRealGrassDetails" onchange="window.toggleRealTexturesAndGrass(this.checked)" /> <span title="3D grass instances from level.details; terrain texture (splat) unchanged">3D Grass (level.details)</span>`;
    menuGrid.appendChild(lbl);
  }
}
