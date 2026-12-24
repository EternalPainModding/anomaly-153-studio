"use strict";

/**
 * frontend/modules/pie_state.js (M2.3: Play-in-Editor state)
 *
 * Single source of truth for Play-in-Editor (PIE) Mode A (first-person
 * S.T.A.L.K.E.R. play-test with CFORM gravity & collision) and Mode B
 * (1-click native engine launch teleport data). Exposed live as
 * `window.studioPlayMode`.
 *
 * Plain ES module: no DOM/fetch at module load. Runs headless under Node
 * (THREE / `window` are guarded at module level).
 */

const _makeVec = (x, y, z) =>
  typeof THREE !== "undefined" && THREE && typeof THREE.Vector3 === "function"
    ? new THREE.Vector3(x, y, z)
    : { x, y, z };

export const pieState = {
  active: false,
  keys: {},
  yaw: 0,
  pitch: 0,
  footPos: _makeVec(0, 0, 0),
  vel: _makeVec(0, 0, 0),
  eyeHeight: 1.70,
  targetEyeHeight: 1.70,
  standingEyeHeight: 1.70,
  crouchEyeHeight: 1.05,
  gravity: 9.81,
  walkSpeed: 5.2,
  sprintSpeed: 9.0,
  crouchSpeed: 2.6,
  jumpSpeed: 5.8,
  stepHeight: 0.62,
  playerRadius: 0.45,
  grounded: false,
  crouched: false,
  flashlightOn: false,
  flashlight: null,
  flashlightTarget: null,
  headBobTimer: 0,
  lastFrameTime: typeof performance !== "undefined" ? performance.now() : 0,
  savedCamPos: null,
  savedTargetPos: null,
  savedFogDensity: null,
  currentAiNodeId: "—",
  currentAiNodeDist: 0,
  lastAiFetchTime: 0,
  lastAiQueryPos: _makeVec(99999, 99999, 99999),
  nearestAnomaly: null,
  nearestAnomalyDist: Infinity,
  focusedSpawnIndex: -1,
  focusedSpawnDist: Infinity,
  inspectedSpawnToastTimer: 0,
  inspectedSpawnText: "",
  audioCtx: null,
  nextGeigerBeepTime: 0,
  geigerMuted: false,
  draggingLook: false
};

if (typeof window !== "undefined") {
  window.studioPlayMode = pieState;
}
