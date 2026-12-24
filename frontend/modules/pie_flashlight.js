"use strict";

/**
 * frontend/modules/pie_flashlight.js (M2.3: Play-in-Editor flashlight)
 *
 * Spotlight flashlight for Play-in-Editor Mode A, synced to the editor
 * camera. Extracted verbatim from frontend/studio_play_mode.js.
 *
 * Plain ES module: reads `window.studioPlayMode`, `mapScene`, `mapCamera`,
 * `THREE`, the shared `tempDir` vector (pie_cform) and reuses
 * `playFlashlightClick` (pie_audio). Runs headless under Node (THREE is
 * guarded at call time).
 */

import { tempDir } from "./pie_cform.js";
import { playFlashlightClick } from "./pie_audio.js";

export function ensureFlashlight() {
  if (!mapScene || !mapCamera) return;
  if (!window.studioPlayMode.flashlight) {
    const spot = new THREE.SpotLight(0xfff5dc, 0.0, 75, Math.PI / 5.2, 0.42, 1.35);
    const target = new THREE.Object3D();
    mapScene.add(spot);
    mapScene.add(target);
    spot.target = target;
    window.studioPlayMode.flashlight = spot;
    window.studioPlayMode.flashlightTarget = target;
  }
}

export function setFlashlight(enabled) {
  ensureFlashlight();
  window.studioPlayMode.flashlightOn = !!enabled;
  if (window.studioPlayMode.flashlight) {
    window.studioPlayMode.flashlight.intensity = window.studioPlayMode.flashlightOn ? 2.85 : 0.0;
    window.studioPlayMode.flashlight.visible = window.studioPlayMode.flashlightOn;
  }
  playFlashlightClick(window.studioPlayMode.flashlightOn);
  updateHudDom();
}

export function updateFlashlightTransform() {
  if (!window.studioPlayMode.flashlight || !mapCamera) return;
  window.studioPlayMode.flashlight.position.copy(mapCamera.position);
  mapCamera.getWorldDirection(tempDir);
  window.studioPlayMode.flashlightTarget.position.copy(mapCamera.position).addScaledVector(tempDir, 25.0);
}
