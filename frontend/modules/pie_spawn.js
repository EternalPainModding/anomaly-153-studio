"use strict";

/**
 * frontend/modules/pie_spawn.js (M2.3: Play-in-Editor play-here mode)
 *
 * Play-in-Editor Mode A lifecycle: find initial spawn/drop point on CFORM,
 * start/stop/toggle first-person play mode. Extracted verbatim from
 * frontend/studio_play_mode.js.
 *
 * Plain ES module: imports CFORM/flashlight/AI/interaction/audio primitives
 * and accesses `window.studioPlayMode`, `mapCamera`, `mapControls`,
 * `mapRenderer`, `transformControl`, `switchTab`, `currentSpawns`,
 * `selectedSpawnIndex`, `currentLevel` and `document` at call time.
 * Runs headless under Node.
 */

import { t } from "./pie_i18n.js";
import { syncCformLayerMeshesAlias, getCollisionMeshes, queryFloorHeightAt,
  tempOrigin, tempDir, downRaycaster, DOWN_VEC, camEuler } from "./pie_cform.js";
import { ensureFlashlight } from "./pie_flashlight.js";
import { queryNearestAiNode } from "./pie_ai.js";
import { updateAnomalyProximity, updateHudDom } from "./pie_interaction.js";
import { requestStudioPointerLock } from "./pie_audio.js";

// Find initial spawn/drop point on CFORM when entering Play Here (F5)
export function findInitialSpawnFootPosition() {
  const colliders = getCollisionMeshes();
  if (!mapCamera) return new THREE.Vector3(0, 0, 0);

  // 1. Fast spatial grid floor check strictly below camera eye height (never snaps onto roofs above camera!)
  const fastFloorY = queryFloorHeightAt(mapCamera.position.x, mapCamera.position.z, mapCamera.position.y + 0.15, mapCamera.position.y - 60.0);
  if (fastFloorY !== null) {
    return new THREE.Vector3(mapCamera.position.x, fastFloorY, mapCamera.position.z);
  }

  // 2. Fallback raycast directly beneath current camera
  if (colliders.length > 0) {
    tempOrigin.set(mapCamera.position.x, mapCamera.position.y + 0.15, mapCamera.position.z);
    downRaycaster.set(tempOrigin, DOWN_VEC);
    downRaycaster.near = 0.01;
    downRaycaster.far = 45.0;
    const nearHits = downRaycaster.intersectObjects(colliders, false);
    if (nearHits.length > 0) {
      return nearHits[0].point.clone();
    }

    // 2. Raycast along camera view direction toward where user is looking in the editor
    mapCamera.getWorldDirection(tempDir);
    downRaycaster.set(mapCamera.position, tempDir);
    downRaycaster.near = 0.5;
    downRaycaster.far = 2500.0;
    const viewHits = downRaycaster.intersectObjects(colliders, false);
    if (viewHits.length > 0) {
      return viewHits[0].point.clone();
    }

    // 3. Raycast straight down from high above mapControls.target or camera XZ
    const refX = (typeof mapControls !== "undefined" && mapControls) ? mapControls.target.x : mapCamera.position.x;
    const refZ = (typeof mapControls !== "undefined" && mapControls) ? mapControls.target.z : mapCamera.position.z;
    tempOrigin.set(refX, 900.0, refZ);
    downRaycaster.set(tempOrigin, DOWN_VEC);
    downRaycaster.near = 0.1;
    downRaycaster.far = 2000.0;
    const skyHits = downRaycaster.intersectObjects(colliders, false);
    if (skyHits.length > 0) {
      return skyHits[0].point.clone();
    }
  }

  // 4. Fallback to selected spawn or camera position
  if (typeof selectedSpawnIndex !== "undefined" && selectedSpawnIndex >= 0 &&
  typeof currentSpawns !== "undefined" && currentSpawns[selectedSpawnIndex]) {
    const sp = currentSpawns[selectedSpawnIndex];
    return new THREE.Vector3(sp.position[0], sp.position[1], sp.position[2]);
  }
  return new THREE.Vector3(mapCamera.position.x, mapCamera.position.y - window.studioPlayMode.standingEyeHeight, mapCamera.position.z);
}

