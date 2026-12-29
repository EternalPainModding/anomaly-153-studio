/** frontend/modules/map_viewport_level.js  (R1: split monolith)
 * World-tab level loading shell: cancel/start orchestration, the optional
 * overlay fetch + validation, and delegation to the focused modules:
 *   - map_viewport_level_progress.js  (honest ticker + splat/terrain textures)
 *   - map_viewport_level_meshes.js    (CFORM/geom decode, atlas, category meshes)
 *   - map_viewport_level_entities.js  (AI/spawns/patrols + load finalization)
 * Mutates World-tab state through map_viewport_state.js setters and drives the
 * Three.js scene (mapScene, mapRenderer, mapCamera, transformControl, ...)
 * exposed on window by map_viewport.js.
 */
"use strict";

import {
  setCurrentLevel, setSpawnOgfLoadedCount,
  getCformMeshes,
  getSpawnGroup, setSpawnGroup,
  getSpawnOgfGroup, setSpawnOgfGroup,
  getPatrolGroup, setPatrolGroup,
  getAutoSaveTimer, setAutoSaveTimer,
  getLevelLoadToken, incLevelLoadToken,
  getLevelLoading, setLevelLoading,
  updateSpawnSaveButtonState,
} from "./map_viewport_state.js";
import { disposeStudioObject3D } from "./map_texture_cache.js";
import { createLevelProgress, createLevelTextures } from "./map_viewport_level_progress.js";
import { buildLevelMeshes } from "./map_viewport_level_meshes.js";
import { buildLevelEntities, finalizeLevelLoad } from "./map_viewport_level_entities.js";

window.cancelLevelLoad = cancelLevelLoad;
window.loadLevel3D = loadLevel3D;
window.loadLevel3DInner = loadLevel3DInner;
window.describeLevelPartialLoad = describeLevelPartialLoad;

// Paket AH: cancel a running level load.  The AbortController stops the
// level-data fetches; texture loads already started are discarded by the
// load-token guard when they arrive.
window.__levelLoadAbort = null;
export function cancelLevelLoad() {
  const ref = window.__levelLoadAbort;
  if (!ref || !getLevelLoading()) return false;
  ref.cancelled = true;
  const btn = document.getElementById('btnCancelLevelLoad');
  if (btn) { btn.disabled = true; btn.textContent = 'Cancelling…'; }
  ref.controller.abort();
  return true;
}

export async function loadLevel3D(levelName) {
  const loadToken = incLevelLoadToken();
  setLevelLoading(true);
  window.__levelLoading = true;
  const autoSaveTimer = getAutoSaveTimer();
  if (autoSaveTimer) { clearTimeout(autoSaveTimer); setAutoSaveTimer(null); }
  updateSpawnSaveButtonState();
  const abortRef = {
    token: loadToken, level: levelName, cancelled: false,
    controller: new AbortController(),
  };
  window.__levelLoadAbort = abortRef;
  const cancelBtn = document.getElementById('btnCancelLevelLoad');
  if (cancelBtn) {
    cancelBtn.style.display = '';
    cancelBtn.disabled = false;
    cancelBtn.textContent = 'Cancel load';
  }
  try {
    await loadLevel3DInner(levelName, loadToken, abortRef.controller.signal);
  } catch (err) {
    if (loadToken === getLevelLoadToken()) {
      const meta = document.getElementById('infoLevelMeta');
      if (abortRef.cancelled || (err && err.name === 'AbortError')) {
        if (meta) meta.textContent = `Level load cancelled (${levelName}) — viewport cleared, Save is blocked until a level loads successfully. Pick a level to load again.`;
        window.showStudioToast?.(`Level load cancelled (${levelName}). Save stays blocked until a level loads successfully.`, false);
      } else {
        if (meta) meta.textContent = `Level load failed for ${levelName}: ${err.message || err} — Save is blocked until a level loads successfully.`;
        window.showStudioToast?.(`Level load failed (${levelName}): ${err.message || err}`, true);
      }
    }
  } finally {
    if (window.__levelLoadAbort === abortRef) {
      window.__levelLoadAbort = null;
    }
    if (loadToken === getLevelLoadToken()) {
      setLevelLoading(false);
      window.__levelLoading = false;
      if (cancelBtn) cancelBtn.style.display = 'none';
      if (window.__levelLoadTimer) {
        clearInterval(window.__levelLoadTimer);
        window.__levelLoadTimer = null;
      }
      updateSpawnSaveButtonState();
    }
  }
}

