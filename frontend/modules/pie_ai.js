"use strict";

/**
 * frontend/modules/pie_ai.js (M2.3: Play-in-Editor AI node query)
 *
 * Nearest AI node query for Play-in-Editor Mode A (local fast check +
 * backend C-accelerated /api/nearest_ai_node), with stale-node clearing
 * and response-race guarding. Extracted verbatim from
 * frontend/studio_play_mode.js.
 *
 * Plain ES module: accesses `window.studioPlayMode`, `currentLevel` and
 * `fetch` at call time. Runs headless under Node (this function is tested
 * for real under Node via tests/test_paket_an_honest_stale_state.js).
 */

// Query nearest AI node (local fast check + backend C-accelerated /api/nearest_ai_node)
export function queryNearestAiNode(force) {
  if (!window.studioPlayMode.active) return;
  const now = performance.now();
  if (!force && now - window.studioPlayMode.lastAiFetchTime < 280) return;
  if (!force && window.studioPlayMode.lastAiQueryPos.distanceToSquared(window.studioPlayMode.footPos) < 0.20) return;

  window.studioPlayMode.lastAiFetchTime = now;
  window.studioPlayMode.lastAiQueryPos.copy(window.studioPlayMode.footPos);

  const lvl = typeof currentLevel !== "undefined" ? currentLevel : "l01_escape";
  const x = window.studioPlayMode.footPos.x.toFixed(2);
  const y = window.studioPlayMode.footPos.y.toFixed(2);
  const z = window.studioPlayMode.footPos.z.toFixed(2);

  const seq = (window.studioPlayMode._aiQuerySeq = (window.studioPlayMode._aiQuerySeq || 0) + 1);
  fetch(`/api/nearest_ai_node/${encodeURIComponent(lvl)}?x=${x}&y=${y}&z=${z}`)
  .then(async r => {
    const data = await r.json().catch(() => null);
    if (!r.ok || !data || data.error) {
      throw new Error((data && data.error) || `HTTP ${r.status}`);
    }
    return data;
  })
  .then(data => {
    if (seq !== window.studioPlayMode._aiQuerySeq) return; // stale response
    if (data.level_vertex_id !== undefined && data.level_vertex_id >= 0) {
      window.studioPlayMode.currentAiNodeId = `${data.level_vertex_id}`;
      window.studioPlayMode.currentAiNodeDist = Number(data.distance || 0);
    } else {
      // Paket AN: no node here -- do not keep showing the last one.
      window.studioPlayMode.currentAiNodeId = "—";
      window.studioPlayMode.currentAiNodeDist = 0;
    }
  })
  .catch(() => {
    // Paket AN: was silent with the stale node id/dist in the HUD.
    if (seq !== window.studioPlayMode._aiQuerySeq) return;
    window.studioPlayMode.currentAiNodeId = "—";
    window.studioPlayMode.currentAiNodeDist = 0;
  });
}