export function startPlayHereMode() {
  if (window.studioPlayMode.active) return;
  if (typeof switchTab === "function" && !document.getElementById("tab-map")?.classList.contains("active")) {
    switchTab("map");
  }
  if (!mapCamera || !mapRenderer) return;

  syncCformLayerMeshesAlias();
  ensureFlashlight();

  window.studioPlayMode.savedCamPos = mapCamera.position.clone();
  window.studioPlayMode.savedTargetPos = mapControls ? mapControls.target.clone() : new THREE.Vector3();

  // Extract initial camera look yaw & pitch
  mapCamera.getWorldDirection(tempDir);
  window.studioPlayMode.yaw = Math.atan2(-tempDir.x, -tempDir.z);
  window.studioPlayMode.pitch = Math.max(-Math.PI * 0.45, Math.min(Math.PI * 0.45, Math.asin(Math.max(-1, Math.min(1, tempDir.y)))));
  if (window.studioPlayMode.pitch < -0.55) window.studioPlayMode.pitch = -0.12; // Level out steep top-down orbit angle when landing

  const startFoot = findInitialSpawnFootPosition();
  window.studioPlayMode.footPos.copy(startFoot);
  window.studioPlayMode.vel.set(0, 0, 0);
  window.studioPlayMode.crouched = false;
  window.studioPlayMode.eyeHeight = window.studioPlayMode.standingEyeHeight;
  window.studioPlayMode.targetEyeHeight = window.studioPlayMode.standingEyeHeight;
  window.studioPlayMode.grounded = true;
  window.studioPlayMode.keys = {};
  window.studioPlayMode.lastFrameTime = performance.now();

  mapCamera.position.set(
  window.studioPlayMode.footPos.x,
  window.studioPlayMode.footPos.y + window.studioPlayMode.eyeHeight,
  window.studioPlayMode.footPos.z
  );
  camEuler.set(window.studioPlayMode.pitch, window.studioPlayMode.yaw, 0, "YXZ");
  mapCamera.quaternion.setFromEuler(camEuler);

  if (mapControls) mapControls.enabled = false;
  if (typeof transformControl !== "undefined" && transformControl) {
    transformControl.detach();
  }

  window.studioPlayMode.active = true;
  setFlashlight(window.studioPlayMode.flashlightOn);

  // Update UI buttons & HUD
  const b1 = document.getElementById("btnPlayHere");
  const b2 = document.getElementById("btnPlayHereTop");
  if (b1) { b1.textContent = t("btn_stop_play"); b1.classList.add("active-play"); }
  if (b2) { b2.textContent = t("btn_stop_play"); b2.classList.add("active-play"); }

  const hud = document.getElementById("stalkerPlayHud");
  if (hud) hud.classList.add("visible");

  // Request PointerLock on the 3D canvas
  requestStudioPointerLock(mapRenderer.domElement);

  queryNearestAiNode(true);
  updateAnomalyProximity(0);
  updateHudDom();
}

export function stopPlayHereMode() {
  if (!window.studioPlayMode.active) return;
  window.studioPlayMode.active = false;
  window.studioPlayMode.keys = {};
  window.studioPlayMode.draggingLook = false;

  if (document.pointerLockElement && document.exitPointerLock) {
    try { document.exitPointerLock(); } catch (e) {}
  }

  if (window.studioPlayMode.flashlight) {
    window.studioPlayMode.flashlight.intensity = 0;
    window.studioPlayMode.flashlight.visible = false;
  }

  if (mapControls && mapCamera) {
    mapCamera.getWorldDirection(tempDir);
    mapControls.target.copy(mapCamera.position).addScaledVector(tempDir, 12.0);
    mapControls.enabled = true;
    mapControls.update();
  }

  const b1 = document.getElementById("btnPlayHere");
  const b2 = document.getElementById("btnPlayHereTop");
  if (b1) { b1.textContent = t("btn_play_here"); b1.classList.remove("active-play"); }
  if (b2) { b2.textContent = t("btn_play_here"); b2.classList.remove("active-play"); }

  const hud = document.getElementById("stalkerPlayHud");
  if (hud) hud.classList.remove("visible");
}

export function togglePlayHereMode() {
  if (window.studioPlayMode.active) stopPlayHereMode();
  else startPlayHereMode();
}
