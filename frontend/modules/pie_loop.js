"use strict";

/**
 * frontend/modules/pie_loop.js (M2.3: Play-in-Editor render loop & init)
 *
 * Play-in-Editor animation loop (physics step) and module initialization.
 * Extracted verbatim from frontend/studio_play_mode.js.
 *
 * Plain ES module: imports `injectPlayModeUI` (pie_ui),
 * `syncCformLayerMeshesAlias` (pie_cform), `togglePlayHereMode`
 * (pie_spawn), `triggerPlayInEngine` (pie_engine), `stepPlayModePhysics`
 * (pie_physics). Accesses `mapCamera`, `mapControls`, `switchTab`,
 * `loadOgfModel`, `setTerrainTextureMode`, `window.location` and
 * `document` at call time. Runs headless under Node (init runs on browser
 * load).
 */

import { injectPlayModeUI } from "./pie_ui.js";
import { syncCformLayerMeshesAlias } from "./pie_cform.js";
import { togglePlayHereMode } from "./pie_spawn.js";
import { triggerPlayInEngine } from "./pie_engine.js";
import { stepPlayModePhysics } from "./pie_physics.js";

// Main animation loop for Play Mode physics
export function pieLoop(now) {
  requestAnimationFrame(pieLoop);
  const dt = Math.min(0.05, Math.max(0.001, (now - window.studioPlayMode.lastFrameTime) / 1000));
  window.studioPlayMode.lastFrameTime = now;
  if (window.studioPlayMode.active) {
    stepPlayModePhysics(dt);
  }
}

export function initPieExtension() {
  injectPlayModeUI();
  syncCformLayerMeshesAlias();
  requestAnimationFrame(pieLoop);
  try {
    const qs = new URLSearchParams(window.location.search);
    if (qs.get("modal") === "pie") {
      setTimeout(() => triggerPlayInEngine(false), 3500);
    }
    if (qs.get("cam") === "rookie") {
      setTimeout(() => {
        if (typeof mapCamera !== "undefined" && typeof mapControls !== "undefined") {
          mapCamera.position.set(-178, -5.0, -108);
          mapControls.target.set(-196, -19.5, -132);
          mapControls.update();
        }
        if (qs.get("tex") === "detail" && typeof setTerrainTextureMode === "function") {
          setTerrainTextureMode("detail");
        }
        if (qs.get("play") === "1" && typeof togglePlayHereMode === "function") {
          setTimeout(() => togglePlayHereMode(), 1200);
        }
      }, 5500);
    }
    if (qs.get("ogf_demo") === "1") {
      setTimeout(() => {
        if (typeof switchTab === "function") switchTab("ogf");
        if (typeof loadOgfModel === "function") {
          loadOgfModel("actors/stalker_neutral/stalker_neutral_2.ogf");
        }
      }, 2500);
    }
  } catch (e) {}
}