// Paket AP: honest partial level loads.  level.geom / level.ai are
// optional overlays; missing (404) is a meta note only, a backend/network
// error is a meta note plus a toast.
export function describeLevelPartialLoad(geomState, aiState, aiData) {
  const notes = [];
  const errors = [];
  if (geomState && geomState.status === 'missing') {
    notes.push('no level.geom (plain CFORM buildings)');
  } else if (geomState && geomState.status === 'error') {
    const n = `level.geom unavailable: ${geomState.detail || 'unknown error'} (plain CFORM buildings)`;
    notes.push(n); errors.push(n);
  }
  if (aiState && aiState.status === 'missing') {
    notes.push('no level.ai (AI overlay empty)');
  } else if (aiState && aiState.status === 'error') {
    const n = `level.ai unavailable: ${aiState.detail || 'unknown error'} (AI overlay empty)`;
    notes.push(n); errors.push(n);
  } else if (aiData && Number.isFinite(aiData.total_nodes)
      && Number.isFinite(aiData.sampled_nodes)
      && aiData.sampled_nodes < aiData.total_nodes) {
    notes.push(`AI points sampled ${aiData.sampled_nodes.toLocaleString('en-US')}/${aiData.total_nodes.toLocaleString('en-US')}`);
  }
  return {
    notes,
    toast: errors.length
      ? `Level partially loaded: ${errors.join('; ')}. Reload the level to retry.`
      : null,
  };
}

