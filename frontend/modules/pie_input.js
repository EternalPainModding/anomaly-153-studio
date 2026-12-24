"use strict";

/**
 * frontend/modules/pie_input.js (M2.3: Play-in-Editor input listeners)
 *
 * Keyboard / mouse / pointer-lock input capture for Play-in-Editor Mode A.
 * Extracted verbatim from frontend/studio_play_mode.js.
 *
 * Plain ES module: imports `togglePlayHereMode`/`stopPlayHereMode`
 * (pie_spawn), `inspectFocusedSpawn` (pie_interaction), `setFlashlight`
 * (pie_flashlight), `requestStudioPointerLock` (pie_audio). Accesses
 * `window.studioPlayMode`, `mapCamera`, `mapRenderer`, `tempDir` and
 * `document` at call time. Runs headless under Node (listeners attach to
 * the live `window` only in a browser).
 */

import { togglePlayHereMode, stopPlayHereMode } from "./pie_spawn.js";
import { inspectFocusedSpawn, updateHudDom } from "./pie_interaction.js";
import { setFlashlight } from "./pie_flashlight.js";
import { requestStudioPointerLock } from "./pie_audio.js";

// Event Listeners (Capture phase to cleanly intercept keys while in Play Mode)
window.addEventListener("keydown", (e) => {
  if (["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName)) return;

  if (e.code === "F5") {
    e.preventDefault();
    e.stopPropagation();
    togglePlayHereMode();
    return;
  }

  if (!window.studioPlayMode.active) return;

  if (e.code === "Escape") {
    e.preventDefault();
    e.stopPropagation();
    stopPlayHereMode();
    return;
  }

  window.studioPlayMode.keys[e.code] = true;

  if (e.code === "Space") {
    e.preventDefault();
    e.stopPropagation();
    if (window.studioPlayMode.grounded) {
      window.studioPlayMode.vel.y = window.studioPlayMode.jumpSpeed;
      window.studioPlayMode.grounded = false;
    }
    return;
  }

  if (e.code === "KeyC" || e.code === "ControlLeft") {
    e.preventDefault();
    e.stopPropagation();
    window.studioPlayMode.crouched = !window.studioPlayMode.crouched;
    updateHudDom();
    return;
  }

  if (e.code === "KeyF") {
    e.preventDefault();
    e.stopPropagation();
    // If looking directly at an entity within range, inspect it AND toggle flashlight if none or hold
    const inspected = inspectFocusedSpawn();
    if (!inspected) {
      setFlashlight(!window.studioPlayMode.flashlightOn);
    } else {
      updateHudDom();
    }
    return;
  }

  if (e.code === "KeyL") {
    e.preventDefault();
    e.stopPropagation();
    setFlashlight(!window.studioPlayMode.flashlightOn);
    return;
  }

  // Prevent editor hotkeys (1, 2, 3, G, Delete, WASD fly) from firing while in Play Mode
  if (["KeyW", "KeyA", "KeyS", "KeyD", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "KeyQ", "KeyE", "KeyG", "Digit1", "Digit2", "Digit3", "Delete", "Backspace"].includes(e.code)) {
    e.preventDefault();
    e.stopPropagation();
  }
}, true);

window.addEventListener("keyup", (e) => {
  window.studioPlayMode.keys[e.code] = false;
  if (window.studioPlayMode.active && ["KeyW", "KeyA", "KeyS", "KeyD", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "KeyQ", "KeyE", "ShiftLeft", "ShiftRight"].includes(e.code)) {
    e.stopPropagation();
  }
}, true);

window.addEventListener("mousemove", (e) => {
  if (!window.studioPlayMode.active) return;
  const canvas = mapRenderer?.domElement;
  const isLocked = document.pointerLockElement === canvas;
  if (!isLocked && !window.studioPlayMode.draggingLook) return;

  const sens = 0.0022;
  window.studioPlayMode.yaw -= (e.movementX || 0) * sens;
  window.studioPlayMode.pitch = Math.max(
  -Math.PI * 0.47,
  Math.min(Math.PI * 0.47, window.studioPlayMode.pitch - (e.movementY || 0) * sens)
  );
});

window.addEventListener("mousedown", (e) => {
  if (!window.studioPlayMode.active) return;
  const canvas = mapRenderer?.domElement;
  if (e.target === canvas) {
    if (document.pointerLockElement !== canvas) {
      requestStudioPointerLock(canvas);
    }
    if (e.button === 0) {
      window.studioPlayMode.draggingLook = true;
      if (window.studioPlayMode.focusedSpawnIndex >= 0) {
        inspectFocusedSpawn();
      }
    }
  }
});

window.addEventListener("mouseup", () => {
  window.studioPlayMode.draggingLook = false;
});
