/** frontend/modules/placement_ghost.js (M2.3 placement split)
 * 3D placement ghost preview (ring + crosshair + forward arrow + normal line
 * + optional real OGF mesh) shown under the cursor in Place (R) mode.
 * All browser/Three.js/DOM access goes through injected `window.*` globals so
 * the module loads headless under Node and keeps the exact original behavior.
 */
"use strict";

async function ensureGhostMeshLoaded(meshPath) {
  const THREE = window.THREE;
  const scene = window.mapScene;
  if (!THREE || !scene) return;
  if (!window.studioGhostGroup3D) {
    const gg = new THREE.Group();
    gg.name = "StudioSDK3DGhostGroup";
    gg.visible = false;

    // SDK Ground Target Ring + Crosshair + Forward Arrow + Normal Line
    const ringGeom = new THREE.RingGeometry(0.55, 0.82, 32);
    ringGeom.rotateX(-Math.PI / 2);
    const ringMat = new THREE.MeshBasicMaterial({ color: 0x7d8a5f, side: THREE.DoubleSide, depthTest: false, transparent: true, opacity: 0.92 });
    const ringMesh = new THREE.Mesh(ringGeom, ringMat);
    ringMesh.position.y = 0.04;
    ringMesh.renderOrder = 995;
    gg.add(ringMesh);

    const arrowGeom = new THREE.ConeGeometry(0.18, 0.5, 10);
    arrowGeom.rotateX(Math.PI / 2);
    const arrowMat = new THREE.MeshBasicMaterial({ color: 0x8ab8b8, depthTest: false, transparent: true, opacity: 0.9 });
    const arrowMesh = new THREE.Mesh(arrowGeom, arrowMat);
    arrowMesh.position.set(0, 0.12, 0.95);
    arrowMesh.renderOrder = 996;
    gg.add(arrowMesh);

    const normPoints = [new THREE.Vector3(0, 0, 0), new THREE.Vector3(0, 1.6, 0)];
    const normGeom = new THREE.BufferGeometry().setFromPoints(normPoints);
    const normLine = new THREE.Line(normGeom, new THREE.LineBasicMaterial({ color: 0x7d8a5f, depthTest: false, transparent: true, opacity: 0.75 }));
    normLine.renderOrder = 995;
    gg.add(normLine);

    const meshHolder = new THREE.Group();
    meshHolder.name = "GhostOgfHolder";
    gg.add(meshHolder);

    window.studioGhostGroup3D = gg;
    scene.add(gg);
  }

  const normPath = (meshPath || "").replace(/\\/g, "/").trim();
  if (!normPath || normPath === window._currentGhostMeshPath || normPath === window._ghostLoadingPath) return;
  if (typeof window.fetchOgfCached !== "function" || typeof window.createThreeObjectFromOgfData !== "function") return;

  window._ghostLoadingPath = normPath;
  try {
    const data = await window.fetchOgfCached(normPath, window.currentLevel || "l01_escape");
    if (!data || data.error) {
      const seen = window._ghostModelToastSeen
        || (window._ghostModelToastSeen = new Set());
      if (!seen.has(normPath)) {
        seen.add(normPath);
        window.showStudioToast?.(
          `Placement ghost model could not be loaded (${normPath}) -- ` +
          "showing the ring/arrow placeholder; placement still works.",
          true);
      }
    }
    if (data && !data.error && window.studioGhostGroup3D) {
      const holder = window.studioGhostGroup3D.getObjectByName("GhostOgfHolder");
      if (holder) {
        while (holder.children.length > 0) {
          const oldGhost = holder.children[0];
          holder.remove(oldGhost);
          window.disposeStudioObject3D?.(oldGhost);
        }
        const ogfObj = window.createThreeObjectFromOgfData(data, window.currentLevel || "l01_escape", true, false);
        ogfObj.traverse((m) => {
          if (m.isMesh && m.material) {
            m.material = m.material.clone();
            m.material.transparent = true;
            m.material.opacity = 0.72;
            if (m.material.emissive) m.material.emissive.setHex(0x51583b);
          }
        });
        holder.add(ogfObj);
        window._currentGhostMeshPath = normPath;
      }
    }
  } catch (e) {
    // keep ring fallback
  } finally {
    window._ghostLoadingPath = "";
  }
}

