"use strict";

/**
 * frontend/modules/pie_interaction.js (M2.3: Play-in-Editor interaction)
 *
 * Anomaly proximity / geiger, crosshair interaction (nearest spawn under
 * the crosshair), focused-spawn inspection, compass heading and the live
 * HUD DOM refresh for Play-in-Editor Mode A. Extracted verbatim from
 * frontend/studio_play_mode.js.
 *
 * Plain ES module: imports `t` (pie_i18n), `tempOrigin`/`tempDir`
 * (pie_cform); accesses `window.studioPlayMode`, `currentSpawns`,
 * `mapCamera`, `spawnGroup`, `spawnOgfGroup`, `selectSpawn`,
 * `currentLevel` and `document` at call time. Runs headless under Node.
 */

import { t } from "./pie_i18n.js";
import { tempOrigin, tempDir, centerRaycaster } from "./pie_cform.js";
import { playGeigerBeep } from "./pie_audio.js";

export function isAnomalySpawn(sp) {
  if (!sp) return false;
  const s = ((sp.section_name || sp.section || "") + " " + (sp.entity_name || sp.name || "")).toLowerCase();
  return (
  s.includes("anomal_zone") ||
  s.includes("zone_mine_") ||
  s.includes("zone_field_") ||
  s.includes("zone_mosquito") ||
  s.includes("zone_witches") ||
  s.includes("zone_buzz") ||
  s.includes("zone_gravi") ||
  s.includes("zone_burning") ||
  s.includes("zone_radioactive") ||
  s.includes("torrid") ||
  s.includes("anom")
  );
}

export function updateAnomalyProximity(dt) {
  if (typeof currentSpawns === "undefined" || !Array.isArray(currentSpawns)) return;
  let bestSp = null;
  let bestD2 = Infinity;
  const px = window.studioPlayMode.footPos.x;
  const py = window.studioPlayMode.footPos.y;
  const pz = window.studioPlayMode.footPos.z;

  for (let i = 0; i < currentSpawns.length; i++) {
    const sp = currentSpawns[i];
    if (!isAnomalySpawn(sp) || !Array.isArray(sp.position)) continue;
    const dx = sp.position[0] - px;
    const dy = sp.position[1] - py;
    const dz = sp.position[2] - pz;
    const d2 = dx * dx + dy * dy + dz * dz;
    if (d2 < bestD2) {
      bestD2 = d2;
      bestSp = sp;
    }
  }

  window.studioPlayMode.nearestAnomaly = bestSp;
  window.studioPlayMode.nearestAnomalyDist = Math.sqrt(bestD2);

  // Geiger counter beep logic when within 28m of an anomaly
  if (bestSp && window.studioPlayMode.nearestAnomalyDist < 28.0) {
    const norm = Math.max(0, Math.min(1, (28.0 - window.studioPlayMode.nearestAnomalyDist) / 26.0));
    const intervalMs = Math.max(65, 780 - norm * 710);
    const now = performance.now();
    if (now >= window.studioPlayMode.nextGeigerBeepTime) {
      playGeigerBeep(norm);
      window.studioPlayMode.nextGeigerBeepTime = now + intervalMs;
    }
  }
}

// Check if player crosshair is pointing at an NPC / Item / Spawn
export function updateCrosshairInteraction() {
  window.studioPlayMode.focusedSpawnIndex = -1;
  window.studioPlayMode.focusedSpawnDist = Infinity;
  if (!mapCamera || typeof currentSpawns === "undefined" || !Array.isArray(currentSpawns)) return;

  mapCamera.getWorldDirection(tempDir);
  const camPos = mapCamera.position;

  // 1. Check raycast against spawnGroup and spawnOgfGroup
  const targets = [];
  if (typeof spawnGroup !== "undefined" && spawnGroup) targets.push(...spawnGroup.children);
  if (typeof spawnOgfGroup !== "undefined" && spawnOgfGroup) targets.push(...spawnOgfGroup.children);

  centerRaycaster.set(camPos, tempDir);
  centerRaycaster.near = 0.2;
  centerRaycaster.far = 9.0;
  const hits = centerRaycaster.intersectObjects(targets, true);
  if (hits.length > 0) {
    let obj = hits[0].object;
    while (obj && obj.userData?.spawnIndex === undefined) obj = obj.parent;
    if (obj && obj.userData?.spawnIndex !== undefined) {
      window.studioPlayMode.focusedSpawnIndex = obj.userData.spawnIndex;
      window.studioPlayMode.focusedSpawnDist = hits[0].distance;
      return;
    }
  }

  // 2. Cone fallback for spawns within 5.5m
  let bestIdx = -1;
  let bestDist = 5.5;
  for (let i = 0; i < currentSpawns.length; i++) {
    const sp = currentSpawns[i];
    if (!sp || !Array.isArray(sp.position)) continue;
    tempOrigin.set(sp.position[0], sp.position[1] + 0.9, sp.position[2]).sub(camPos);
    const dist = tempOrigin.length();
    if (dist < bestDist && dist > 0.2) {
      const cosAngle = tempOrigin.normalize().dot(tempDir);
      if (cosAngle > 0.94) {
        bestDist = dist;
        bestIdx = i;
      }
    }
  }
  if (bestIdx >= 0) {
    window.studioPlayMode.focusedSpawnIndex = bestIdx;
    window.studioPlayMode.focusedSpawnDist = bestDist;
  }
}

