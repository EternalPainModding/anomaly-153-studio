"use strict";

/**
 * frontend/modules/pie_physics.js (M2.3: Play-in-Editor physics step)
 *
 * CFORM raycast gravity + stair step + wall collision plus camera/flashlight
 * / crosshair / anomaly / AI-node / HUD sync per frame for Play-in-Editor
 * Mode A. Extracted verbatim from frontend/studio_play_mode.js.
 *
 * Plain ES module: imports the primitives above and accesses
 * `window.studioPlayMode`, `mapCamera`, `camEuler`, `tempDir` at call time.
 * Runs headless under Node.
 */

import { findInitialSpawnFootPosition } from "./pie_spawn.js";
import { getCollisionMeshes, resolveHorizontalWallCollision, queryFloorHeightAt,
  tempDir, camEuler, forwardHoriz, rightHoriz, wishMove } from "./pie_cform.js";
import { updateFlashlightTransform } from "./pie_flashlight.js";
import { updateCrosshairInteraction, updateHudDom, updateAnomalyProximity } from "./pie_interaction.js";
import { queryNearestAiNode } from "./pie_ai.js";

// Physics Step: CFORM Raycast Gravity + Stair Step + Wall Collision
export function stepPlayModePhysics(dt) {
  if (!window.studioPlayMode.active || !mapCamera) return;

  const colliders = getCollisionMeshes();

  // Smooth crouch interpolation
  window.studioPlayMode.targetEyeHeight = window.studioPlayMode.crouched
    ? window.studioPlayMode.crouchEyeHeight
    : window.studioPlayMode.standingEyeHeight;
  window.studioPlayMode.eyeHeight += (window.studioPlayMode.targetEyeHeight - window.studioPlayMode.eyeHeight) * Math.min(1, dt * 12.0);

  // Compute horizontal wish direction from yaw
  forwardHoriz.set(-Math.sin(window.studioPlayMode.yaw), 0, -Math.cos(window.studioPlayMode.yaw)).normalize();
  rightHoriz.set(Math.cos(window.studioPlayMode.yaw), 0, -Math.sin(window.studioPlayMode.yaw)).normalize();

  const moveFwd = ((window.studioPlayMode.keys["KeyW"] || window.studioPlayMode.keys["ArrowUp"]) ? 1 : 0) - ((window.studioPlayMode.keys["KeyS"] || window.studioPlayMode.keys["ArrowDown"]) ? 1 : 0);
  const moveStr = ((window.studioPlayMode.keys["KeyD"] || window.studioPlayMode.keys["ArrowRight"]) ? 1 : 0) - ((window.studioPlayMode.keys["KeyA"] || window.studioPlayMode.keys["ArrowLeft"]) ? 1 : 0);

  wishMove.set(0, 0, 0);
  if (moveFwd !== 0) wishMove.addScaledVector(forwardHoriz, moveFwd);
  if (moveStr !== 0) wishMove.addScaledVector(rightHoriz, moveStr);
  if (wishMove.lengthSq() > 0) wishMove.normalize();

  const sprinting = (window.studioPlayMode.keys["ShiftLeft"] || window.studioPlayMode.keys["ShiftRight"]) && !window.studioPlayMode.crouched && moveFwd > 0;
  const speed = window.studioPlayMode.crouched ? window.studioPlayMode.crouchSpeed : (sprinting ? window.studioPlayMode.sprintSpeed : window.studioPlayMode.walkSpeed);

  window.studioPlayMode.vel.x = wishMove.x * speed;
  window.studioPlayMode.vel.z = wishMove.z * speed;

  // Fast O(1) horizontal wall collision + sliding against 2D spatial grid
  const candX = window.studioPlayMode.footPos.x + window.studioPlayMode.vel.x * dt;
  const candZ = window.studioPlayMode.footPos.z + window.studioPlayMode.vel.z * dt;
  const wallRes = resolveHorizontalWallCollision(window.studioPlayMode.footPos.x, window.studioPlayMode.footPos.y, window.studioPlayMode.footPos.z, candX, candZ, window.studioPlayMode.playerRadius);
  window.studioPlayMode.footPos.x = wallRes.x;
  window.studioPlayMode.footPos.z = wallRes.z;

  // Apply gravity (9.81 m/s²)
  window.studioPlayMode.vel.y -= window.studioPlayMode.gravity * dt;
  const nextFootY = window.studioPlayMode.footPos.y + window.studioPlayMode.vel.y * dt;

  // Fast O(1) floor height check strictly below waist/step height (so ceilings/roof rafters above waist are NEVER hit!)
  let foundGround = false;
  let groundY = nextFootY;
  const maxStepY = window.studioPlayMode.footPos.y + window.studioPlayMode.stepHeight;
  const minSearchY = Math.min(nextFootY - 4.0, window.studioPlayMode.footPos.y - 6.0);
  const hitY = queryFloorHeightAt(window.studioPlayMode.footPos.x, window.studioPlayMode.footPos.z, maxStepY, minSearchY);
  if (hitY !== null) {
    const deltaY = hitY - window.studioPlayMode.footPos.y;
    if (deltaY <= window.studioPlayMode.stepHeight && (nextFootY <= hitY + 0.16 || (window.studioPlayMode.grounded && deltaY >= -0.75 && window.studioPlayMode.vel.y <= 0))) {
      groundY = hitY;
      foundGround = true;
    }
  }

  if (foundGround) {
    window.studioPlayMode.footPos.y = groundY;
    window.studioPlayMode.vel.y = 0;
    window.studioPlayMode.grounded = true;
  } else {
    window.studioPlayMode.footPos.y = nextFootY;
    window.studioPlayMode.grounded = false;
    // Safety catch if falling below level bounds
    if (window.studioPlayMode.footPos.y < -300 && colliders.length > 0) {
      const safePt = findInitialSpawnFootPosition();
      window.studioPlayMode.footPos.copy(safePt);
      window.studioPlayMode.vel.set(0, 0, 0);
      window.studioPlayMode.grounded = true;
    }
  }

  // Subtle S.T.A.L.K.E.R. head-bob when moving on ground
  let bobY = 0;
  const horizSpd = Math.hypot(window.studioPlayMode.vel.x, window.studioPlayMode.vel.z);
  if (window.studioPlayMode.grounded && horizSpd > 0.4) {
    window.studioPlayMode.headBobTimer += dt * (sprinting ? 13.5 : 9.0);
    bobY = Math.sin(window.studioPlayMode.headBobTimer) * (sprinting ? 0.055 : 0.028);
  } else {
    window.studioPlayMode.headBobTimer = 0;
  }

  // Sync camera position & orientation
  mapCamera.position.set(
  window.studioPlayMode.footPos.x,
  window.studioPlayMode.footPos.y + window.studioPlayMode.eyeHeight + bobY,
  window.studioPlayMode.footPos.z
  );
  camEuler.set(window.studioPlayMode.pitch, window.studioPlayMode.yaw, 0, "YXZ");
  mapCamera.quaternion.setFromEuler(camEuler);

  updateFlashlightTransform();
  updateCrosshairInteraction();
  updateAnomalyProximity(dt);
  queryNearestAiNode(false);
  updateHudDom();
}