window.hideStudio3DGhostPreview = function () {
  if (window.studioGhostGroup3D) {
    window.studioGhostGroup3D.visible = false;
  }
};

window.updateStudio3DGhostPreview = function (e, raycaster, cformMeshes, tip, mapRenderer) {
  const visibleCform = (cformMeshes || []).filter(
    (m, idx) => m && m.visible && idx <= 2);
  if (!visibleCform.length) return false;
  const spec = window.getActivePlacementSpec();
  ensureGhostMeshLoaded(spec.mesh);

  const hits = raycaster.intersectObjects(visibleCform, false);
  if (!hits.length) {
    if (window.studioGhostGroup3D) window.studioGhostGroup3D.visible = false;
    return false;
  }

  const hit = hits[0];
  const snapped = window.computePlacementSnapPoint(hit.point);
  const sx = snapped.x;
  const sy = snapped.y;
  const sz = snapped.z;

  if (window.studioGhostGroup3D) {
    window.studioGhostGroup3D.position.set(sx, sy, sz);
    window.studioGhostGroup3D.rotation.set(0, ((window.studioGhostRotY || 0) * Math.PI) / 180, 0);
    window.studioGhostGroup3D.visible = true;
  }

  if (mapRenderer?.domElement) {
    mapRenderer.domElement.style.cursor = "crosshair";
  }
  if (tip) {
    tip.style.display = "block";
    tip.style.left = (e.clientX + 16) + "px";
    tip.style.top = (e.clientY + 16) + "px";
    const isQuestPick = Boolean(window.quest3DPickState && window.quest3DPickState.active);
    tip.innerHTML =
      `<div style="border-left:3px solid #7d8a5f;padding-left:6px;">` +
      `<strong style="color:#7d8a5f;">${isQuestPick ? "SDK 3D QUEST TARGET PICK" : "SDK 3D PLACEMENT PREVIEW (LMB TO PLACE)"}</strong><br/>` +
      `Section: <code>${window.escapeHtml(spec.section)}</code> | Mesh: <code>${window.escapeHtml(spec.mesh.split(/[\\/]/).pop())}</code><br/>` +
      `World XYZ: <code>${sx.toFixed(2)}, ${sy.toFixed(2)}, ${sz.toFixed(2)}</code> | Yaw: <code>${window.studioGhostRotY || 0} deg</code> <span style="color:#a3a49b;">(Q/E rotate, Shift=Multi, Esc=Exit)</span>` +
      `</div>`;
  }
  return true;
};

window.onStudioGizmoModeChanged = function (mode) {
  const btnInteractive = document.getElementById("btnInteractivePlace3D");
  if (btnInteractive) {
    if (mode === "place") {
      btnInteractive.classList.add("primary");
      btnInteractive.textContent = "Click Terrain to Place (Active - Esc to Exit)";
      const spec = window.getActivePlacementSpec();
      ensureGhostMeshLoaded(spec.mesh);
    } else {
      btnInteractive.classList.remove("primary");
      btnInteractive.textContent = "Click-to-Place on Terrain (R)";
      window.hideStudio3DGhostPreview();
    }
  }
};

// Q/E im Place-Modus behandelt der zentrale Shortcut-Handler in
// index.html (sonst wuerde E gleichzeitig Rotate-Modus + Ghost drehen).
window.rotateStudioGhost = function (deltaDeg) {
  window.studioGhostRotY = (((window.studioGhostRotY || 0) + deltaDeg) % 360 + 360) % 360;
};

// placement_bar.js calls window.ensureGhostMeshLoaded; this ES module only
// exported the function, so expose the alias the call sites expect.
if (typeof window !== "undefined") {
  window.ensureGhostMeshLoaded = ensureGhostMeshLoaded;
}

export {
  ensureGhostMeshLoaded,
};
