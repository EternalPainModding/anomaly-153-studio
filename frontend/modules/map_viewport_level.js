/** frontend/modules/map_viewport_level.js  (M2.3: map_viewport.js split)
 * World-tab level loading pipeline: loadLevel3D / loadLevel3DInner /
 * cancelLevelLoad / describeLevelPartialLoad. Mutates World-tab state
 * through map_viewport_state.js setters and drives the Three.js scene
 * (mapScene, mapRenderer, mapCamera, transformControl, cformMeshes, ...)
 * exposed on window by map_viewport.js.
 */
"use strict";

import {
  getOverviewData, setOverviewData,
  getAllLevels, setAllLevels,
  getCurrentLevel, setCurrentLevel,
  getCurrentSpawns, setCurrentSpawns,
  getCurrentPatrols, setCurrentPatrols,
  getSelectedSpawnIndex, setSelectedSpawnIndex,
  getLevelLoadToken, incLevelLoadToken,
  getLevelLoading, setLevelLoading,
  getLoadedLevelName, setLoadedLevelName,
  getLevelBoundsCenter, setLevelBoundsCenter,
  getSpawnGroup, setSpawnGroup,
  getSpawnOgfGroup, setSpawnOgfGroup,
  getPatrolGroup, setPatrolGroup,
  getSpawnOgfLoadedCount, setSpawnOgfLoadedCount,
  getSpawnListCategory, setSpawnListCategory,
  getCformMeshes, getCformTriMats, getCformTriSectors,
  getAutoSaveTimer, setAutoSaveTimer,
  updateSpawnSaveButtonState,
  rebuildSpawnMarkers, filterSpawns,
  syncSpawn3DAndMarkerPositions, selectSpawn,
  triggerAutoSaveSpawns, clearInspector,
  updateUndoRedoButtons, getStaticVisual,
  loadSpawn3DModelsBatch, onToggleSpawnModels,
  spawnSingle3DOgfInMap,
  normalizeSpawnObject, renderSpawnList,
} from "./map_viewport_state.js";
import { toggleMapLayers, studioPlainTexturesActive } from "./map_viewport_view.js";
import { disposeStudioObject3D } from "./map_texture_cache.js";
import {
  computePropsTriangleCount,
  formatTriangleThousands,
} from "./level_viewport_stats.js";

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
  let _pendingTextures = 0;
  let _texFailures = 0;
  const _texFailed = (what) => {
    _texFailures++;
    console.warn(what, 'failed to load for', levelName);
    if (_texFailures === 1 && loadToken === getLevelLoadToken()) {
      window.showStudioToast?.(
        `Some level textures failed to load (${levelName}) -- `
        + 'affected geometry stays plain/grey. See console.', true);
    }
  };
  let _finalMetaText = null;
  const _showLoadPhase = (phase) => {
    if (loadToken !== getLevelLoadToken()) return;
    _metaEl.textContent = `Loading ${levelName}: ${phase} (${((performance.now() - _loadT0) / 1000).toFixed(1)}s`
      + (_pendingTextures > 0 ? `, ${_pendingTextures} texture(s) pending` : '')
      + ')...';
  };
  const _textureDone = () => {
    _pendingTextures = Math.max(0, _pendingTextures - 1);
    if (loadToken !== getLevelLoadToken()) return;
    window.__pendingLevelTextures = _pendingTextures;
    if (_finalMetaText !== null) {
      _metaEl.textContent = _finalMetaText
        + (_pendingTextures > 0
          ? ` · loading textures (${_pendingTextures} pending, ${((performance.now() - _loadT0) / 1000).toFixed(1)}s)...`
          : '');
    }
  };
  window.__pendingLevelTextures = 0;
  _showLoadPhase('level data (CFORM, geometry, AI, spawns)');
  if (window.__levelLoadTimer) clearInterval(window.__levelLoadTimer);
  window.__levelLoadTimer = setInterval(() => {
    if (loadToken !== getLevelLoadToken() || _finalMetaText !== null) {
      clearInterval(window.__levelLoadTimer);
      window.__levelLoadTimer = null;
      return;
    }
    _showLoadPhase(window.__levelLoadPhase || 'level data (CFORM, geometry, AI, spawns)');
  }, 500);
  window.__levelLoadPhase = 'level data (CFORM, geometry, AI, spawns)';

  const lvlEnc = encodeURIComponent(levelName);
  _pendingTextures++;
  window.__pendingLevelTextures = _pendingTextures;
  const _splatTexPromise = new Promise((resolve) => {
    new THREE.TextureLoader().load(
      `/api/texture/terrain_splat?level=${lvlEnc}`,
      (tex) => resolve(tex),
      undefined,
      () => { _texFailed('Terrain splat texture'); resolve(null); });
  });
  _splatTexPromise.then(() => _textureDone());

  const _terrainFallbackColors = ['#6f7a52', '#777873', '#7d6a4f', '#5d4f3d'];
  const _loadTerrainTex = (rel, srgb, repeat, fallbackColor) => new Promise((resolve) => {
    new THREE.TextureLoader().load(
      `/api/texture/${encodeURIComponent(rel)}?level=${lvlEnc}`,
      (tex) => {
        if (srgb) tex.encoding = THREE.sRGBEncoding;
        tex.wrapS = tex.wrapT = repeat ? THREE.RepeatWrapping : THREE.ClampToEdgeWrapping;
        tex.anisotropy = 8;
        resolve(tex);
      },
      undefined,
      () => {
        if (!fallbackColor) { resolve(null); return; }
        const c = document.createElement('canvas');
        c.width = c.height = 4;
        const g = c.getContext('2d');
        g.fillStyle = fallbackColor; g.fillRect(0, 0, 4, 4);
        const tex = new THREE.CanvasTexture(c);
        tex.encoding = THREE.sRGBEncoding;
        tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
        resolve(tex);
      });
  });
  _pendingTextures++;
  window.__pendingLevelTextures = _pendingTextures;
  const _terrainShaderPromise = fetch(`/api/terrain_textures/${lvlEnc}`)
    .then(res => { if (!res.ok) throw new Error(`terrain set HTTP ${res.status}`); return res.json(); })
    .then(async (set) => {
      const [baseTex, maskTex, ...detailTex] = await Promise.all([
        _loadTerrainTex(set.base, true, false, null),
        _loadTerrainTex(set.mask, false, false, null),
        ...set.details.map((d, i) =>
          _loadTerrainTex(d.texture, true, true, _terrainFallbackColors[i])),
      ]);
      if (!baseTex || !maskTex) return null;
      const mat = new THREE.ShaderMaterial({
        fog: true,
        side: THREE.DoubleSide,
        polygonOffset: true,
        polygonOffsetFactor: 2,
        polygonOffsetUnits: 2,
        uniforms: Object.assign(
          THREE.UniformsUtils.clone(THREE.UniformsLib.fog),
          {
            baseMap: { value: baseTex },
            maskMap: { value: maskTex },
            detailR: { value: detailTex[0] },
            detailG: { value: detailTex[1] },
            detailB: { value: detailTex[2] },
            detailA: { value: detailTex[3] },
            detailRepeat: { value: new THREE.Vector2(40, 40) },
          }),
        vertexShader: [
          'varying vec2 vUvT;',
          '#include <fog_pars_vertex>',
          'void main() {',
          '  vUvT = uv;',
          '  vec4 mvPosition = modelViewMatrix * vec4(position, 1.0);',
          '  gl_Position = projectionMatrix * mvPosition;',
          '  #include <fog_vertex>',
          '}',
        ].join('\n'),
        fragmentShader: [
          'uniform sampler2D baseMap;',
          'uniform sampler2D maskMap;',
          'uniform sampler2D detailR;',
          'uniform sampler2D detailG;',
          'uniform sampler2D detailB;',
          'uniform sampler2D detailA;',
          'uniform vec2 detailRepeat;',
          'varying vec2 vUvT;',
          '#include <fog_pars_fragment>',
          'void main() {',
          '  vec4 base = texture2D(baseMap, vUvT);',
          '  vec4 mask = texture2D(maskMap, vUvT);',
          '  float wSum = mask.r + mask.g + mask.b + mask.a;',
          '  vec4 w = wSum > 0.001 ? mask / wSum : vec4(1.0, 0.0, 0.0, 0.0);',
          '  vec2 duv = vUvT * detailRepeat;',
          '  vec3 detail = texture2D(detailR, duv).rgb * w.r',
          '    + texture2D(detailG, duv).rgb * w.g',
          '    + texture2D(detailB, duv).rgb * w.b',
          '    + texture2D(detailA, duv).rgb * w.a;',
          '  vec3 col = base.rgb * detail * 1.5;',
          '  gl_FragColor = vec4(col, 1.0);',
          '  #include <tonemapping_fragment>',
          '  #include <encodings_fragment>',
          '  #include <fog_fragment>',
          '}',
        ].join('\n'),
      });
      mat.userData.isTerrainShader = true;
      return mat;
    })
    .catch(() => null);
  _terrainShaderPromise.then(() => _textureDone());

  const _optionalFetch = (url) => fetch(url, { signal: loadSignal })
    .then((res) => ({ res, fetchError: null }))
    .catch((fetchError) => ({ res: null, fetchError }));
  const [cformRes, geomFetch, aiFetch, spRes] = await Promise.all([
    fetch(`/api/level_cform_bin/${lvlEnc}`, { signal: loadSignal }),
    _optionalFetch(`/api/level_geom/${lvlEnc}`),
    _optionalFetch(`/api/level_ai/${lvlEnc}?max_nodes=25000`),
    fetch(`/api/level_spawns/${lvlEnc}`, { signal: loadSignal })
  ]);
  const geomRes = geomFetch.res;
  const aiRes = aiFetch.res;
  _throwIfCancelled();
  if (loadToken !== getLevelLoadToken()) return;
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
  if (loadToken !== getLevelLoadToken()) return;
  if (!spData || !Array.isArray(spData.spawns)) {
    throw new Error('Spawn response is not a valid spawn list');
  }
  if (!cformBuf || cformBuf.byteLength <= 60) {
    throw new Error('CFORM response is empty or truncated');
  }
  const aiData = (aiDataRaw && Array.isArray(aiDataRaw.positions))
    ? aiDataRaw
    : { positions: [], covers: [], total_nodes: 0 };
  window.__levelLoadPhase = 'building meshes';
  _showLoadPhase('building meshes');

  let minX = -200, minY = -20, minZ = -200, maxX = 200, maxY = 50, maxZ = 200;
  let totalVertices = 0, totalTriangles = 0;
  let catCounts = [0, 0, 0, 0, 0, 0];

  // Parse the multi-layer binary CFORM payload.
  if (cformBuf && cformBuf.byteLength > 60) {
    const _decodeT0 = performance.now();
    const cform = window.StudioPayload.decodeCform(cformBuf);
    totalVertices = cform.verts;
    totalTriangles = cform.faces;
    minX = cform.bbox.minX; minY = cform.bbox.minY; minZ = cform.bbox.minZ;
    maxX = cform.bbox.maxX; maxY = cform.bbox.maxY; maxZ = cform.bbox.maxZ;
    catCounts = cform.catCounts;
    const rawPositions = cform.positions;
    const posAttr = new THREE.BufferAttribute(rawPositions, 3);
    const colAttr = new THREE.BufferAttribute(cform.colors, 3, cform.colorsNormalised);
    window.__payloadDecodeMs = Object.assign(window.__payloadDecodeMs || {}, {
      cform: Math.round(performance.now() - _decodeT0),
      cformPacked: cform.packed, cformBytes: cformBuf.byteLength,
      cformPosPacked: cform.posPacked, cformPosRawBlocks: cform.posRawBlocks,
      cformIndexPacked: cform.indexPacked, cformIndexBytes: cform.indexBytes,
    });

    let _geomEarly = null;
    let _atlasEarly = null;
    if (geomBuf && geomBuf.byteLength > 16) {
      try {
        const _gT0 = performance.now();
        _geomEarly = window.StudioPayload.decodeGeom(geomBuf);
        window.__payloadDecodeMs = Object.assign(window.__payloadDecodeMs || {}, {
          geom: Math.round(performance.now() - _gT0),
          geomPacked: _geomEarly.packed, geomBytes: geomBuf.byteLength,
          geomPosPacked: _geomEarly.posPacked, geomPosRawBlocks: _geomEarly.posRawBlocks,
          geomIndexPacked: _geomEarly.indexPacked, geomIndexBytes: _geomEarly.indexBytes,
          geomTileFromMeta: _geomEarly.tileFromMeta,
        });
      } catch (e) {
        console.error('Level geometry payload rejected:', e.message);
        geomState = { status: 'error', detail: `corrupt payload (${e.message})` };
        window.showStudioToast?.('Level geometry payload is corrupt; showing plain CFORM buildings.', true);
      }
    }
    if (_geomEarly && _geomEarly.hasTile && Array.isArray(_geomEarly.groupsMeta)) {
      const pageRanges = [];
      let maxAtlasPage = 0;
      for (const g of _geomEarly.groupsMeta) {
        const page = (typeof g.page === 'number') ? g.page
          : Math.floor(((typeof g.tile_idx === 'number') ? g.tile_idx : 0) / 256);
        if (page > maxAtlasPage) maxAtlasPage = page;
        if (!pageRanges[page]) pageRanges[page] = { start: g.start, count: 0 };
        pageRanges[page].count += g.count;
      }
      if (pageRanges.length > 0) {
        const matArray = Array.from(
          { length: maxAtlasPage + 1 },
          () => new THREE.MeshLambertMaterial({
            color: 0xbdbcb2, side: THREE.DoubleSide
          }),
        );
        _atlasEarly = { pageRanges, matArray };
        window._currentLevelGeomAtlasPages = [];
        window._currentLevelGeomAtlasPageCount = maxAtlasPage + 1;
        for (let page = 0; page <= maxAtlasPage; page++) {
          const range = pageRanges[page];
          if (!range) continue;
          _pendingTextures++;
          window.__pendingLevelTextures = _pendingTextures;
          fetch(`/api/texture/level_geom_atlas?level=${encodeURIComponent(levelName)}&page=${page}&v=16`)
            .then(res => {
              const hdr = res.headers.get('X-Studio-Atlas') || '';
              const mm = hdr.match(/missing=(\d+);built=(\d+)/);
              if (mm && Number(mm[1]) > 0 && !window._atlasMissingToastShown) {
                window._atlasMissingToastShown = true;
                window.showStudioToast?.(
                  `${mm[1]} of ${mm[2]} level textures are missing in the mounted data `
                  + '(amber checker tiles). Connect a full Anomaly installation to fix.', true);
              }
              if (!res.ok) throw new Error(`atlas HTTP ${res.status}`);
              return res.blob();
            })
            .then(blob => new Promise((resolve, reject) => {
              new THREE.TextureLoader().load(URL.createObjectURL(blob), resolve, undefined, reject);
            }))
            .then(atlasTex => {
              _textureDone();
              if (loadToken !== getLevelLoadToken() || window.currentLevel !== levelName) return;
              atlasTex.wrapS = THREE.ClampToEdgeWrapping;
              atlasTex.wrapT = THREE.ClampToEdgeWrapping;
              atlasTex.encoding = THREE.sRGBEncoding;
              atlasTex.flipY = true;
              atlasTex.anisotropy = 8;
              atlasTex.generateMipmaps = true;
              atlasTex.minFilter = THREE.LinearMipmapLinearFilter;
              atlasTex.magFilter = THREE.LinearFilter;
              const mat = new THREE.MeshLambertMaterial({
                map: atlasTex,
                color: 0xffffff,
                emissive: 0x141810,
                side: THREE.DoubleSide,
                alphaTest: 0.35
              });
              mat.extensions = { derivatives: true };
              mat.onBeforeCompile = (shader) => {
                const uvRescale = _geomEarly.packed
                  ? '\n#ifdef USE_MAP\n vUv = uv * 0.001953125;\n#endif'
                  : '';
                shader.vertexShader = 'attribute vec2 aTile;\nvarying vec2 vTile;\n'
                  + shader.vertexShader.replace(
                    '#include <uv_vertex>',
                    '#include <uv_vertex>\n vTile = aTile;' + uvRescale);
                shader.fragmentShader = 'varying vec2 vTile;\n'
                  + shader.fragmentShader.replace(
                    '#include <map_fragment>', [
                      '#ifdef USE_MAP',
                      ' vec2 tileUv = clamp(fract(vUv), vec2(0.001953125), vec2(0.998046875));',
                      ' vec2 atlasUv = (vTile + tileUv) * 0.0625;',
                      ' vec2 gradX = dFdx(vUv) * 0.0625;',
                      ' vec2 gradY = dFdy(vUv) * 0.0625;',
                      ' float gradLen = max(length(gradX), length(gradY));',
                      ' if (gradLen > 0.015625) { float gs = 0.015625 / gradLen; gradX *= gs; gradY *= gs; }',
                      '#if __VERSION__ >= 300',
                      ' vec4 sampledDiffuseColor = textureGrad(map, atlasUv, gradX, gradY);',
                      '#else',
                      ' vec4 sampledDiffuseColor = texture2D(map, atlasUv);',
                      '#endif',
                      ' diffuseColor *= mapTexelToLinear(sampledDiffuseColor);',
                      '#endif'
                    ].join('\n'));
              };
              mat.customProgramCacheKey = () => _geomEarly.packed ? 'level-geom-atlas-v2-packed' : 'level-geom-atlas-v1';
              matArray[page] = mat;
              window._currentLevelGeomAtlasPages[page] = atlasTex;
              if (page === 0) window._currentLevelGeomAtlas = atlasTex;
              const c0 = meshes[1];
              if (c0 && c0.material === matArray) {
                toggleMapLayers();
              }
            })
            .catch(() => {
              _textureDone();
              _texFailed(`Level geom atlas page ${page}`);
            });
        }
      }
    }

    // Ensure all terrain triangles (catCounts[0]) have consistent upward-facing winding.
    const allIndices = cform.indices;
    const terrainTriCount = catCounts[0] || 0;
    for (let t = 0; t < terrainTriCount; t++) {
      const base = t * 3;
      const i0 = allIndices[base], i1 = allIndices[base + 1], i2 = allIndices[base + 2];
      const ax = rawPositions[i0 * 3], az = rawPositions[i0 * 3 + 2];
      const bx = rawPositions[i1 * 3], bz = rawPositions[i1 * 3 + 2];
      const cx = rawPositions[i2 * 3], cz = rawPositions[i2 * 3 + 2];
      const ny = (bz - az) * (cx - ax) - (bx - ax) * (cz - az);
      if (ny < 0) {
        allIndices[base + 1] = i2;
        allIndices[base + 2] = i1;
      }
    }
    const fullGeom = new THREE.BufferGeometry();
    fullGeom.setAttribute('position', posAttr);
    fullGeom.setIndex(new THREE.BufferAttribute(allIndices, 1));
    fullGeom.computeVertexNormals();
    const normAttr = fullGeom.getAttribute('normal');

    let triOffset = 0;
    for (let c = 0; c < 6; c++) {
      const cnt = catCounts[c];
      getCformTriMats()[c] = null;
      getCformTriSectors()[c] = null;
      if (cnt > 0) {
        const subGeom = new THREE.BufferGeometry();
        subGeom.setAttribute('position', posAttr);
        subGeom.setAttribute('color', colAttr);
        subGeom.setAttribute('normal', normAttr);
        if (!window._cformTiledUVAttr || window._cformTiledUVCount !== totalVertices || window._cformTiledUVLevel !== levelName) {
          const uvTiled = new Float32Array(totalVertices * 2);
          const uvSplat = new Float32Array(totalVertices * 2);
          const uvBldg = new Float32Array(totalVertices * 2);
          const nArr = normAttr ? normAttr.array : null;
          const spanX = Math.max(1.0, maxX - minX);
          const spanZ = Math.max(1.0, maxZ - minZ);
          for (let vi = 0; vi < totalVertices; vi++) {
            const vx = rawPositions[vi * 3];
            const vy = rawPositions[vi * 3 + 1];
            const vz = rawPositions[vi * 3 + 2];
            const anx = nArr ? Math.abs(nArr[vi * 3]) : 0.0;
            const any = nArr ? Math.abs(nArr[vi * 3 + 1]) : 1.0;
            const anz = nArr ? Math.abs(nArr[vi * 3 + 2]) : 0.0;
            uvTiled[vi * 2]     = (vx + vy * 0.35) * 0.16;
            uvTiled[vi * 2 + 1] = (vz + vy * 0.35) * 0.16;
            uvSplat[vi * 2]     = (vx - minX) / spanX;
            uvSplat[vi * 2 + 1] = (vz - minZ) / spanZ;
            if (any > 0.62) {
              uvBldg[vi * 2]     = vx * 0.28;
              uvBldg[vi * 2 + 1] = vz * 0.28;
            } else if (anx > anz) {
              uvBldg[vi * 2]     = vz * 0.32;
              uvBldg[vi * 2 + 1] = vy * 0.32;
            } else {
              uvBldg[vi * 2]     = vx * 0.32;
              uvBldg[vi * 2 + 1] = vy * 0.32;
            }
          }
          window._cformTiledUVAttr = new THREE.BufferAttribute(uvTiled, 2);
          window._cformSplatUVAttr = new THREE.BufferAttribute(uvSplat, 2);
          window._cformBldgUVAttr  = new THREE.BufferAttribute(uvBldg, 2);
          window._cformTiledUVCount = totalVertices;
          window._cformTiledUVLevel = levelName;
        }
        subGeom.setAttribute('uv', (c === 0) ? window._cformSplatUVAttr : ((c === 1) ? window._cformBldgUVAttr : window._cformTiledUVAttr));
        const subIdx = allIndices.subarray(triOffset * 3, (triOffset + cnt) * 3);
        getCformTriMats()[c] = cform.triMats.subarray(triOffset, triOffset + cnt);
        getCformTriSectors()[c] = cform.triSectors.subarray(triOffset, triOffset + cnt);

        if (c === 0) {
          subGeom.setIndex(new THREE.BufferAttribute(subIdx, 1));
          const terrMat = new THREE.MeshLambertMaterial({
            color: 0xffffff,
            vertexColors: true,
            side: THREE.DoubleSide,
            polygonOffset: true,
            polygonOffsetFactor: 2,
            polygonOffsetUnits: 2
          });
          meshes[c] = new THREE.Mesh(subGeom, terrMat);
          _terrainShaderPromise.then(shaderMat => {
            if (!shaderMat) return;
            if (loadToken !== getLevelLoadToken() || window.currentLevel !== levelName) return;
            if (meshes[0] && window._satelliteViewEnabled !== false) {
              shaderMat.uniforms.detailRepeat.value.set(
                Math.max(4, (maxX - minX) / 14), Math.max(4, (maxZ - minZ) / 14));
              meshes[0].userData.texturedMaterial = shaderMat;
              if (!studioPlainTexturesActive()) {
                meshes[0].material = shaderMat;
              }
              window._currentTerrainShader = shaderMat;
              toggleMapLayers();
            }
          });
          _splatTexPromise.then(splatTex => {
            if (!splatTex) return;
            if (window._currentTerrainShader) return;
            if (loadToken !== getLevelLoadToken() || window.currentLevel !== levelName) return;
            splatTex.encoding = THREE.sRGBEncoding;
            splatTex.wrapS = THREE.ClampToEdgeWrapping;
            splatTex.wrapT = THREE.ClampToEdgeWrapping;
            splatTex.minFilter = THREE.LinearMipmapLinearFilter;
            splatTex.magFilter = THREE.LinearFilter;
            window._currentTerrainSplatTex = splatTex;
            if (meshes[0] && window._satelliteViewEnabled !== false) {
              meshes[0].material.map = splatTex;
              meshes[0].material.vertexColors = false;
              meshes[0].material.needsUpdate = true;
              toggleMapLayers();
            }
          });
        } else if (c === 1 && geomBuf && geomBuf.byteLength > 16) {
          const geom = _geomEarly;
          if (geom) {
            const hasTileAttr = geom.hasTile;
            const groupsMeta = geom.groupsMeta;
            const realGeom = new THREE.BufferGeometry();
            realGeom.setAttribute('position', new THREE.BufferAttribute(geom.positions, 3));
            realGeom.setAttribute('normal',   new THREE.BufferAttribute(geom.normals, 3, geom.normalsNormalised));
            realGeom.setAttribute('uv',       new THREE.BufferAttribute(geom.uvs, 2));
            if (hasTileAttr) {
              realGeom.setAttribute('aTile',  new THREE.BufferAttribute(geom.tiles, 2));
            }
            realGeom.setIndex(new THREE.BufferAttribute(geom.index, 1));
            window._currentLevelGeomGroups = groupsMeta;
            meshes[c] = new THREE.Mesh(realGeom, new THREE.MeshLambertMaterial({
              color: 0xbdbcb2, side: THREE.DoubleSide
            }));
            if (_atlasEarly) {
              realGeom.clearGroups();
              _atlasEarly.pageRanges.forEach((range, page) => {
                if (range) realGeom.addGroup(range.start, range.count, page);
              });
              meshes[1].material = _atlasEarly.matArray;
            }
          } else {
            subGeom.setIndex(new THREE.BufferAttribute(subIdx, 1));
            meshes[c] = new THREE.Mesh(subGeom, new THREE.MeshLambertMaterial({ vertexColors: true, side: THREE.DoubleSide }));
          }
        } else {
          subGeom.setIndex(new THREE.BufferAttribute(subIdx, 1));
          const isWater = (c === 2);
          const isFoliageOrBorder = (c >= 3);
          const mat = new THREE.MeshLambertMaterial({
            vertexColors: true,
            side: THREE.DoubleSide,
            transparent: isWater || isFoliageOrBorder,
            depthWrite: !(isWater || isFoliageOrBorder),
            polygonOffset: true,
            polygonOffsetFactor: -1,
            polygonOffsetUnits: -1,
            opacity: isWater ? 0.78 : ((c === 3 || c === 4) ? 0.45 : (c === 5 ? 0.35 : 1.0))
          });
          meshes[c] = new THREE.Mesh(subGeom, mat);
        }
        const layerChkIds = ['chkTerrain', 'chkBuildings', 'chkWater', 'chkTrees', 'chkBushes', 'chkBorders'];
        meshes[c].visible = document.getElementById(layerChkIds[c]) ? document.getElementById(layerChkIds[c]).checked : (c < 3);
        meshes[c].userData = { cformCategory: c };
        window.mapScene.add(meshes[c]);
      }
      triOffset += cnt;
    }
  }

  // 2. Build AI NavMesh Point Cloud
  window.aiPoints = null;
  window.lastAiData = aiData;
  if (aiData.positions && aiData.positions.length > 0) {
    const geom = new THREE.BufferGeometry();
    geom.setAttribute('position', new THREE.Float32BufferAttribute(aiData.positions, 3));
    const colors = [];
    for (let i = 0; i < aiData.covers.length; i++) {
      const c = aiData.covers[i];
      colors.push(0.15 + 0.3 * (1 - c), 0.7 + 0.25 * c, 0.95);
    }
    geom.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
    const mat = new THREE.PointsMaterial({ size: 0.24, sizeAttenuation: true, vertexColors: true, transparent: true, depthWrite: false, opacity: 0.28 });
    window.aiPoints = new THREE.Points(geom, mat);
    window.aiPoints.position.y += 0.35;
    window.mapScene.add(window.aiPoints);
  }

  // 3. Build Spawns + 3D OGF Group
  setCurrentSpawns((spData.spawns || []).map((sp, idx) => normalizeSpawnObject(sp, idx)));
  setCurrentPatrols(Array.isArray(spData.patrols) ? spData.patrols : Object.values(spData.patrols || {}));
  window.studioHistory?.clearKinds?.(['spawn', 'placed', 'visual']);
  updateUndoRedoButtons();
  document.getElementById('spawnCountBadge').textContent = getCurrentSpawns().length;
  const spawnOgfGroup = new THREE.Group();
  window.mapScene.add(spawnOgfGroup);
  setSpawnOgfGroup(spawnOgfGroup);
  rebuildSpawnMarkers();

  // 4. Build Patrol Paths
  const patrolGroup = new THREE.Group();
  const lineMat = new THREE.LineBasicMaterial({ color: 0xc58a3a, transparent: true, opacity: 0.55 });
  getCurrentPatrols().slice(0, 400).forEach((p, pIdx) => {
    if (p.points && p.points.length >= 2) {
      const pts = p.points.map(pt => { const c = pt.pos || pt.position || [0,0,0]; return new THREE.Vector3(c[0], c[1] + 0.6, c[2]); });
      const g = new THREE.BufferGeometry().setFromPoints(pts);
      const ln = new THREE.Line(g, lineMat);
      ln.userData = { patrolIndex: pIdx, patrolName: p.name, pointCount: p.points.length };
      patrolGroup.add(ln);
    }
  });
  window.mapScene.add(patrolGroup);
  setPatrolGroup(patrolGroup);

  const transitionCount = Array.isArray(spData.level_changers) ? spData.level_changers.length : 0;
  const spawnSourceNote = (spData.spawns_source === 'parsed_spawn_files'
    ? ' (parsed all.spawn/level.spawn, read-only)' : '')
    + (spData.warning ? ` (${spData.warning})` : '');
  const patrolNote = getCurrentPatrols().length > 400
    ? ` · Patrols shown 400/${getCurrentPatrols().length}` : '';
  const _partial = describeLevelPartialLoad(geomState, aiState, aiData);
  const _partialNote = _partial.notes.length
    ? ` · ${_partial.notes.join(' · ')}` : '';
  if (_partial.toast && loadToken === getLevelLoadToken()) {
    window.showStudioToast?.(_partial.toast, true);
  }
  const propsTris = computePropsTriangleCount({
    meshes,
    groupsMeta: _geomEarly && _geomEarly.groupsMeta,
    catCounts,
  });
  _finalMetaText =
    `${formatTriangleThousands(totalTriangles)} Tris (Terrain ${formatTriangleThousands(catCounts[0])}, Props ${formatTriangleThousands(propsTris)}, Bushes ${formatTriangleThousands(catCounts[4])} hidden) · ${(aiData.total_nodes || 0).toLocaleString('en-US')} AI · ${getCurrentSpawns().length} Spawns${transitionCount ? ` · ${transitionCount} Transitions` : ''}${patrolNote}${spawnSourceNote}${_partialNote}`;
  if (window.__levelLoadTimer) {
    clearInterval(window.__levelLoadTimer);
    window.__levelLoadTimer = null;
  }
  _metaEl.textContent = _finalMetaText
    + (_pendingTextures > 0
      ? ` · loading textures (${_pendingTextures} pending, ${((performance.now() - _loadT0) / 1000).toFixed(1)}s)...`
      : '');

  const cx = (minX + maxX) * 0.5;
  const cy = (minY + maxY) * 0.5;
  const cz = (minZ + maxZ) * 0.5;
  setLevelBoundsCenter([cx, cy, cz]);
  window.mapControls.target.set(cx, cy, cz);
  window.mapCamera.position.set(cx, cy + 160, cz + 240);
  window.mapControls.update();

  // M3.2 §5.2: a freshly loaded level starts with NO spawn selected.
  setSelectedSpawnIndex(-1);
  clearInspector();
  window.studioStore?.clearSelection();
  renderSpawnList(getCurrentSpawns());
  toggleMapLayers();
  if (loadToken !== getLevelLoadToken()) return;
  setLoadedLevelName(levelName);
  updateSpawnSaveButtonState();
  window.refreshPlacedObjectsForLevel?.(levelName).then(() => window.renderPlacedList?.());

  if (document.getElementById('chkSpawnModels').checked) {
    loadSpawn3DModelsBatch(35, loadToken);
  }
  if (window._realTexturesEnabled && typeof window.toggleRealTexturesAndGrass === 'function') {
    window._grassLoadedForLevel = null;
    window.toggleRealTexturesAndGrass(true);
  }
}