export function inspectFocusedSpawn() {
  if (window.studioPlayMode.focusedSpawnIndex < 0 || typeof currentSpawns === "undefined") return false;
  const idx = window.studioPlayMode.focusedSpawnIndex;
  const sp = currentSpawns[idx];
  if (!sp) return false;
  if (typeof selectSpawn === "function") {
    selectSpawn(idx, false);
  }
  window.studioPlayMode.inspectedSpawnText = `${t("hud_inspected_badge")}: ${sp.entity_name || sp.name} [${sp.section_name || sp.section}]`;
  window.studioPlayMode.inspectedSpawnToastTimer = performance.now() + 3800;
  return true;
}

export function cardinalFromYaw(yawRad) {
  // Three.js camera looks down -Z at yaw=0
  let deg = ((-yawRad * 180 / Math.PI) % 360 + 360) % 360;
  const dirs = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"];
  const idx = Math.round(deg / 45) % 8;
  return `${dirs[idx]} ${String(Math.round(deg)).padStart(3, "0")}°`;
}

export function updateHudDom() {
  if (!window.studioPlayMode.active) return;

  const compassEl = document.getElementById("pieCompassReadout");
  if (compassEl) compassEl.textContent = cardinalFromYaw(window.studioPlayMode.yaw);

  const lvlEl = document.getElementById("pieLevelReadout");
  if (lvlEl) lvlEl.textContent = typeof currentLevel !== "undefined" ? currentLevel : "l01_escape";

  const sprinting = (window.studioPlayMode.keys["ShiftLeft"] || window.studioPlayMode.keys["ShiftRight"]) && !window.studioPlayMode.crouched;
  const stanceEl = document.getElementById("pieStanceReadout");
  if (stanceEl) {
    stanceEl.textContent = window.studioPlayMode.crouched
      ? t("hud_stance_crouch")
      : (sprinting ? t("hud_stance_sprint") : t("hud_stance_stand"));
    stanceEl.style.color = window.studioPlayMode.crouched ? "#a9c8c4" : (sprinting ? "#c58a3a" : "#a9b287");
  }

  const flEl = document.getElementById("pieFlashlightReadout");
  if (flEl) {
    flEl.textContent = window.studioPlayMode.flashlightOn ? t("hud_flashlight_on") : t("hud_flashlight_off");
    flEl.style.color = window.studioPlayMode.flashlightOn ? "#d6a055" : "#a3a49b";
  }

  const coordsEl = document.getElementById("pieCoordsReadout");
  if (coordsEl) {
    coordsEl.textContent = `POS: X ${window.studioPlayMode.footPos.x.toFixed(2)} | Y ${window.studioPlayMode.footPos.y.toFixed(2)} | Z ${window.studioPlayMode.footPos.z.toFixed(2)}`;
  }

  const aiEl = document.getElementById("pieAiNodeReadout");
  if (aiEl) {
    aiEl.textContent = `${t("hud_ai_node")}: #${window.studioPlayMode.currentAiNodeId} (Δ ${window.studioPlayMode.currentAiNodeDist.toFixed(2)}m)`;
  }

  const horizSpeed = Math.hypot(window.studioPlayMode.vel.x, window.studioPlayMode.vel.z);
  const spdEl = document.getElementById("pieSpeedReadout");
  if (spdEl) spdEl.textContent = `${horizSpeed.toFixed(1)} m/s`;

  // Crosshair rangefinder (computed via fast spatial grid along look ray)
  const rangeEl = document.getElementById("pieRangeReadout");
  if (rangeEl && mapCamera) {
    if (window.studioPlayMode.focusedSpawnIndex >= 0 && Number.isFinite(window.studioPlayMode.focusedSpawnDist)) {
      rangeEl.textContent = `${window.studioPlayMode.focusedSpawnDist.toFixed(1)} m`;
    } else {
      mapCamera.getWorldDirection(tempDir);
      if (tempDir.y < -0.05 && window.studioPlayMode.eyeHeight > 0.1) {
        const groundDist = Math.min(250.0, -window.studioPlayMode.eyeHeight / tempDir.y);
        rangeEl.textContent = `${groundDist.toFixed(1)} m`;
      } else {
        rangeEl.textContent = "— m";
      }
    }
  }

  // Interaction prompt [F] Use / Inspect
  const promptEl = document.getElementById("pieInteractPrompt");
  const dotEl = document.getElementById("pieCrosshairDot");
  if (promptEl) {
    if (window.studioPlayMode.focusedSpawnIndex >= 0 && typeof currentSpawns !== "undefined" && currentSpawns[window.studioPlayMode.focusedSpawnIndex]) {
      const sp = currentSpawns[window.studioPlayMode.focusedSpawnIndex];
      promptEl.style.display = "block";
      promptEl.textContent = `${t("hud_interact_prefix")} ${sp.entity_name || sp.name} [${sp.section_name || sp.section}] (${window.studioPlayMode.focusedSpawnDist.toFixed(1)}m)`;
      if (dotEl) dotEl.style.background = "#c58a3a";
    } else {
      promptEl.style.display = "none";
      if (dotEl) dotEl.style.background = "#a9b287";
    }
  }

  // Anomaly Geiger Counter Panel
  const anomPanel = document.getElementById("pieAnomalyPanel");
  const geigerHdr = document.getElementById("pieGeigerHeader");
  const anomNearest = document.getElementById("pieAnomalyNearest");
  const anomBar = document.getElementById("pieAnomalyBar");
  if (anomPanel && geigerHdr && anomNearest && anomBar) {
    const dist = window.studioPlayMode.nearestAnomalyDist;
    const sp = window.studioPlayMode.nearestAnomaly;
    if (sp && dist < 28.0) {
      const pct = Math.min(100, Math.max(8, ((28.0 - dist) / 26.0) * 100));
      const uSv = (0.15 + Math.pow((28.0 - dist) / 6.0, 2.2) * 4.8).toFixed(2);
      anomBar.style.width = `${pct.toFixed(0)}%`;
      if (dist < 10.0) {
        anomPanel.classList.add("anomaly-danger");
        geigerHdr.textContent = `${t("hud_geiger_danger")} (${uSv} µSv/h)`;
        geigerHdr.style.color = "#d29a86";
        anomBar.style.background = "#c47a68";
      } else {
        anomPanel.classList.remove("anomaly-danger");
        geigerHdr.textContent = `${t("hud_geiger_warn")} (${uSv} µSv/h)`;
        geigerHdr.style.color = "#c58a3a";
        anomBar.style.background = "#c58a3a";
      }
      anomNearest.textContent = `${sp.section_name || sp.section} (${sp.entity_name || sp.name}) — ${dist.toFixed(1)}m`;
    } else {
      anomPanel.classList.remove("anomaly-danger");
      geigerHdr.textContent = t("hud_geiger_safe");
      geigerHdr.style.color = "#a9b287";
      anomBar.style.width = "4%";
      anomBar.style.background = "#a9b287";
      anomNearest.textContent = sp
        ? `Nearest: ${sp.section_name || sp.section} (${dist.toFixed(1)}m)`
        : "Nearest Zone: —";
    }
  }

  const toastEl = document.getElementById("pieInspectedToast");
  if (toastEl) {
    if (performance.now() < window.studioPlayMode.inspectedSpawnToastTimer && window.studioPlayMode.inspectedSpawnText) {
      toastEl.style.display = "block";
      toastEl.textContent = window.studioPlayMode.inspectedSpawnText;
    } else {
      toastEl.style.display = "none";
    }
  }
}