async function loadLevel3DInner(levelName, loadToken, loadSignal) {
  const isCurrent = () => loadToken === getLevelLoadToken();
  const _throwIfCancelled = () => {
    if (loadSignal && loadSignal.aborted) {
      const e = new Error('cancelled');
      e.name = 'AbortError';
      throw e;
    }
  };
  window.__level3DLoadedOnce = true;
  window.clearMapViewportEmptyState?.();
  setCurrentLevel(levelName);
  if (typeof window.syncEdenCampaignForLevel === 'function') window.syncEdenCampaignForLevel(levelName);
  setSpawnOgfLoadedCount(0);
  document.getElementById('currentLevelBadge').textContent = levelName;
  document.getElementById('infoLevelName').textContent = levelName;
  const uiFilterLevels = window.filterLevels;
  if (typeof uiFilterLevels === 'function') uiFilterLevels();

  // Clear old meshes
  const meshes = getCformMeshes();
  for (let i = 0; i < 6; i++) {
    if (meshes[i]) {
      window.mapScene.remove(meshes[i]);
      disposeStudioObject3D(meshes[i], true);
      meshes[i] = null;
    }
  }
  if (window.aiPoints) { window.mapScene.remove(window.aiPoints); disposeStudioObject3D(window.aiPoints); window.aiPoints = null; }
  const sg = getSpawnGroup();
  if (sg) { window.mapScene.remove(sg); disposeStudioObject3D(sg); setSpawnGroup(null); }
  const og = getSpawnOgfGroup();
  if (og) { window.mapScene.remove(og); disposeStudioObject3D(og); setSpawnOgfGroup(null); }
  const pg = getPatrolGroup();
  if (pg) { window.mapScene.remove(pg); disposeStudioObject3D(pg); setPatrolGroup(null); }

  // Paket P cold start: honest load progress.
  const _metaEl = document.getElementById('infoLevelMeta');
  const _loadT0 = performance.now();
  const tracker = createLevelProgress({
    levelName, loadToken, metaEl: _metaEl, loadT0: _loadT0, isCurrent,
  });
  tracker.start();
  const { splatPromise, terrainShaderPromise } = createLevelTextures({
    levelName, tracker,
  });

  const _optionalFetch = (url) => fetch(url, { signal: loadSignal })
    .then((res) => ({ res, fetchError: null }))
    .catch((fetchError) => ({ res: null, fetchError }));
  const lvlEnc = encodeURIComponent(levelName);
  const [cformRes, geomFetch, aiFetch, spRes] = await Promise.all([
    fetch(`/api/level_cform_bin/${lvlEnc}`, { signal: loadSignal }),
    _optionalFetch(`/api/level_geom/${lvlEnc}`),
    _optionalFetch(`/api/level_ai/${lvlEnc}?max_nodes=25000`),
    fetch(`/api/level_spawns/${lvlEnc}`, { signal: loadSignal })
  ]);
  const geomRes = geomFetch.res;
  const aiRes = aiFetch.res;
  _throwIfCancelled();
  if (!isCurrent()) return;
  try {
    const texHdr = geomRes && geomRes.headers.get('X-Studio-Geom-Textures');
    const m = texHdr && texHdr.match(/kept=(\d+);total=(\d+);dropped=(\d+);dropped_indices=(\d+)/);
    if (m && Number(m[3]) > 0) {
      const msg = `Atlas cap: ${m[1]} of ${m[2]} level textures shown; ${m[3]} textures (${m[4]} indices) dropped with their geometry.`;
      console.warn(msg);
      window.showStudioToast?.(msg, true);
    }
  } catch (e) { /* header is advisory only */ }
  if (!cformRes.ok) throw new Error(`CFORM request failed (HTTP ${cformRes.status})`);
  if (!spRes.ok) throw new Error(`Spawn request failed (HTTP ${spRes.status})`);
  const [cformBuf, geomBuf, aiDataRaw, spData] = await Promise.all([
    cformRes.arrayBuffer(),
    (geomRes && geomRes.ok) ? geomRes.arrayBuffer().catch(() => null)
      : Promise.resolve(null),
    aiRes ? aiRes.json().catch(() => null) : Promise.resolve(null),
    spRes.json().catch(() => null)
  ]);
  let geomState = { status: 'ok' };
  if (geomFetch.fetchError) {
    geomState = { status: 'error', detail: String(geomFetch.fetchError.message || geomFetch.fetchError) };
  } else if (!geomRes.ok) {
    geomState = geomRes.status === 404
      ? { status: 'missing' }
      : { status: 'error', detail: `HTTP ${geomRes.status}` };
  } else if (!geomBuf || geomBuf.byteLength <= 16) {
    geomState = { status: 'error', detail: 'empty/truncated response' };
  }
  let aiState = { status: 'ok' };
  if (aiFetch.fetchError) {
    aiState = { status: 'error', detail: String(aiFetch.fetchError.message || aiFetch.fetchError) };
  } else if (!aiRes.ok) {
    const detail = (aiDataRaw && aiDataRaw.error) || `HTTP ${aiRes.status}`;
    aiState = aiRes.status === 404
      ? { status: 'missing', detail }
      : { status: 'error', detail };
  } else if (!aiDataRaw || !Array.isArray(aiDataRaw.positions)) {
    aiState = { status: 'error', detail: 'invalid response (no positions)' };
  }
  _throwIfCancelled();
  if (!isCurrent()) return;
  if (!spData || !Array.isArray(spData.spawns)) {
    throw new Error('Spawn response is not a valid spawn list');
  }
  if (!cformBuf || cformBuf.byteLength <= 60) {
    throw new Error('CFORM response is empty or truncated');
  }
  const aiData = (aiDataRaw && Array.isArray(aiDataRaw.positions))
    ? aiDataRaw
    : { positions: [], covers: [], total_nodes: 0 };
  window.__levelLoadPhase = 'building meshes'; tracker.showPhase('building meshes');
  const built = buildLevelMeshes({
    levelName, loadToken, meshes, cformBuf, geomBuf, geomState,
    splatPromise, terrainShaderPromise, tracker,
  });
  const { geomState: resolvedGeomState, geomEarly, catCounts, totalTriangles, bounds } = built;

  buildLevelEntities({ levelName, loadToken, aiData, spData });
  finalizeLevelLoad({
    levelName, loadToken,
    geomState: resolvedGeomState, aiState, aiData, spData,
    meshes, geomEarly, catCounts, totalTriangles, bounds,
    tracker, isCurrent,
    describePartialLoad: describeLevelPartialLoad,
  });
}