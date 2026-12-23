/** frontend/modules/map_viewport.js  (M2.3 slice 25)
 * Tab 1: 3D map, spawns, level load, gizmo
 */
"use strict";

let overviewData = null;
let allLevels = [];
let currentLevel = "l01_escape";
let currentSpawns = [];
let currentPatrols = [];
let selectedSpawnIndex = -1;
// Level-Load-Race-Schutz: monotoner Token; nur der juengste Load darf
// Szene/Spawns ueberschreiben. Save ist gesperrt, solange das aktuelle
// Level nicht vollstaendig geladen ist (loadedLevelName !== currentLevel),
// damit nie Spawns von Level A als Level B gespeichert werden.
let levelLoadToken = 0;
let levelLoading = false;
let loadedLevelName = null;
let levelBoundsCenter = null;
let multiSelectedSpawnIndices = new Set();
const RAD2DEG = 180 / Math.PI;
const DEG2RAD = Math.PI / 180;

function syncMapSpawnStoreFromLocals() {
  if (typeof window === "undefined") return;
  window.studioStore?.syncMapSpawn?.({
    level: currentLevel,
    spawns: currentSpawns,
    selectedIndex: selectedSpawnIndex,
    spawnGroup,
    spawnOgfGroup,
  });
}

function publishMapSpawnBridge() {
  if (typeof window === "undefined") return;
  syncMapSpawnStoreFromLocals();
}

function installMapSpawnWindowAccessors() {
  if (typeof window === "undefined" || window.__mapSpawnAccessorsInstalled) return;
  window.__mapSpawnAccessorsInstalled = true;
  const defineRW = (name, getLocal, setLocal) => {
    Object.defineProperty(window, name, {
      configurable: true,
      enumerable: true,
      get: getLocal,
      set: (v) => {
        setLocal(v);
        syncMapSpawnStoreFromLocals();
      },
    });
  };
  defineRW("currentSpawns", () => currentSpawns, (v) => {
    currentSpawns = Array.isArray(v) ? v : [];
  });
  defineRW("selectedSpawnIndex", () => selectedSpawnIndex, (v) => {
    selectedSpawnIndex = Number(v);
    if (!Number.isFinite(selectedSpawnIndex)) selectedSpawnIndex = -1;
    selectedSpawnIndex = Math.trunc(selectedSpawnIndex);
  });
  defineRW("spawnGroup", () => spawnGroup, (v) => {
    spawnGroup = v ?? null;
  });
  defineRW("spawnOgfGroup", () => spawnOgfGroup, (v) => {
    spawnOgfGroup = v ?? null;
  });
}

function updateSpawnSaveButtonState() {
  const btn = document.getElementById('btnSaveSpawns');
  if (!btn) return;
  const blocked = levelLoading || loadedLevelName !== currentLevel;
  btn.disabled = blocked;
  btn.title = blocked ? 'Save blocked until the current level finished loading' : 'Save spawns for the loaded level';
}

// Three.js Map Scene
let mapScene, mapCamera, mapRenderer, mapControls, transformControl, raycaster, mouse;
let cformMeshes = [null, null, null, null, null, null]; // 6 category layers!
let cformTriMats = [null, null, null, null, null, null];
let cformTriSectors = [null, null, null, null, null, null];
let highlightTriMesh = null, selectionRingMesh = null, hoverRingMesh = null;
let aiPoints = null, lastAiData = null, spawnGroup = null, spawnOgfGroup = null, patrolGroup = null;
let editorMode = 'translate'; // 'translate' | 'rotate' | 'place'
let pointerDownPos = { x: 0, y: 0 };
const texLoader = new THREE.TextureLoader();
// Bounded LRU caches (Phase 1.6 performance): unbounded caches pinned
// every texture/model of every visited level for the whole session.
const loadedTexCache = window.createLruCache(256, (key, tex) => {
  if (tex && typeof tex.dispose === 'function') tex.dispose();
});
const loadedOgfPromiseCache = window.createLruCache(128);

// Dispose GPU resources of a removed subtree. Shared geometries/
// materials (marker/placed caches, flagged userData.shared) and cached
// textures (material.map from loadedTexCache) are NOT disposed - they
// are still in use elsewhere. Pass disposeTextures for per-level
// textures (CFORM satellite/atlas) that nobody else references.
function disposeStudioObject3D(root, disposeTextures = false) {
  if (!root || typeof root.traverse !== 'function') return;
  root.traverse((node) => {
    if (node.geometry && !node.geometry.userData?.shared) node.geometry.dispose();
    const mats = Array.isArray(node.material) ? node.material : (node.material ? [node.material] : []);
    mats.forEach((mat) => {
      if (mat.userData?.shared) return;
      if (disposeTextures && mat.map && typeof mat.map.dispose === 'function') mat.map.dispose();
      mat.dispose();
    });
  });
}
window.disposeStudioObject3D = disposeStudioObject3D;
let spawnOgfLoadedCount = 0;

function getThreeTexture(texPath, levelName) {
  if (!texPath) return null;
  const key = (levelName || '') + ':' + texPath;
  const cachedTex = loadedTexCache.get(key);
  if (cachedTex) return cachedTex;
  const url = `/api/texture/${encodeURIComponent(texPath)}` + (levelName ? `?level=${encodeURIComponent(levelName)}` : '');
  const tex = texLoader.load(url,
    () => {
      // NPOT + RepeatWrapping + mipmaps is an incomplete (black)
      // texture on WebGL1; WebGL2 (r128 default) handles it fine.
      const img = tex.image;
      const isPOT = img && (img.width & (img.width - 1)) === 0 && (img.height & (img.height - 1)) === 0;
      const webgl2 = !window.mapRenderer || !window.mapRenderer.capabilities || window.mapRenderer.capabilities.isWebGL2;
      if (!isPOT && !webgl2) {
        tex.wrapS = THREE.ClampToEdgeWrapping;
        tex.wrapT = THREE.ClampToEdgeWrapping;
        tex.generateMipmaps = false;
        tex.minFilter = THREE.LinearFilter;
        tex.needsUpdate = true;
      }
      if (window.ogfRenderer && window.ogfScene && window.ogfCamera) {
        window.ogfRenderer.render(window.ogfScene, window.ogfCamera);
      }
    },
    undefined,
    () => {
      // 404/500 JSON is not an image: without this the material kept an
      // empty texture (black model) and the broken entry stayed cached
      // forever.  Show an obvious placeholder and allow a later retry.
      console.warn('Texture failed to load, using placeholder:', texPath);
      // Paket AO: placeholder was console-only (grey checker model,
      // no user signal).  Toast once per session, not per texture.
      if (!window._texPlaceholderToastShown) {
        window._texPlaceholderToastShown = true;
        window.showStudioToast?.(
          'Some model textures failed to load -- affected models '
          + 'show a grey checker placeholder. See console.', true);
      }
      loadedTexCache.delete(key);
      const c = document.createElement('canvas');
      c.width = c.height = 64;
      const g = c.getContext('2d');
      g.fillStyle = '#777873'; g.fillRect(0, 0, 64, 64);
      g.fillStyle = '#777873'; g.fillRect(0, 0, 32, 32); g.fillRect(32, 32, 32, 32);
      tex.image = c;
      tex.needsUpdate = true;
    });
  tex.encoding = THREE.sRGBEncoding;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  // DirectX UVs (v=0 = top of DDS) + PNG top row first: flipY must be
  // false here.  (Level-geom atlas tiles use flipY=true because the
  // native extractor already emits v' = 1 - v; grass UVs must NOT be
  // pre-flipped for this loader.)
  tex.flipY = false;
  tex.anisotropy = 8;
  loadedTexCache.set(key, tex);
  return tex;
}

function switchTab(tab) {
  document.querySelectorAll('.workspace').forEach(el => el.classList.remove('active'));
  document.querySelectorAll('.nav-btn').forEach(el => el.classList.remove('active'));
  const targetEl = document.getElementById('tab-' + tab);
  if (targetEl) targetEl.classList.add('active');
  if (tab === 'ogf') {
    const oc = document.getElementById('ogfCanvas');
    const ogfRenderer = window.ogfRenderer;
    const ogfCamera = window.ogfCamera;
    const ogfScene = window.ogfScene;
    if (oc && ogfRenderer && ogfCamera) {
      const ow = oc.clientWidth || 960, oh = oc.clientHeight || 640;
      ogfCamera.aspect = ow / oh;
      ogfCamera.updateProjectionMatrix();
      ogfRenderer.setSize(ow, oh, false);
      ogfRenderer.domElement.style.cssText = 'width:100%;height:100%;display:block;';
      if (window.ogfControls) window.ogfControls.update();
      if (ogfScene) ogfRenderer.render(ogfScene, ogfCamera);
    }
    const ogfListEl = document.getElementById('ogfList');
    if (ogfListEl && !ogfListEl.querySelector('.list-item') && typeof window.searchOgfList === 'function') {
      window.searchOgfList();
    }
    if (!window.ogfGroup && typeof window.loadOgfModel === 'function') {
      // Paket S QA-05: opening the tab must not toast an error for the
      // default model when only addon data is mounted; the inspector
      // already shows the honest empty state (B-05).
      window.loadOgfModel(
        window.currentOgfPath || 'dynamics/weapons/wpn_ak74/wpn_ak74.ogf', null, { silent: true });
    }
  } else if (tab === 'ltx') {
    // Paket V: the override list is per active project; refresh it
    // whenever the tab opens so a project switch cannot leave a
    // stale list (and stale delete buttons) on screen.
    if (typeof window.refreshLtxOverrides === 'function') window.refreshLtxOverrides();
  } else if (tab === 'map') {
    if (!window.__level3DLoadedOnce && overviewData && typeof loadLevel3D === 'function') {
      window.__level3DLoadedOnce = true;
      loadLevel3D(window.currentLevel || 'l01_escape');
    }
    const mc = document.getElementById('mapCanvas');
    if (mc && mapRenderer && mapCamera) {
      const mw = mc.clientWidth || 960, mh = mc.clientHeight || 640;
      mapCamera.aspect = mw / mh;
      mapCamera.updateProjectionMatrix();
      mapRenderer.setSize(mw, mh, false);
      mapRenderer.domElement.style.cssText = 'width:100%;height:100%;display:block;';
      if (mapControls) mapControls.update();
      if (mapScene) mapRenderer.render(mapScene, mapCamera);
    }
  }
  requestAnimationFrame(() => {
    window.dispatchEvent(new Event('resize'));
  });
}

async function initApp() {
  setLanguage(currentLang);
  initMap3D();
  window.initOgf3D?.();

  // Paket AM: an ok:false/network overview failure used to be
  // console-only and then read as "No levels found -- set the
  // Anomaly path", sending the user to Settings for a backend
  // error.  Say which one it is; the empty state below only
  // claims "no levels" when the overview really loaded empty.
  let overviewError = '';
  try {
    const res = await fetch('/api/overview');
    const data = await res.json().catch(() => null);
    if (!res.ok || !data || data.ok === false
        || !Array.isArray(data.levels)) {
      throw new Error((data && data.error) || `HTTP ${res.status}`);
    }
    overviewData = data;
    allLevels = overviewData.levels;
    renderLevelList(allLevels);
    renderAddonsPanel(overviewData.addons || []);
  } catch (e) {
    overviewError = String((e && e.message) || e);
    console.error('Overview load error:', e);
    window.showStudioToast?.(
      `Level overview could not be loaded (${overviewError}) -- ` +
      'no levels are shown; this is a backend error, not an ' +
      'empty installation. Reload to retry.', true);
  }

  setTimeout(() => {
    try {
      window.searchOgfList?.();
      window.loadOgfModel?.(window.currentOgfPath, null, { silent: true });
    } catch (e) {}
  }, 800);

  const spInit = new URLSearchParams(window.location.search);
  if (spInit.get('qa_auto') === '1' && typeof window.runFullMultiTabBrowserQA === 'function') {
    await window.runFullMultiTabBrowserQA();
  }
  if (spInit.get('tab') === 'ogf' && spInit.get('qa_snap') === '1') {
    window.switchTab('ogf');
    await window.loadOgfModel?.(window.currentOgfPath);
    const blkEarly = document.getElementById('qaLoadBlocker');
    if (blkEarly) { blkEarly.src = ''; blkEarly.remove(); }
  }
  // B-01: without a base installation l01_escape does not exist in
  // the mounted data; loading it anyway only produced a 404 toast on
  // every start. Prefer l01_escape when available, else the first
  // available level, else an honest empty state without a load.
  const levelKeyOf = (l) => (l && l.addon && l.addon !== 'anomaly153') ? `${l.addon}:${l.level}` : (l && l.level);
  // The static index lists all 34 base levels; only `available`
  // ones are actually in the mounted data (backend flag).
  const availableKeys = (allLevels || [])
    .filter((l) => l && l.available !== false)
    .map(levelKeyOf).filter(Boolean);
  const initLvl = spInit.get('level')
    || (availableKeys.includes('l01_escape') ? 'l01_escape' : availableKeys[0] || null);
  if (initLvl) {
    await loadLevel3D(initLvl);
  } else {
    const meta = document.getElementById('infoLevelMeta');
    if (meta) meta.textContent = overviewError
      ? `Level overview failed to load (${overviewError}). Nothing is shown; reload to retry -- do not change paths for this.`
      : 'No levels found in the mounted data. Set the Anomaly / addon path in Settings, then pick a level on the left.';
    const badge = document.getElementById('currentLevelBadge');
    if (badge) badge.textContent = 'no level';
  }
  // Default startup tab is owned by studio_v010_alpha.js (quests unless ?tab= is set).
  if (mapRenderer && mapScene && mapCamera) {
    mapRenderer.render(mapScene, mapCamera);
  }
  await new Promise(r => setTimeout(r, 350));
  if (mapRenderer && mapScene && mapCamera) {
    mapRenderer.render(mapScene, mapCamera);
    if (new URLSearchParams(window.location.search).get('qa') === '1') {
      try {
        const sp = new URLSearchParams(window.location.search);
        if (sp.get('cform_trees') === '1') {
          document.getElementById('chkTrees').checked = true;
          document.getElementById('chkBushes').checked = true;
          toggleMapLayers();
        }
        const camPreset = sp.get('cam');
        if (camPreset === 'farmhouse') {
          mapControls.target.set(-12, 5.5, 295);
          mapCamera.position.set(-12, 32, 235);
          mapControls.update();
        } else if (camPreset === 'rookie') {
          mapControls.target.set(-195.5, -18.5, -135.0);
          mapCamera.position.set(-182.0, -9.5, -114.0);
          mapControls.update();
        } else if (camPreset === 'tunnel') {
          mapControls.target.set(-76.2, -0.2, 159.6);
          mapCamera.position.set(-76.2, 1.4, 144.0);
          mapControls.update();
        }
        if (sp.get('grass') === '1' && typeof window.toggleRealTexturesAndGrass === 'function') {
          await window.toggleRealTexturesAndGrass(true);
          await new Promise(r => setTimeout(r, 850));
        }
        const reqTabSnap = sp.get('tab') || 'map';
        if (typeof window.switchTab === 'function') window.switchTab(reqTabSnap);
        await new Promise(r => setTimeout(r, 350));
        const mcEarly = document.getElementById('mapCanvas');
        if (mcEarly && mcEarly.clientWidth > 0 && mcEarly.clientHeight > 0) {
          mapCamera.aspect = mcEarly.clientWidth / mcEarly.clientHeight;
          mapCamera.updateProjectionMatrix();
          mapRenderer.setSize(mcEarly.clientWidth, mcEarly.clientHeight, false);
        }
        if (mapControls) mapControls.update();
        if (sp.get('demo_place') === '1' && typeof window.placeStudio3DObject === 'function') {
          try {
            await window.placeStudio3DObject({
              x: -192.5,
              y: -19.85,
              z: -132.5,
              section: 'stalker_sim_ecolog',
              mesh: 'actors\\stalker_ecologist\\stalker_ecolog.ogf',
              category: 'npc',
              rot_y: 35
            });
            if (typeof window.snapSelectedSpawnToGround === 'function') window.snapSelectedSpawnToGround();
          } catch (ePlace) { console.error(ePlace); }
          await new Promise(r => setTimeout(r, 750));
        }
        if (sp.get('demo_click_bldg') === '1' && cformMeshes[1] && typeof selectStaticLevelVisualFromHit === 'function') {
          try {
            if (camPreset === 'rookie') {
              mapControls.target.set(-195.5, -18.5, -135.0);
              mapCamera.position.set(-182.0, -9.5, -114.0);
              mapControls.update();
            }
            raycaster.setFromCamera(new THREE.Vector2(-0.15, 0.1), mapCamera);
            const bh = raycaster.intersectObject(cformMeshes[1], false);
            if (bh.length > 0) selectStaticLevelVisualFromHit(bh[0]);
          } catch (eBldg) { console.error(eBldg); }
          await new Promise(r => setTimeout(r, 250));
        }
        const mcSnap = document.getElementById('mapCanvas');
        if (mcSnap && mcSnap.clientWidth > 0 && mcSnap.clientHeight > 0) {
          mapCamera.aspect = mcSnap.clientWidth / mcSnap.clientHeight;
          mapCamera.updateProjectionMatrix();
          mapRenderer.setSize(mcSnap.clientWidth, mcSnap.clientHeight, false);
        }
        if (mapControls) mapControls.update();
        mapRenderer.render(mapScene, mapCamera);
        const snapUrl = mapRenderer.domElement.toDataURL('image/png');

        const snapImg = document.createElement('img');
        snapImg.src = snapUrl;
        snapImg.style.cssText = 'position:absolute;inset:0;width:100%;height:100%;object-fit:fill;pointer-events:none;z-index:2;';
        document.getElementById('mapCanvas').appendChild(snapImg);
        await new Promise(r => { snapImg.onload = r; setTimeout(r, 200); });
      } catch (e) { console.error(e); }
    }
  }
  // Paket D (B-01/B-02 rest): only auto-load the default model/config
  // when it is actually in the mounted data.  Fetching a base-game
  // file that cannot exist in addon-only data produced a start-up
  // 404 + console error even though the toast was already silent.
  const ogfMatches = await window.searchOgfList?.();
  const defaultOgf = 'dynamics/weapons/wpn_ak74/wpn_ak74.ogf';
  if (ogfMatches && ogfMatches.includes(defaultOgf)) {
    await window.loadOgfModel?.(defaultOgf, null, { silent: true });
  } else {
    const ogfTitle = document.getElementById('ogfTitle');
    if (ogfTitle) ogfTitle.textContent = 'No model loaded';
    const insp = document.getElementById('ogfInspector');
    if (insp) {
      insp.innerHTML = `<div class="stat-card">
        <div style="font-weight:700;margin-bottom:4px;">No model loaded yet</div>
        <div style="color:var(--text-muted);font-size:11px;line-height:1.55;">
          The default model <code>${escapeHtml(defaultOgf)}</code> was not found in the
          mounted model list (base-game file? set the Anomaly path in Settings).
          Pick a model from the list on the left.
        </div>
      </div>`;
    }
  }
  const ltxMatches = await searchLtxList();
  const defaultLtx = 'weapons/w_ak74.ltx';
  if (ltxMatches.includes(defaultLtx)) {
    await loadLtxFile(defaultLtx, { silent: true });
  } else {
    const statusEl = document.getElementById('ltxSaveStatus');
    if (statusEl) {
      statusEl.style.color = '#d29a86';
      statusEl.textContent = `No LTX loaded yet: ${defaultLtx} was not found in the mounted config list (base-game file? set the Anomaly path in Settings). Pick a file from the list.`;
    }
    const ltxTitle = document.getElementById('currentLtxPath');
    if (ltxTitle) ltxTitle.textContent = 'No LTX loaded';
  }
  if (new URLSearchParams(window.location.search).get('qa_auto') && typeof window.runFullMultiTabBrowserQA === 'function') {
    await window.runFullMultiTabBrowserQA();
  }
  const blk = document.getElementById('qaLoadBlocker');
  if (blk) { blk.src = ''; blk.remove(); }
}

function renderAddonsPanel(addons) {
  const container = document.getElementById('addonsListContainer');
  if (!container) return;
  container.innerHTML = '';
  addons.forEach(a => {
    const row = document.createElement('div');
    row.style.cssText = 'display:flex;justify-content:space-between;align-items:center;padding:10px;background:#292d30;border:1px solid var(--border);border-radius:4px;';
    row.innerHTML = `
      <div>
        <strong style="color:${a.ready ? 'var(--accent-green)' : 'var(--accent)'};">${escapeHtml(a.name)}</strong>
        <div style="font-size:11px;color:var(--text-muted);">Path: <code>${escapeHtml(a.path)}</code> ${a.source_path ? ' | Source: <code>' + escapeHtml(a.source_path) + '</code>' : ''}</div>
      </div>
      <span style="font-size:11px;padding:3px 8px;border-radius:4px;background:${a.ready ? 'rgba(169,178,135,0.18)' : 'rgba(197,138,58,0.18)'};color:${a.ready ? 'var(--accent-green)' : 'var(--accent)'};">
        ${a.ready ? 'READY (' + a.levels_count + ' Levels)' : 'SEPARATED / MODULAR'}
      </span>
    `;
    container.appendChild(row);
  });
}

function onAddonFilterChange() {
  const val = document.getElementById('addonSelector').value;
  const byAddon = overviewData?.levels_by_addon || {};
  allLevels = byAddon.anomaly153 || overviewData.levels || [];
  filterLevels();
  if (allLevels.length > 0) {
    const first = allLevels[0];
    const key = first.addon && first.addon !== 'anomaly153' ? `${first.addon}:${first.level}` : first.level;
    loadLevel3D(key);
  }
  const hud = document.getElementById('mapHud');
  if (hud) hud.textContent = `Active Profile: ${val} (${allLevels.length} Levels — strictly isolated in addons/)`;
}

const levelListState = { expanded: new Set(['base']) };
function renderLevelList(levels) {
  const container = document.getElementById('levelList');
  if (!container || !Array.isArray(levels)) return;
  container.innerHTML = '';
  const searching = Boolean(document.getElementById('levelSearch')?.value.trim());
  const groups = new Map();
  levels.forEach(l => {
    const key = l.available === false ? 'unavailable'
      : (l.addon && l.addon !== 'anomaly153') ? `addon:${l.addon}` : 'base';
    const label = key === 'base' ? 'Base Anomaly'
      : key === 'unavailable' ? 'Not in mounted data' : `Addon: ${l.addon}`;
    if (!groups.has(key)) groups.set(key, { key, label, items: [] });
    groups.get(key).items.push(l);
  });
  [...groups.values()].forEach(group => {
    const expanded = searching || levelListState.expanded.has(group.key)
      || group.items.some(l => l.level === currentLevel);
    const head = document.createElement('button');
    head.type = 'button'; head.className = 'spawn-group-head';
    head.setAttribute('aria-expanded', expanded ? 'true' : 'false');
    head.innerHTML = `<span class="spawn-group-caret">${expanded ? '▾' : '▸'}</span>`
      + `<span class="spawn-group-label">${escapeHtml(group.label)}</span>`
      + `<span class="spawn-group-count">${group.items.length}</span>`;
    head.onclick = () => {
      if (levelListState.expanded.has(group.key)) levelListState.expanded.delete(group.key);
      else levelListState.expanded.add(group.key);
      renderLevelList(levels);
    };
    container.appendChild(head);
    if (!expanded) return;
    group.items.forEach(l => {
      const div = document.createElement('div');
      div.className = 'list-item spawn-item' + (l.level === currentLevel ? ' selected' : '');
      const spCount = overviewData?.spawns_summary?.levels?.[l.level]?.spawns ?? l.spawns_count ?? 0;
      const tris = l.cform ? (l.cform.facecount / 1000).toFixed(0) + 'k tris' : '';
      const aiCnt = l.ai?.vertex_count ? (l.ai.vertex_count / 1000).toFixed(0) + 'k AI' : '0k AI';
      const unavailable = l.available === false;
      if (unavailable) div.style.opacity = '0.55';
      div.title = l.level;
      div.innerHTML = `<div class="spawn-main">
          <div class="spawn-name-row"><strong class="spawn-name">${escapeHtml(l.level)}</strong></div>
          <div class="sub spawn-meta">${unavailable ? 'not in mounted data' : `${tris} · ${aiCnt}`}</div>
        </div><span class="spawn-index">${unavailable ? '—' : spCount}</span>`;
      const lvlKey = (l.addon && l.addon !== 'anomaly153') ? `${l.addon}:${l.level}` : l.level;
      div.onclick = () => loadLevel3D(lvlKey);
      container.appendChild(div);
    });
  });
}

function filterLevels() {
  if (!Array.isArray(allLevels) || allLevels.length === 0) return;
  const searchEl = document.getElementById('levelSearch');
  const q = (searchEl ? searchEl.value : '').toLowerCase();
  renderLevelList(allLevels.filter(l => (l.level || '').toLowerCase().includes(q)));
}

function initMap3D() {
  installMapSpawnWindowAccessors();
  publishMapSpawnBridge();
  const container = document.getElementById('mapCanvas');
  mapScene = new THREE.Scene(); window.mapScene = mapScene;
  mapScene.background = new THREE.Color(0x202326);
  mapScene.fog = new THREE.FogExp2(0x202326, 0.00055);

  const initMw = Math.max(container.clientWidth || 0, 960);
  const initMh = Math.max(container.clientHeight || 0, 640);
  window.mapCamera = mapCamera = new THREE.PerspectiveCamera(60, initMw / initMh, 1.0, 5000);
  mapCamera.position.set(0, 140, 220);

  mapRenderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true, powerPreference: 'high-performance' });
  // SDK colour pipeline: sRGB output + filmic tonemapping instead
  // of LUT-brightened textures under three strong lights.
  mapRenderer.outputEncoding = THREE.sRGBEncoding;
  mapRenderer.toneMapping = THREE.ACESFilmicToneMapping;
  mapRenderer.toneMappingExposure = 1.25;
  mapRenderer.setSize(initMw, initMh, false);
  mapRenderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  mapRenderer.domElement.style.cssText = 'width:100%;height:100%;display:block;';
  container.appendChild(mapRenderer.domElement);

  window.mapRenderer = mapRenderer;
  window.cformMeshes = cformMeshes;
  window.fetchOgfCached = fetchOgfCached;
  window.createThreeObjectFromOgfData = createThreeObjectFromOgfData;
  window.spawnSingle3DOgfInMap = spawnSingle3DOgfInMap;
  window.selectSpawn = selectSpawn;
  window.setGizmoMode = setGizmoMode;
  window.currentLevel = currentLevel;
  window.editorMode = editorMode;
  mapControls = new THREE.OrbitControls(mapCamera, mapRenderer.domElement);
  window.mapControls = mapControls;
  mapControls.enableDamping = true;
  mapControls.dampingFactor = 0.08;
  // Deliberate zoom for close inspection: wheel dolly is smooth
  // (damped, slightly softened step) and may go to 0.4 m so a
  // single item/NPC can fill the frame; the dynamic near plane
  // (Paket AD) keeps close geometry unclipped.  Max distance
  // covers a whole level overview.
  mapControls.minDistance = 0.4;
  mapControls.maxDistance = 2500;
  mapControls.zoomSpeed = 0.9;
  mapControls.screenSpacePanning = true;
  // Paket AF: RMB is Eden-style fly-look (hold RMB + WASD/QE, mouse
  // looks), not OrbitControls pan. Pan stays available via
  // Ctrl/Cmd+LMB drag (OrbitControls modifier behaviour).
  mapControls.mouseButtons.RIGHT = -1;

  const hemiLight = new THREE.HemisphereLight(0xe9e7de, 0x3a4234, 1.0);
  mapScene.add(hemiLight);

  const dirLight = new THREE.DirectionalLight(0xfff4e0, 0.8);
  dirLight.position.set(300, 600, 250);
  mapScene.add(dirLight);

  const dirLight2 = new THREE.DirectionalLight(0x8ab8b8, 0.3);
  dirLight2.position.set(-300, 400, -250);
  mapScene.add(dirLight2);

  raycaster = new THREE.Raycaster();
  raycaster.params.Points.threshold = 0.65;
  raycaster.params.Line.threshold = 0.85;
  mouse = new THREE.Vector2();

  // 3D Transform Gizmo (Move / Rotate selected spawn directly in 3D!)
  window.transformControl = transformControl = new THREE.TransformControls(mapCamera, mapRenderer.domElement);
  transformControl.setSize(1.15);
  // Paket AG/AR: remembered gizmo space (world/local) via the
  // shared storage helper -- blocked storage means the world
  // default plus the one session-only toast, never a crash and
  // never a silently forgotten preference.
  applyGizmoSpace(window.studioStorageGet('anomaly_studio_gizmo_space', 'world') || 'world');
  window._transformDragging = false;
  window._lastTransformDragEnd = 0;
  transformControl.addEventListener('dragging-changed', (event) => {
    const dragObj = transformControl.object;
    const isStudioPlaced = Boolean(dragObj?.userData?.studioObjectId);
    if (isStudioPlaced) {
      if (event.value) {
        window._transformDragging = true;
        mapControls.enabled = false;
        if (typeof window.beginStudioObjectGizmoDrag === 'function') {
          if (!window.beginStudioObjectGizmoDrag(dragObj)) {
            transformControl.detach();
            mapControls.enabled = true;
            window._transformDragging = false;
          }
        }
      } else {
        if (typeof window.commitStudioObjectGizmoTransform === 'function') {
          window.commitStudioObjectGizmoTransform(dragObj);
        }
        window._transformDragging = false;
        window._lastTransformDragEnd = performance.now();
        mapControls.enabled = true;
      }
      return;
    }
    window._transformDragging = Boolean(event.value);
    if (!event.value) window._lastTransformDragEnd = performance.now();
    mapControls.enabled = !event.value;
    if (event.value) {
      pushUndoSnapshot(`Transform (${transformControl.getMode()})`);
    } else {
      triggerAutoSaveSpawns();
    }
    if (!event.value && window._pendingGizmoReattach && transformControl && editorMode !== 'place') {
      const pending = window._pendingGizmoReattach;
      window._pendingGizmoReattach = null;
      transformControl.attach(pending);
    }
  });
  transformControl.addEventListener('change', () => {
    if (!window._transformDragging) return;
    const isHorizDrag = transformControl.getMode() === 'translate' && ['X', 'Z', 'XZ'].includes(transformControl.axis || '');
    const autoGround = Boolean(document.getElementById('chkCformSnap3D')?.checked || document.getElementById('chkSdkNormalAlign')?.checked || document.getElementById('chkSdkVertexSnap')?.checked);
    if (isHorizDrag && autoGround && transformControl.object && typeof raycastGroundAt === 'function') {
      const o = transformControl.object;
      const halfH = o.userData?.isMarkerSphere ? 1.2 : 0;
      const hit = raycastGroundAt(o.position.x, o.position.y - halfH, o.position.z);
      if (hit) {
        o.position.y = Number((hit.point.y + halfH).toFixed(3));
        const skipNormalForPlaced = Boolean(o.userData?.studioObjectId);
        if (document.getElementById('chkSdkNormalAlign')?.checked && hit.face && !skipNormalForPlaced) {
          alignThreeObjectToNormal(o, hit.face.normal, o.rotation.y);
        }
      }
    }
    if (transformControl.object && transformControl.object.userData?.studioObjectId) {
      if (typeof window.syncStudioObjectGizmoLive === 'function') {
        window.syncStudioObjectGizmoLive(transformControl.object);
      }
      return;
    }
    if (transformControl.object && selectedSpawnIndex >= 0 && currentSpawns[selectedSpawnIndex]) {
      const obj = transformControl.object;
      const sp = currentSpawns[selectedSpawnIndex];
      sp.position = [
        Number(obj.position.x.toFixed(3)),
        Number((obj.position.y - (obj.userData.isMarkerSphere ? 1.2 : 0)).toFixed(3)),
        Number(obj.position.z.toFixed(3))
      ];
      sp.rotation = sp.angle = [
        Number(obj.rotation.x.toFixed(3)),
        Number(obj.rotation.y.toFixed(3)),
        Number(obj.rotation.z.toFixed(3))
      ];
      document.getElementById('inspPosX').value = sp.position[0];
      document.getElementById('inspPosY').value = sp.position[1];
      document.getElementById('inspPosZ').value = sp.position[2];
      document.getElementById('inspRotX').value = Number((sp.rotation[0] * RAD2DEG).toFixed(1));
      document.getElementById('inspRotY').value = Number((sp.rotation[1] * RAD2DEG).toFixed(1));
      document.getElementById('inspRotZ').value = Number((sp.rotation[2] * RAD2DEG).toFixed(1));
      syncSpawn3DAndMarkerPositions(selectedSpawnIndex);
    }
  });
  mapScene.add(transformControl);
  // Snap-Defaults vereinheitlicht: Select (0.5m) und Checkbox starten einig.
  applyGridSnap(document.getElementById('gridSnapSelect')?.value || '0.5');

  // Highlight triangle mesh when clicking terrain / buildings / props
  const hlGeom = new THREE.BufferGeometry();
  hlGeom.setAttribute('position', new THREE.BufferAttribute(new Float32Array(9), 3));
  const hlMat = new THREE.MeshBasicMaterial({ color: 0xc58a3a, side: THREE.DoubleSide, depthTest: false, transparent: true, opacity: 0.75 });
  highlightTriMesh = new THREE.Mesh(hlGeom, hlMat);
  highlightTriMesh.visible = false;
  highlightTriMesh.renderOrder = 999;
  mapScene.add(highlightTriMesh);

  // Selection ring around active object
  const ringGeom = new THREE.RingGeometry(1.4, 1.85, 32);
  ringGeom.rotateX(-Math.PI / 2);
  const ringMat = new THREE.MeshBasicMaterial({ color: 0xa9b287, side: THREE.DoubleSide, depthTest: false, transparent: true, opacity: 0.9 });
  selectionRingMesh = new THREE.Mesh(ringGeom, ringMat);
  selectionRingMesh.visible = false;
  selectionRingMesh.renderOrder = 998;
  mapScene.add(selectionRingMesh);
  window.selectionRingMesh = selectionRingMesh;

  // Paket AC: hover ring (amber) for the placed object / spawn
  // under the cursor.  Separate from the green selection ring so
  // hovering never looks like a selection change; it carries no
  // userData ids, so picking can never select the ring itself.
  const hoverGeom = new THREE.RingGeometry(0.85, 1.1, 32);
  hoverGeom.rotateX(-Math.PI / 2);
  const hoverMat = new THREE.MeshBasicMaterial({ color: 0xd6a055, side: THREE.DoubleSide, depthTest: false, transparent: true, opacity: 0.95 });
  hoverRingMesh = new THREE.Mesh(hoverGeom, hoverMat);
  hoverRingMesh.visible = false;
  hoverRingMesh.renderOrder = 997;
  mapScene.add(hoverRingMesh);
  window.studioHover = null;

  mapRenderer.domElement.addEventListener('pointerdown', (e) => {
    pointerDownPos = { x: e.clientX, y: e.clientY };
  });

  mapRenderer.domElement.addEventListener('pointerup', onMapPointerUp);
  mapRenderer.domElement.addEventListener('pointermove', onMapPointerMove);
  mapRenderer.domElement.addEventListener('pointerleave', () => clearStudioHover());

  const flyKeys = {};
  // Paket AF: Eden-style RMB-hold fly. While RMB is held on the map
  // canvas, mouse movement looks (yaw/pitch, pitch clamped so the
  // camera cannot flip) and WASD/QE fly (see animate + key handler);
  // W/E/S/Q keep their gizmo/director meanings when RMB is NOT held.
  // Releasing RMB (or window blur) clears the fly keys so the camera
  // can never keep drifting on a stuck key.
  let rmbFlyActive = false;
  let rmbFlyLast = null;
  window.studioRmbFlyActive = () => rmbFlyActive;
  const FLY_CODES = ['KeyW', 'KeyA', 'KeyS', 'KeyD', 'KeyQ', 'KeyE'];
  const endRmbFly = () => {
    rmbFlyActive = false;
    rmbFlyLast = null;
    FLY_CODES.forEach(k => { flyKeys[k] = false; });
  };
  mapRenderer.domElement.addEventListener('pointerdown', (e) => {
    if (e.button !== 2) return;
    if (window.studioPlayMode && window.studioPlayMode.active) return;
    rmbFlyActive = true;
    rmbFlyLast = { x: e.clientX, y: e.clientY };
    clearStudioHover();
  });
  window.addEventListener('pointermove', (e) => {
    if (!rmbFlyActive || !rmbFlyLast) return;
    const dx = e.clientX - rmbFlyLast.x;
    const dy = e.clientY - rmbFlyLast.y;
    rmbFlyLast = { x: e.clientX, y: e.clientY };
    if (!dx && !dy) return;
    const dir = new THREE.Vector3();
    mapCamera.getWorldDirection(dir);
    let yaw = Math.atan2(-dir.x, -dir.z);
    let pitch = Math.asin(Math.max(-1, Math.min(1, dir.y)));
    yaw -= dx * 0.0035;
    pitch -= dy * 0.0035;
    const maxPitch = 89 * Math.PI / 180;
    pitch = Math.max(-maxPitch, Math.min(maxPitch, pitch));
    const look = new THREE.Vector3(
      -Math.sin(yaw) * Math.cos(pitch),
      Math.sin(pitch),
      -Math.cos(yaw) * Math.cos(pitch)
    );
    const pivotDist = Math.min(35.0, Math.max(12.0,
      mapCamera.position.distanceTo(mapControls.target)));
    mapControls.target.copy(mapCamera.position).addScaledVector(look, pivotDist);
    mapCamera.lookAt(mapControls.target);
  });
  window.addEventListener('pointerup', (e) => {
    if (e.button === 2) endRmbFly();
  });
  mapRenderer.domElement.addEventListener('contextmenu', (e) => e.preventDefault());
  window.addEventListener('blur', () => {
    Object.keys(flyKeys).forEach(k => delete flyKeys[k]);
    endRmbFly();
  });

  window.addEventListener('keyup', (e) => {
    flyKeys[e.code] = false;
  });

  // Zentraler Shortcut-Handler (einziges Ctrl+Z/Y-System; studio_v010_alpha.js
  // registriert bewusst keinen eigenen Undo-Handler mehr).
  window.addEventListener('keydown', (e) => {
    const ae = document.activeElement;
    const isEditableTarget = Boolean(ae && (['INPUT', 'TEXTAREA', 'SELECT'].includes(ae.tagName) || ae.isContentEditable));
    // In Textfeldern gilt natives Text-Undo; keine Editor-Shortcuts.
    if (isEditableTarget) return;
    const mapTabActive = Boolean(document.getElementById('tab-map')?.classList.contains('active'));

    if (e.ctrlKey || e.metaKey) {
      const k = e.key.toLowerCase();
      if (k === 'z' || k === 'y') {
        e.preventDefault();
        const redo = k === 'y' || e.shiftKey;
        // ONE history for spawns/placed objects/graph/visuals: Ctrl+Z
        // always undoes the last recorded action, whatever tab it was in.
        if (redo && typeof window.triggerStudioRedo === 'function') {
          window.triggerStudioRedo();
        } else if (!redo && typeof window.triggerStudioUndo === 'function') {
          window.triggerStudioUndo();
        }
        return;
      }
      if (!mapTabActive) return;
      if (k === 'd') { e.preventDefault(); duplicateSelectedSpawn(); return; }
      // Paket AE: placed-object clipboard + select all (map tab,
      // non-editable targets only -- the editable check above
      // already returned, so text fields keep native copy/paste).
      if (k === 'c') {
        // A real text selection keeps native copy.
        if (window.getSelection && String(window.getSelection())) return;
        if (window.effectiveSelectedPlacedIds
            && window.effectiveSelectedPlacedIds().length) {
          e.preventDefault();
          window.copySelectedPlacedGroup?.();
        }
        return;
      }
      if (k === 'v') {
        if (window.studioPlacedClipboard
            && window.studioPlacedClipboard.objects.length) {
          e.preventDefault();
          window.pastePlacedClipboard?.();
        }
        return;
      }
      if (k === 'a') {
        e.preventDefault();
        window.selectAllPlacedObjects?.();
        return;
      }
      if (k === 's') { e.preventDefault(); saveCurrentSpawns(); return; }
      return;
    }

    // Alle Single-Key-Editor-Shortcuts nur im Map-Tab.
    if (!mapTabActive) return;

    if (e.key === 'Delete' || e.key === 'Backspace') {
      e.preventDefault();
      deleteSelectedSpawn();
      return;
    }
    if (['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'PageUp', 'PageDown'].includes(e.code)) {
      e.preventDefault();
      flyKeys[e.code] = true;
      return;
    }
    if (e.key === 'Shift') flyKeys[e.code] = true;

    // Paket AF: while RMB fly-look is held, WASD/QE fly the camera
    // instead of switching gizmo modes / toggling the director.
    if (rmbFlyActive && FLY_CODES.includes(e.code)) {
      e.preventDefault();
      flyKeys[e.code] = true;
      return;
    }

    const keyLower = e.key.toLowerCase();
    if (e.altKey && keyLower === 'w') {
      e.preventDefault();
      const chk = document.getElementById('chkWireframe');
      if (chk) { chk.checked = !chk.checked; toggleMapLayers(); }
      return;
    }

    // Q/E-Konflikt: im Place-Modus rotiert Q/E den Ghost; sonst E=Rotate, Q=Director.
    if (editorMode === 'place' && (keyLower === 'q' || keyLower === 'e')) {
      if (typeof window.rotateStudioGhost === 'function') {
        window.rotateStudioGhost(keyLower === 'q' ? -15 : 15);
      } else {
        window.studioGhostRotY = (((window.studioGhostRotY || 0) + (keyLower === 'q' ? -15 : 15)) % 360 + 360) % 360;
      }
      return;
    }

    if (keyLower === 'w' || e.key === '1') setGizmoMode('translate');
    else if (keyLower === 'e' || e.key === '2') setGizmoMode('rotate');
    else if (keyLower === 's' || e.key === '4') setGizmoMode('scale');
    else if (keyLower === 'r' || e.key === '3') setGizmoMode('place');
    else if (keyLower === 'g') snapSelectedSpawnToGround();
    else if (keyLower === 'n') {
      const cn = document.getElementById('chkSdkNormalAlign');
      if (cn) { cn.checked = !cn.checked; snapSelectedSpawnToGround(); }
    }
    else if (keyLower === 'f') {
      if (window.selectedStudioObjectId && typeof window.selectStudioPlaced3DObject === 'function') {
        // Paket AC: keepMulti -- F frames the whole selection
        // instead of collapsing it to the primary object.
        window.selectStudioPlaced3DObject(window.selectedStudioObjectId, true, { keepMulti: true });
      } else if (window._selectedStaticVisual && window._selectedStaticVisual.proxyGroup) {
        const p = window._selectedStaticVisual.proxyGroup.position;
        mapControls.target.set(p.x, p.y, p.z);
        mapCamera.position.set(p.x + 14, p.y + 12, p.z + 14);
        mapControls.update();
      } else if (selectedSpawnIndex >= 0) {
        selectSpawn(selectedSpawnIndex, true);
      }
    } else if (keyLower === 'v') {
      const m = document.getElementById('layerDropdownMenu');
      if (m) m.style.display = m.style.display === 'grid' ? 'none' : 'grid';
    } else if (keyLower === 'z') {
      const chk = document.getElementById('chkAI');
      if (chk) { chk.checked = !chk.checked; toggleMapLayers(); }
    } else if (e.key === 'Home') {
      resetCamera();
    } else if (e.key === 'F5') {
      // Handled by studio_play_mode.js (Play-in-Editor)
    } else if (keyLower === 'm') {
      document.getElementById('btn3DRuler')?.click();
    } else if (keyLower === 'q') {
      document.getElementById('btnToggleDirector')?.click();
    } else if (keyLower === 'l') {
      document.getElementById('btnToggleLandscape')?.click();
    } else if (keyLower === 'h' || e.key === '?') {
      if (typeof window.toggleShortcutsModal === 'function') window.toggleShortcutsModal();
    } else if (e.key === 'Escape') {
      if (editorMode === 'place') setGizmoMode('translate');
      if (transformControl) transformControl.detach();
      const lm = document.getElementById('layerDropdownMenu');
      if (lm) lm.style.display = 'none';
      const sm = document.getElementById('shortcutsModal');
      if (sm) sm.style.display = 'none';
    }
  });

  let _resizeRaf = 0, _lastMapW = 0, _lastMapH = 0, _lastOgfW = 0, _lastOgfH = 0;
  window.addEventListener('resize', () => {
    if (_resizeRaf) cancelAnimationFrame(_resizeRaf);
    _resizeRaf = requestAnimationFrame(() => {
      _resizeRaf = 0;
      const mw = container.clientWidth, mh = container.clientHeight;
      if (mapCamera && mapRenderer && mw > 0 && mh > 0
          && (Math.abs(mw - _lastMapW) > 1 || Math.abs(mh - _lastMapH) > 1)) {
        _lastMapW = mw; _lastMapH = mh;
        mapCamera.aspect = mw / mh;
        mapCamera.updateProjectionMatrix();
        mapRenderer.setSize(mw, mh, false);
      }
      const oc = document.getElementById('ogfCanvas');
      const ogfCamera = window.ogfCamera;
      const ogfRenderer = window.ogfRenderer;
      if (oc && ogfCamera && ogfRenderer) {
        const ow = oc.clientWidth, oh = oc.clientHeight;
        if (ow > 0 && oh > 0 && (Math.abs(ow - _lastOgfW) > 1 || Math.abs(oh - _lastOgfH) > 1)) {
          _lastOgfW = ow; _lastOgfH = oh;
          ogfCamera.aspect = ow / oh;
          ogfCamera.updateProjectionMatrix();
          ogfRenderer.setSize(ow, oh, false);
        }
      }
    });
  });

  const flyForward = new THREE.Vector3();
  const flyRight = new THREE.Vector3();
  const flyMove = new THREE.Vector3();
  const worldUp = new THREE.Vector3(0, 1, 0);

  let lastEditorAnimTime = performance.now();
  // Paket T: honest measured FPS readout for playtests (frames counted
  // over a real 500 ms window; no smoothing towards a target value).
  let _fpsFrames = 0, _fpsWindowStart = performance.now();
  window.__editorFps = null;
  function animate(now) {
    requestAnimationFrame(animate);
    const dt = Math.min(0.05, Math.max(0.001, ((now || performance.now()) - lastEditorAnimTime) / 1000));
    lastEditorAnimTime = now || performance.now();
    // Only count while the map tab actually renders; counting rAF on
    // other tabs would report an inflated, meaningless frame rate.
    const _fpsMapActive = Boolean(document.getElementById('tab-map')?.classList.contains('active'));
    if (!_fpsMapActive) {
      _fpsFrames = 0;
      _fpsWindowStart = lastEditorAnimTime;
      window.__editorFps = null;
    } else {
      _fpsFrames += 1;
    }
    const _fpsElapsed = lastEditorAnimTime - _fpsWindowStart;
    if (_fpsMapActive && _fpsElapsed >= 500) {
      const fps = _fpsFrames * 1000 / _fpsElapsed;
      window.__editorFps = fps;
      const el = document.getElementById('fpsOverlay');
      if (el) el.textContent = fps < 1 ? `FPS: <1 (${(1000 / fps).toFixed(0)} ms)` : `FPS: ${fps.toFixed(0)} (${(1000 / fps).toFixed(1)} ms)`;
      _fpsFrames = 0;
      _fpsWindowStart = lastEditorAnimTime;
    }
    const isPieActive = Boolean(window.studioPlayMode && window.studioPlayMode.active);
    if (!isPieActive &&
        !['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement?.tagName) &&
        document.getElementById('tab-map')?.classList.contains('active')) {
      // Frame-rate independent camera keyboard navigation via Arrow
      // Keys + PageUp/PageDown, plus WASD/QE while RMB fly-look is
      // held (Paket AF; the WASD keys only count during the hold, so
      // a stuck key can never drift the camera afterwards).
      const fwd = (flyKeys['ArrowUp'] ? 1 : 0) - (flyKeys['ArrowDown'] ? 1 : 0)
        + (rmbFlyActive ? (flyKeys['KeyW'] ? 1 : 0) - (flyKeys['KeyS'] ? 1 : 0) : 0);
      const str = (flyKeys['ArrowRight'] ? 1 : 0) - (flyKeys['ArrowLeft'] ? 1 : 0)
        + (rmbFlyActive ? (flyKeys['KeyD'] ? 1 : 0) - (flyKeys['KeyA'] ? 1 : 0) : 0);
      const vrt = (flyKeys['PageUp'] ? 1 : 0) - (flyKeys['PageDown'] ? 1 : 0)
        + (rmbFlyActive ? (flyKeys['KeyE'] ? 1 : 0) - (flyKeys['KeyQ'] ? 1 : 0) : 0);
      if (fwd !== 0 || str !== 0 || vrt !== 0) {
        const fast = flyKeys['ShiftLeft'] || flyKeys['ShiftRight'];
        const speed = (fast ? 95.0 : 32.0) * dt;
        mapCamera.getWorldDirection(flyForward);
        flyRight.crossVectors(flyForward, worldUp).normalize();
        flyMove.set(0, 0, 0);
        if (fwd !== 0) flyMove.addScaledVector(flyForward, fwd * speed);
        if (str !== 0) flyMove.addScaledVector(flyRight, str * speed);
        if (vrt !== 0) flyMove.addScaledVector(worldUp, vrt * speed);
        mapCamera.position.add(flyMove);
        // Keep OrbitControls target at a comfortable look-ahead pivot (18m..35m) when flying
        const curOrbitDist = mapCamera.position.distanceTo(mapControls.target);
        const pivotDist = Math.min(35.0, Math.max(12.0, curOrbitDist));
        mapControls.target.copy(mapCamera.position).addScaledVector(flyForward, pivotDist);
      }
    }
    if (!isPieActive && mapControls && mapControls.enabled) {
      mapControls.update();
    }
    // Paket AD: dynamic near plane.  The fixed 1m near clipped
    // close inspection of objects; a fixed 0.05m near would
    // z-fight across a whole level.  Near follows the orbit
    // distance (overview ~1m as before, close-up 0.05m).
    if (mapCamera && mapControls) {
      const orbitDist = mapCamera.position.distanceTo(mapControls.target);
      const wantNear = Math.min(1.0, Math.max(0.1, orbitDist / 200));
      if (Math.abs(mapCamera.near - wantNear) / wantNear > 0.2) {
        mapCamera.near = wantNear;
        mapCamera.updateProjectionMatrix();
      }
    }
    const isMapTabActive = Boolean(document.getElementById('tab-map')?.classList.contains('active'));
    const isOgfTabActive = Boolean(document.getElementById('tab-ogf')?.classList.contains('active'));
    if (isMapTabActive) {
      mapRenderer.render(mapScene, mapCamera);
    } else if (isOgfTabActive && window.ogfControls && window.ogfRenderer && window.ogfScene && window.ogfCamera) {
      window.ogfControls.update();
      window.ogfRenderer.render(window.ogfScene, window.ogfCamera);
    }
    publishMapSpawnBridge();
  }
  animate();
}

// Paket AH: cancel a running level load (audit P1 "Lade-Pipeline
// mit Progress/Abbrechen" -- progress existed since Paket P,
// cancelling did not).  The AbortController stops the level-data
// fetches; texture loads already started (TextureLoader has no
// abort) are discarded by the load-token guard when they arrive.
window.__levelLoadAbort = null;
function cancelLevelLoad() {
  const ref = window.__levelLoadAbort;
  if (!ref || !levelLoading) return false;
  ref.cancelled = true;
  const btn = document.getElementById('btnCancelLevelLoad');
  if (btn) { btn.disabled = true; btn.textContent = 'Cancelling…'; }
  ref.controller.abort();
  return true;
}
window.cancelLevelLoad = cancelLevelLoad;

async function loadLevel3D(levelName) {
  const loadToken = ++levelLoadToken;
  levelLoading = true;
  window.__levelLoading = true;
  if (autoSaveTimer) { clearTimeout(autoSaveTimer); autoSaveTimer = null; }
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
    if (loadToken === levelLoadToken) {
      const meta = document.getElementById('infoLevelMeta');
      if (abortRef.cancelled || (err && err.name === 'AbortError')) {
        // Honest abort state: viewport already cleared for the
        // new level, no half-loaded level to save -- Save stays
        // blocked until a level loads successfully.
        if (meta) meta.textContent = `Level load cancelled (${levelName}) — viewport cleared, Save is blocked until a level loads successfully. Pick a level to load again.`;
        window.showStudioToast?.(`Level load cancelled (${levelName}). Save stays blocked until a level loads successfully.`, false);
      } else {
        // Ehrlicher Fehlerzustand: alte Spawns bleiben sichtbar, aber Save
        // bleibt gesperrt (loadedLevelName !== currentLevel).
        if (meta) meta.textContent = `Level load failed for ${levelName}: ${err.message || err} — Save is blocked until a level loads successfully.`;
        window.showStudioToast?.(`Level load failed (${levelName}): ${err.message || err}`, true);
      }
    }
  } finally {
    if (window.__levelLoadAbort === abortRef) {
      window.__levelLoadAbort = null;
    }
    if (loadToken === levelLoadToken) {
      levelLoading = false;
      window.__levelLoading = false;
      if (cancelBtn) cancelBtn.style.display = 'none';
      // Stop the Paket-P load-progress ticker (error path; the
      // success path clears it when the final meta is set).
      if (window.__levelLoadTimer) {
        clearInterval(window.__levelLoadTimer);
        window.__levelLoadTimer = null;
      }
      updateSpawnSaveButtonState();
    }
  }
}

// Paket AP: honest partial level loads.  level.geom / level.ai are
// optional overlays (addon levels may genuinely lack them -> HTTP
// 404), so a failure must not fail the whole load -- but it also
// must not dress up as "plain buildings / 0 AI" with no reason.
// Missing (404) is a meta note only; a backend/network/invalid
// response is a meta note plus a toast.  Pure helper so tests can
// execute it under Node.
function describeLevelPartialLoad(geomState, aiState, aiData) {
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
window.describeLevelPartialLoad = describeLevelPartialLoad;

async function loadLevel3DInner(levelName, loadToken, loadSignal) {
  const _throwIfCancelled = () => {
    if (loadSignal && loadSignal.aborted) {
      const e = new Error('cancelled');
      e.name = 'AbortError';
      throw e;
    }
  };
  window.__level3DLoadedOnce = true;
  window.currentLevel = currentLevel = levelName;
  if (typeof window.syncEdenCampaignForLevel === 'function') window.syncEdenCampaignForLevel(levelName);
  spawnOgfLoadedCount = 0;
  document.getElementById('currentLevelBadge').textContent = levelName;
  document.getElementById('infoLevelName').textContent = levelName;
  filterLevels();

  // Clear old meshes
  for (let i = 0; i < 6; i++) {
    if (cformMeshes[i]) {
      mapScene.remove(cformMeshes[i]);
      disposeStudioObject3D(cformMeshes[i], true);
      cformMeshes[i] = null;
    }
  }
  if (aiPoints) { mapScene.remove(aiPoints); disposeStudioObject3D(aiPoints); aiPoints = null; }
  if (spawnGroup) { mapScene.remove(spawnGroup); disposeStudioObject3D(spawnGroup); spawnGroup = null; }
  if (spawnOgfGroup) { mapScene.remove(spawnOgfGroup); disposeStudioObject3D(spawnOgfGroup); spawnOgfGroup = null; }
  if (patrolGroup) { mapScene.remove(patrolGroup); disposeStudioObject3D(patrolGroup); patrolGroup = null; }

  // Paket P cold start: honest load progress instead of a static
  // "Loading..." line.  A cold level spends seconds materialising
  // textures server-side (atlas/splat builds) after the meshes are
  // already visible grey; the meta line names the phase, the
  // elapsed time and how many textures are still pending, and only
  // drops the note when they have actually arrived (or failed).
  const _metaEl = document.getElementById('infoLevelMeta');
  const _loadT0 = performance.now();
  let _pendingTextures = 0;
  let _texFailures = 0; // Paket AN: console-only before
  const _texFailed = (what) => {
    _texFailures++;
    console.warn(what, 'failed to load for', levelName);
    if (_texFailures === 1 && loadToken === levelLoadToken) {
      window.showStudioToast?.(
        `Some level textures failed to load (${levelName}) -- `
        + 'affected geometry stays plain/grey. See console.', true);
    }
  };
  let _finalMetaText = null;
  const _elapsedSec = () => ((performance.now() - _loadT0) / 1000).toFixed(1);
  const _showLoadPhase = (phase) => {
    if (loadToken !== levelLoadToken) return;
    _metaEl.textContent = `Loading ${levelName}: ${phase} (${_elapsedSec()}s`
      + (_pendingTextures > 0 ? `, ${_pendingTextures} texture(s) pending` : '')
      + ')...';
  };
  const _textureDone = () => {
    _pendingTextures = Math.max(0, _pendingTextures - 1);
    if (loadToken !== levelLoadToken) return;
    window.__pendingLevelTextures = _pendingTextures;
    if (_finalMetaText !== null) {
      _metaEl.textContent = _finalMetaText
        + (_pendingTextures > 0
          ? ` · loading textures (${_pendingTextures} pending, ${_elapsedSec()}s)...`
          : '');
    }
  };
  window.__pendingLevelTextures = 0;
  _showLoadPhase('level data (CFORM, geometry, AI, spawns)');
  if (window.__levelLoadTimer) clearInterval(window.__levelLoadTimer);
  window.__levelLoadTimer = setInterval(() => {
    if (loadToken !== levelLoadToken || _finalMetaText !== null) {
      clearInterval(window.__levelLoadTimer);
      window.__levelLoadTimer = null;
      return;
    }
    _showLoadPhase(window.__levelLoadPhase || 'level data (CFORM, geometry, AI, spawns)');
  }, 500);
  window.__levelLoadPhase = 'level data (CFORM, geometry, AI, spawns)';

  const lvlEnc = encodeURIComponent(levelName);
  // Start the terrain splat fetch/build now, in parallel with the
  // main payloads: it used to start only after CFORM decode +
  // normals + UV generation, adding its full cold build time
  // (~1-2 s) serially at the end.  Applied to the terrain mesh
  // when both are ready; failure keeps vertex colours (as before).
  _pendingTextures++;
  window.__pendingLevelTextures = _pendingTextures;
  const _splatTexPromise = new Promise((resolve) => {
    new THREE.TextureLoader().load(
      `/api/texture/terrain_splat?level=${lvlEnc}`,
      (tex) => resolve(tex),
      undefined,
      () => {
        _texFailed('Terrain splat texture');
        resolve(null);
      });
  });
  _splatTexPromise.then(() => _textureDone());

  // SDK terrain shader: base colour map x RGBA mask x four
  // repeating detail textures, mixed per texel with normalised
  // weights -- the engine procedure, not a baked splat PNG.
  // Missing detail textures (base game data not mounted) fall
  // back to honest flat channel colours; missing base/mask
  // falls back to the splat PNG below.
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
        // NOTE: UniformsUtils.merge clones textures without
        // needsUpdate -> black terrain.  Clone only fog uniforms.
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
          // Engine: colour x 2 x detail, plus editor exposure so
          // the pre-lit base map reads at editor brightness.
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

  // Paket AP: keep the failure reason for the optional geom/AI
  // overlays instead of catch(() => null) -- a dead backend used
  // to read exactly like a level without level.geom/level.ai.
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
  if (loadToken !== levelLoadToken) return; // spaete Response eines alten Loads
  // Atlas-Cap ehrlich anzeigen (Paket D): Texturen ueber dem
  // 256-Tile-Atlas fehlen samt Geometrie in der Ansicht.
  try {
    const texHdr = geomRes && geomRes.headers.get('X-Studio-Geom-Textures');
    const m = texHdr && texHdr.match(/kept=(\d+);total=(\d+);dropped=(\d+);dropped_indices=(\d+)/);
    if (m && Number(m[3]) > 0) {
      const msg = `Atlas cap: ${m[1]} of ${m[2]} level textures shown; ${m[3]} textures (${m[4]} indices) dropped with their geometry.`;
      console.warn(msg);
      window.showStudioToast?.(msg, true);
    }
  } catch (e) { /* header is advisory only */ }
  // Fehler-JSON darf nie als Binaerdaten/Leerliste durchgehen.
  if (!cformRes.ok) throw new Error(`CFORM request failed (HTTP ${cformRes.status})`);
  if (!spRes.ok) throw new Error(`Spawn request failed (HTTP ${spRes.status})`);
  const [cformBuf, geomBuf, aiDataRaw, spData] = await Promise.all([
    cformRes.arrayBuffer(),
    (geomRes && geomRes.ok) ? geomRes.arrayBuffer().catch(() => null)
      : Promise.resolve(null),
    aiRes ? aiRes.json().catch(() => null) : Promise.resolve(null),
    spRes.json().catch(() => null)
  ]);
  // Paket AP: classify the optional overlays.  404 = genuinely
  // absent in the mounted data (backend says so); anything else
  // (network, 5xx, truncated/invalid body) is a backend error.
  let geomState = { status: 'ok' };
  if (geomFetch.fetchError) {
    geomState = { status: 'error',
      detail: String(geomFetch.fetchError.message || geomFetch.fetchError) };
  } else if (!geomRes.ok) {
    geomState = geomRes.status === 404
      ? { status: 'missing' }
      : { status: 'error', detail: `HTTP ${geomRes.status}` };
  } else if (!geomBuf || geomBuf.byteLength <= 16) {
    geomState = { status: 'error', detail: 'empty/truncated response' };
  }
  let aiState = { status: 'ok' };
  if (aiFetch.fetchError) {
    aiState = { status: 'error',
      detail: String(aiFetch.fetchError.message || aiFetch.fetchError) };
  } else if (!aiRes.ok) {
    const detail = (aiDataRaw && aiDataRaw.error) || `HTTP ${aiRes.status}`;
    aiState = aiRes.status === 404
      ? { status: 'missing', detail }
      : { status: 'error', detail };
  } else if (!aiDataRaw || !Array.isArray(aiDataRaw.positions)) {
    aiState = { status: 'error', detail: 'invalid response (no positions)' };
  }
  // A cancel during the body download surfaces as a rejected
  // arrayBuffer() or a swallowed json() error above; report it
  // as cancelled, not as a corrupt spawn list.
  _throwIfCancelled();
  if (loadToken !== levelLoadToken) return;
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

  // Parse the multi-layer binary CFORM payload.  Paket F/O: CFR3
  // (block-quantised positions, uint8 colours), CFR2 and legacy
  // CFRM (float colours) are all decoded
  // and length-validated by payload_decode.js; a corrupt payload
  // throws here instead of rendering garbage.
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

    // Paket P cold start: decode the geometry payload and start
    // the atlas page loads NOW, before the winding fix,
    // computeVertexNormals and the per-vertex UV loop below.  The
    // atlas build is the long pole on a cold level (seconds of
    // server-side materialisation); it used to start only inside
    // the category loop, after all that main-thread work, so its
    // latency added serially.  Materials are created here and
    // swapped into matArray as pages arrive; the category loop
    // below only builds the mesh and groups.
    // Paket F/O/Q: GEO5 (block positions, varint indices, aTile
    // from metadata), GEO4, GEO3 (packed) and legacy GEO2/GEOM
    // payloads are decoded + validated by
    // payload_decode.js.  A corrupt geometry payload falls back to
    // the plain CFORM buildings with a console error, never to
    // garbage geometry.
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
        // Paket AP: also in the meta line, not only a transient toast.
        geomState = { status: 'error',
          detail: `corrupt payload (${e.message})` };
        window.showStudioToast?.('Level geometry payload is corrupt; showing plain CFORM buildings.', true);
      }
    }
    if (_geomEarly && _geomEarly.hasTile && Array.isArray(_geomEarly.groupsMeta)) {
      // Paket E: multi-page atlas + aTile shader. One material
      // (and draw call) per 256-texture atlas page instead of
      // one sliced CanvasTexture + material group per texture
      // (Promzone: 3 pages / 575 textures, was 256 groups and
      // 319 textures dropped with their geometry). Groups are
      // ordered by tile index, so each page is one contiguous
      // index range. aTile (page-local col, 15-row) comes from
      // the native extractor; fract(uv) repeats inside the tile.
      const pageRanges = [];
      for (const g of _geomEarly.groupsMeta) {
        const page = (typeof g.page === 'number') ? g.page
          : Math.floor(((typeof g.tile_idx === 'number') ? g.tile_idx : 0) / 256);
        if (!pageRanges[page]) pageRanges[page] = { start: g.start, count: 0 };
        pageRanges[page].count += g.count;
      }
      if (pageRanges.length > 0) {
        const matArray = pageRanges.map(() => new THREE.MeshLambertMaterial({
          color: 0xbdbcb2, side: THREE.DoubleSide
        }));
        _atlasEarly = { pageRanges, matArray };
        window._currentLevelGeomAtlasPages = [];
        window._currentLevelGeomAtlasPageCount = pageRanges.length;
        pageRanges.forEach((range, page) => {
          if (!range) return;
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
              if (loadToken !== levelLoadToken || window.currentLevel !== levelName) return;
              atlasTex.wrapS = THREE.ClampToEdgeWrapping;
              atlasTex.wrapT = THREE.ClampToEdgeWrapping;
              atlasTex.encoding = THREE.sRGBEncoding;
              atlasTex.flipY = true; // extractor emits v'=1-v, aTile row is pre-flipped
              atlasTex.anisotropy = 8;
              atlasTex.generateMipmaps = true;
              atlasTex.minFilter = THREE.LinearMipmapLinearFilter;
              atlasTex.magFilter = THREE.LinearFilter;
              const mat = new THREE.MeshLambertMaterial({
                map: atlasTex,
                color: 0xffffff,
                emissive: 0x141810,
                side: THREE.DoubleSide,
                // Opaque atlas tiles have alpha=255 (backend
                // converts them to RGB); only cutout tiles keep
                // a mask, so one alphaTest is exact per page.
                alphaTest: 0.35
              });
              mat.extensions = { derivatives: true };
              mat.onBeforeCompile = (shader) => {
                // GEO3/GEO4 UVs are int16 at scale 512; rescale in
                // the shader (uvTransform is identity here).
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
                      // Half-texel inset keeps base-level sampling
                      // inside the 256px tile.
                      ' vec2 tileUv = clamp(fract(vUv), vec2(0.001953125), vec2(0.998046875));',
                      ' vec2 atlasUv = (vTile + tileUv) * 0.0625;',
                      // Gradients from the unwrapped uv (fract()
                      // derivatives explode at repeat seams),
                      // clamped to ~LOD 5 so distant sampling
                      // cannot average neighbouring tiles in.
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
              if (cformMeshes[1] && cformMeshes[1].material === matArray) {
                toggleMapLayers(); // Wireframe geht beim Atlas-Load nicht verloren
              }
            })
            .catch(() => {
              _textureDone();
              _texFailed(`Level geom atlas page ${page}`);
            });
        });
      }
    }

    // Ensure all terrain triangles (catCounts[0]) have consistent upward-facing winding (ny >= 0) before computing smooth vertex normals!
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


    // Create 6 separate category meshes sharing position, normal, and color attributes!
    let triOffset = 0;
    for (let c = 0; c < 6; c++) {
      const cnt = catCounts[c];
      cformTriMats[c] = null;
      cformTriSectors[c] = null;
      if (cnt > 0) {
        const subGeom = new THREE.BufferGeometry();
        subGeom.setAttribute('position', posAttr);
        subGeom.setAttribute('color', colAttr);
        subGeom.setAttribute('normal', normAttr);
        if (!window._cformTiledUVAttr || window._cformTiledUVCount !== totalVertices || window._cformTiledUVLevel !== levelName) {
          const uvTiled = new Float32Array(totalVertices * 2);
          const uvSplat = new Float32Array(totalVertices * 2);
          const uvBldg  = new Float32Array(totalVertices * 2);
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
            // 1. Tiled micro-detail UVs for high-frequency grass/detail mode
            uvTiled[vi * 2]     = (vx + vy * 0.35) * 0.16;
            uvTiled[vi * 2 + 1] = (vz + vy * 0.35) * 0.16;
            // 2. Exact X-Ray [0..1] Terrain Splat UVs (matching level.geom terrain vertices to <0.001!)
            // Note: Three.js Texture flipY=true by default, so v = 1.0 - (maxZ - vz)/spanZ = (vz - minZ)/spanZ
            uvSplat[vi * 2]     = (vx - minX) / spanX;
            uvSplat[vi * 2 + 1] = (vz - minZ) / spanZ;
            // 3. Triplanar / Box-projected UVs for Buildings (walls use horizontal + vertical height vy, roofs use vx/vz)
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
        cformTriMats[c] = cform.triMats.subarray(triOffset, triOffset + cnt);
        cformTriSectors[c] = cform.triSectors.subarray(triOffset, triOffset + cnt);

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
          cformMeshes[c] = new THREE.Mesh(subGeom, terrMat);
          // Splat fetch/build started at load start (Paket P);
          // apply when it arrives, whenever that is.
          _terrainShaderPromise.then(shaderMat => {
            if (!shaderMat) return;
            if (loadToken !== levelLoadToken || window.currentLevel !== levelName) return;
            if (cformMeshes[0] && window._satelliteViewEnabled !== false) {
              shaderMat.uniforms.detailRepeat.value.set(
                Math.max(4, (maxX - minX) / 14), Math.max(4, (maxZ - minZ) / 14));
              cformMeshes[0].userData.texturedMaterial = shaderMat;
              if (!window.studioPlainTexturesActive()) {
                cformMeshes[0].material = shaderMat;
              }
              window._currentTerrainShader = shaderMat;
              toggleMapLayers();
            }
          });
          _splatTexPromise.then(splatTex => {
            if (!splatTex) return;
            if (window._currentTerrainShader) return; // shader wins
            if (loadToken !== levelLoadToken || window.currentLevel !== levelName) return;
            splatTex.encoding = THREE.sRGBEncoding;
            splatTex.wrapS = THREE.ClampToEdgeWrapping;
            splatTex.wrapT = THREE.ClampToEdgeWrapping;
            splatTex.minFilter = THREE.LinearMipmapLinearFilter;
            splatTex.magFilter = THREE.LinearFilter;
            window._currentTerrainSplatTex = splatTex;
            if (cformMeshes[0] && window._satelliteViewEnabled !== false) {
              cformMeshes[0].material.map = splatTex;
              cformMeshes[0].material.vertexColors = false;
              cformMeshes[0].material.needsUpdate = true;
              toggleMapLayers(); // Wireframe-/Layer-State nach Materialwechsel erhalten
            }
          });
        } else if (c === 1 && geomBuf && geomBuf.byteLength > 16) {
          // Build exact static building/wall/roof/prop meshes
          // directly from level + level.geom.  Geometry decode and
          // atlas page loads already started above (Paket P cold
          // start); here only the mesh/groups are built.  A corrupt
          // geometry payload (_geomEarly null) falls back to the
          // plain CFORM buildings, never to garbage geometry.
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
            cformMeshes[c] = new THREE.Mesh(realGeom, new THREE.MeshLambertMaterial({
              color: 0xbdbcb2,
              side: THREE.DoubleSide
            }));
            if (_atlasEarly) {
              realGeom.clearGroups();
              _atlasEarly.pageRanges.forEach((range, page) => {
                if (range) realGeom.addGroup(range.start, range.count, page);
              });
              cformMeshes[1].material = _atlasEarly.matArray;
            }
          } else {
            subGeom.setIndex(new THREE.BufferAttribute(subIdx, 1));
            cformMeshes[c] = new THREE.Mesh(subGeom, new THREE.MeshLambertMaterial({ vertexColors: true, side: THREE.DoubleSide }));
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
          cformMeshes[c] = new THREE.Mesh(subGeom, mat);
        }
        const layerChkIds = ['chkTerrain', 'chkBuildings', 'chkWater', 'chkTrees', 'chkBushes', 'chkBorders'];
        cformMeshes[c].visible = document.getElementById(layerChkIds[c]) ? document.getElementById(layerChkIds[c]).checked : (c < 3);
        cformMeshes[c].userData = { cformCategory: c };
        mapScene.add(cformMeshes[c]);
      }
      triOffset += cnt;
    }
  }

  // 2. Build AI NavMesh Point Cloud
  lastAiData = aiData;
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
    aiPoints = new THREE.Points(geom, mat);
    aiPoints.position.y += 0.35;
    mapScene.add(aiPoints);
  }

  // 3. Build Spawns + 3D OGF Group
  currentSpawns = (spData.spawns || []).map((sp, idx) => normalizeSpawnObject(sp, idx));
  currentPatrols = Array.isArray(spData.patrols) ? spData.patrols : Object.values(spData.patrols || {});
  window.studioHistory?.clearKinds(['spawn', 'placed', 'visual']);
  updateUndoRedoButtons();
  document.getElementById('spawnCountBadge').textContent = currentSpawns.length;
  spawnOgfGroup = new THREE.Group();
  mapScene.add(spawnOgfGroup);
  rebuildSpawnMarkers();

  // 4. Build Patrol Paths
  patrolGroup = new THREE.Group();
  const lineMat = new THREE.LineBasicMaterial({ color: 0xc58a3a, transparent: true, opacity: 0.55 });
  currentPatrols.slice(0, 400).forEach((p, pIdx) => {
    if (p.points && p.points.length >= 2) {
      const pts = p.points.map(pt => { const c = pt.pos || pt.position || [0,0,0]; return new THREE.Vector3(c[0], c[1] + 0.6, c[2]); });
      const g = new THREE.BufferGeometry().setFromPoints(pts);
      const ln = new THREE.Line(g, lineMat);
      ln.userData = { patrolIndex: pIdx, patrolName: p.name, pointCount: p.points.length };
      patrolGroup.add(ln);
    }
  });
  mapScene.add(patrolGroup);

  const transitionCount = Array.isArray(spData.level_changers) ? spData.level_changers.length : 0;
  const spawnSourceNote = (spData.spawns_source === 'parsed_spawn_files'
    ? ' (parsed all.spawn/level.spawn, read-only)' : '')
    + (spData.warning ? ` (${spData.warning})` : '');
  // Final meta; while atlas/splat textures are still building
  // server-side, _textureDone keeps an honest pending note on it
  // and removes it when the last one arrives (Paket P).
  const patrolNote = currentPatrols.length > 400
    ? ` · Patrols shown 400/${currentPatrols.length}` : '';
  const _partial = describeLevelPartialLoad(geomState, aiState, aiData);
  const _partialNote = _partial.notes.length
    ? ` · ${_partial.notes.join(' · ')}` : '';
  if (_partial.toast && loadToken === levelLoadToken) {
    window.showStudioToast?.(_partial.toast, true);
  }
  _finalMetaText =
    `${(totalTriangles/1000).toFixed(1)}k Tris (Terrain ${(catCounts[0]/1000).toFixed(1)}k, Props ${((cformMeshes[1]?.geometry?.index ? cformMeshes[1].geometry.index.count / 3 : catCounts[1])/1000).toFixed(1)}k, Bushes ${(catCounts[4]/1000).toFixed(1)}k hidden) · ${(aiData.total_nodes || 0).toLocaleString('en-US')} AI · ${currentSpawns.length} Spawns${transitionCount ? ` · ${transitionCount} Transitions` : ''}${patrolNote}${spawnSourceNote}${_partialNote}`;
  if (window.__levelLoadTimer) {
    clearInterval(window.__levelLoadTimer);
    window.__levelLoadTimer = null;
  }
  _metaEl.textContent = _finalMetaText
    + (_pendingTextures > 0
      ? ` · loading textures (${_pendingTextures} pending, ${_elapsedSec()}s)...`
      : '');

  const cx = (minX + maxX) * 0.5;
  const cy = (minY + maxY) * 0.5;
  const cz = (minZ + maxZ) * 0.5;
  levelBoundsCenter = [cx, cy, cz];
  mapControls.target.set(cx, cy, cz);
  mapCamera.position.set(cx, cy + 160, cz + 240);
  mapControls.update();

  // M3.2 §5.2: a freshly loaded level starts with NO spawn selected -- the
  // Inspector shows its empty state instead of silently selecting spawn 0.
  // Reset selection state, clear the Inspector, and clear the shared
  // studioStore so the previous level's spawn never leaks onto the new
  // level (risk of editing/saving the wrong entity).
  selectedSpawnIndex = -1;
  clearInspector();
  window.studioStore?.clearSelection();
  renderSpawnList(currentSpawns);
  toggleMapLayers();
  if (loadToken !== levelLoadToken) return;
  loadedLevelName = levelName;
  updateSpawnSaveButtonState();
  // N-01: placed objects live in backend state; without this fetch the
  // list showed the init-time level's objects (usually 0) until the
  // first place on the new level returned the real list.
  window.refreshPlacedObjectsForLevel?.(levelName).then(() => renderPlacedList());

  // Automatically load the first batch of real textured 3D OGF models for spawns!
  if (document.getElementById('chkSpawnModels').checked) {
    loadSpawn3DModelsBatch(35, loadToken);
  }
  if (window._realTexturesEnabled && typeof window.toggleRealTexturesAndGrass === 'function') {
    window._grassLoadedForLevel = null;
    window.toggleRealTexturesAndGrass(true);
  }
}

async function fetchOgfCached(ogfPath, levelName) {
  const key = (levelName || '') + ':' + ogfPath;
  if (!loadedOgfPromiseCache.has(key)) {
    const url = `/api/ogf/${encodeURIComponent(ogfPath)}` + (levelName ? `?level=${encodeURIComponent(levelName)}` : '');
    const promise = fetch(url)
      .then(async (r) => {
        const data = await r.json().catch(() => null);
        if (!r.ok || !data || data.error) {
          throw new Error((data && data.error) || `HTTP ${r.status}`);
        }
        return data;
      })
      .catch(() => {
        // Fehler nicht dauerhaft cachen: naechster Versuch darf neu laden.
        if (loadedOgfPromiseCache.get(key) === promise) loadedOgfPromiseCache.delete(key);
        return null;
      });
    loadedOgfPromiseCache.set(key, promise);
  }
  return loadedOgfPromiseCache.get(key);
}

function createThreeObjectFromOgfData(data, levelName, useTextures = true, wireframe = false) {
  const group = new THREE.Group();
  const children = (data.children && data.children.length > 0) ? data.children : [{
    positions: data.positions,
    normals: data.normals,
    uvs: data.uvs,
    indices: data.indices,
    texture: (data.textures && data.textures[0]) ? data.textures[0].texture : ''
  }];

  // Some engine visuals are intentionally invisible (inventory
  // boxes use glow/glow_ghost, alpha 0 everywhere, model_aref):
  // in-game they are interaction-only.  In the editor a placed
  // object must stay visible, so flag such groups and let the
  // caller keep its role placeholder instead of removing it.
  const visibleChildren = children.filter(ch =>
    ch.positions && ch.positions.length && ch.indices && ch.indices.length);
  group.userData.invisibleVisual = visibleChildren.length > 0
    && visibleChildren.every(ch => /^glow\/glow_ghost$/i.test(ch.texture || ''));
  children.forEach(ch => {
    if (!ch.positions || !ch.positions.length || !ch.indices || !ch.indices.length) return;
    const geom = new THREE.BufferGeometry();
    geom.setAttribute('position', new THREE.Float32BufferAttribute(ch.positions, 3));
    if (ch.normals && ch.normals.length === ch.positions.length) {
      geom.setAttribute('normal', new THREE.Float32BufferAttribute(ch.normals, 3));
    } else {
      geom.computeVertexNormals();
    }
    if (ch.uvs && ch.uvs.length === (ch.positions.length / 3) * 2) {
      geom.setAttribute('uv', new THREE.Float32BufferAttribute(ch.uvs, 2));
    }
    geom.setIndex(ch.indices);

    let tex = null;
    if (useTextures && ch.texture) {
      tex = getThreeTexture(ch.texture, levelName);
    }
    // Editor-only wireframe for engine-invisible ghost visuals so
    // the OGF viewer / placement ghost / spawn proxy stay visible;
    // placed objects keep their role placeholder instead.
    const mat = group.userData.invisibleVisual
      ? new THREE.MeshBasicMaterial({
          color: 0xc58a3a, wireframe: true, transparent: true, opacity: 0.85 })
      : new THREE.MeshStandardMaterial({
      color: tex ? 0xffffff : 0xbdbcb2,
      map: tex || null,
      roughness: 0.85,
      metalness: 0.0,
      wireframe: wireframe,
      side: THREE.DoubleSide,
      // Alpha cutout only for aref shaders; a blanket alphaTest
      // discarded whole models whose texture alpha is 0/unused.
      alphaTest: /aref/i.test(ch.shader || '') ? 0.5 : 0
      });
    group.add(new THREE.Mesh(geom, mat));
  });
  return group;
}

async function spawnSingle3DOgfInMap(sp, index, loadToken = levelLoadToken) {
  if (!sp || !sp.visual || !spawnOgfGroup) return;
  if (spawnOgfGroup.children.some(c => c.userData.spawnIndex === index)) return;
  const groupAtStart = spawnOgfGroup;
  const levelAtStart = currentLevel;
  const data = await fetchOgfCached(sp.visual, levelAtStart);
  if (loadToken !== levelLoadToken || spawnOgfGroup !== groupAtStart) return;
  if (!data || data.error) {
    // Paket AO: failed spawn models vanished silently (marker only,
    // batch counter already advanced so no retry this load).  Name
    // it once per level instead of per model.
    if (window._spawnModelFailToastLevel !== levelAtStart) {
      window._spawnModelFailToastLevel = levelAtStart;
      window.showStudioToast?.(
        `Some spawn 3D models could not be loaded on ${levelAtStart} `
        + '(not in the mounted data?) -- their markers remain; '
        + 'reload the level to retry.', true);
    }
    return;
  }
  const obj = createThreeObjectFromOgfData(data, levelAtStart, true, Boolean(document.getElementById('chkWireframe')?.checked));
  obj.position.set(sp.position[0], sp.position[1], sp.position[2]);
  const rot = sp.rotation || sp.angle;
  if (rot) {
    obj.rotation.set(rot[0], rot[1], rot[2], 'YXZ');
  }
  obj.userData = { ...obj.userData, spawnIndex: index, visual: sp.visual };
  obj.traverse(m => {
    if (m !== obj) m.userData = { ...m.userData, spawnIndex: index };
  });
  spawnOgfGroup.add(obj);
  toggleMapLayers(); // wireframe/plain state also for late-loaded OGFs
  if (!obj.userData.invisibleVisual && spawnGroup && spawnGroup.children[index]) {
    spawnGroup.children[index].visible = false;
  }
  if (index === selectedSpawnIndex && transformControl && editorMode !== 'place') {
    if (window._transformDragging) {
      window._pendingGizmoReattach = obj;
    } else {
      transformControl.attach(obj);
    }
  }
}

async function loadSpawn3DModelsBatch(batchSize = 25, loadToken = levelLoadToken) {
  if (!spawnOgfGroup || loadToken !== levelLoadToken) return;
  let loaded = 0;
  while (spawnOgfLoadedCount < currentSpawns.length && loaded < batchSize) {
    if (loadToken !== levelLoadToken) return;
    const idx = spawnOgfLoadedCount++;
    const sp = currentSpawns[idx];
    if (sp && sp.visual) {
      loaded++;
      spawnSingle3DOgfInMap(sp, idx, loadToken);
    }
  }
  const isQa = new URLSearchParams(window.location.search).get('qa') === '1';
  if (!isQa && spawnOgfLoadedCount < currentSpawns.length && document.getElementById('chkSpawnModels')?.checked) {
    setTimeout(() => loadSpawn3DModelsBatch(25, loadToken), 1200);
  }
}

function onToggleSpawnModels() {
  toggleMapLayers();
  if (document.getElementById('chkSpawnModels').checked && spawnOgfLoadedCount === 0) {
    loadSpawn3DModelsBatch(35);
  }
}

const QUICK_SPAWN_PRESETS = {
  stalker: { section_name: 'sim_default_stalker_0', visual: 'actors/stalker_neutral/stalker_neutral_1.ogf' },
  bandit: { section_name: 'sim_default_bandit_0', visual: 'actors/stalker_bandit/stalker_bandit_1.ogf' },
  boar: { section_name: 'boar_normal', visual: 'monsters/boar/boar.ogf' },
  medkit: { section_name: 'medkit', visual: 'dynamics/devices/dev_medkit/dev_medkit.ogf' },
  box: { section_name: 'box_wood_01', visual: 'dynamics/box/box_wood_01.ogf' },
  smart_terrain: { section_name: 'smart_terrain', visual: '' },
  anomaly: { section_name: 'zone_mine_gravitational_weak', visual: '' }
};

function normalizeSpawnObject(sp, fallbackIdx = 0) {
  if (!sp) return sp;
  const idx = sp.idx ?? sp.spawn_id ?? fallbackIdx;
  sp.idx = idx;
  // Parsed all.spawn entities carry a real ALife spawn_id that is
  // not the list index; only fall back to idx when none is present.
  if (sp.spawn_id === undefined || sp.spawn_id === null) sp.spawn_id = idx;
  const ename = sp.entity_name || sp.name || `spawn_${idx}`;
  sp.entity_name = sp.name = ename;
  const sname = sp.section_name || sp.section || 'stalker';
  sp.section_name = sp.section = sname;
  const pos = Array.isArray(sp.position) && sp.position.length >= 3
    ? [Number(sp.position[0]) || 0, Number(sp.position[1]) || 0, Number(sp.position[2]) || 0]
    : [0, 0, 0];
  sp.position = pos;
  const rawRot = sp.rotation || sp.angle;
  const rot = Array.isArray(rawRot) && rawRot.length >= 3
    ? [Number(rawRot[0]) || 0, Number(rawRot[1]) || 0, Number(rawRot[2]) || 0]
    : [0, 0, 0];
  sp.rotation = sp.angle = rot;
  // Preserve null GVID/LVID (level.spawn graph_points and other
  // non-ALife entities genuinely have none); coercing to 0 would
  // claim vertex 0 of another level.
  const gvid = sp.game_vertex_id ?? sp.graph_id ?? null;
  sp.game_vertex_id = sp.graph_id = (gvid === null ? null : Number(gvid));
  const lvid = sp.level_vertex_id ?? sp.node_id ?? null;
  sp.level_vertex_id = sp.node_id = (lvid === null ? null : Number(lvid));
  if (sp.visual === undefined || sp.visual === null) sp.visual = '';
  return sp;
}

function applyGridSnap(mode) {
  if (!transformControl) return;
  const deg15 = 15 * Math.PI / 180;
  const chk3d = document.getElementById('chkGridSnap3D');
  if (mode === '0.5') {
    transformControl.setTranslationSnap(0.5);
    transformControl.setRotationSnap(deg15);
    if (chk3d) chk3d.checked = true;
  } else if (mode === '1.0') {
    transformControl.setTranslationSnap(1.0);
    transformControl.setRotationSnap(deg15);
    if (chk3d) chk3d.checked = true;
  } else if (mode === '15deg') {
    transformControl.setTranslationSnap(null);
    transformControl.setRotationSnap(deg15);
    if (chk3d) chk3d.checked = false;
  } else {
    transformControl.setTranslationSnap(null);
    transformControl.setRotationSnap(null);
    if (chk3d) chk3d.checked = false;
  }
}

function isInvisibleLogicSpawn(sp) {
  if (!sp) return false;
  if (sp.visual && String(sp.visual).trim() !== '') return false;
  const sec = (sp.section_name || sp.section || '').toLowerCase();
  const name = (sp.entity_name || sp.name || '').toLowerCase();
  return (
    sec.includes('space_restrictor') ||
    sec.includes('smart_terrain') ||
    sec.includes('smart_cover') ||
    sec.includes('anomal_zone') ||
    sec.includes('camp_zone') ||
    sec.includes('graph_point') ||
    sec.includes('level_changer') ||
    sec.includes('zone_') ||
    name.includes('space_restrictor') ||
    !sp.visual
  );
}

function getSpawnMarkerBaseColor(sp) {
  const sec = sp.section_name || sp.section || '';
  if (sec.includes('smart_terrain') || sec.includes('Smart')) return 0x8ab8b8;
  if (sec.includes('zone_') || sec.includes('anom')) return 0xc47a68;
  if (sec.includes('space_restrictor') || sec.includes('level_changer')) return 0x174b50;
  if (sp.visual) return 0xd6a055;
  return 0xa9b287;
}

const _markerShared = { geom: null, mats: new Map() };
function spawnMarkerMaterial(color, selected) {
  const key = `${color}:${selected ? 1 : 0}`;
  let mat = _markerShared.mats.get(key);
  if (!mat) {
    mat = new THREE.MeshStandardMaterial({
      color: selected ? 0xffffff : color,
      emissive: selected ? 0xc58a3a : 0x000000,
      roughness: 0.3
    });
    mat.userData.shared = true;
    _markerShared.mats.set(key, mat);
  }
  return mat;
}

function loadedSpawnOgfIndexSet() {
  const set = new Set();
  if (spawnOgfGroup) spawnOgfGroup.children.forEach(c => set.add(c.userData.spawnIndex));
  return set;
}

function updateSpawnMarkerHighlight() {
  if (!spawnGroup) return;
  const showLogic = Boolean(document.getElementById('chkLogicZones')?.checked);
  const loadedOgf = loadedSpawnOgfIndexSet();
  spawnGroup.children.forEach(mesh => {
    const idx = mesh.userData.spawnIndex;
    const sp = currentSpawns[idx];
    if (!sp) return;
    const hasLoadedOgf = loadedOgf.has(idx);
    const isLogic = isInvisibleLogicSpawn(sp);
    mesh.visible = ((idx === selectedSpawnIndex && !hasLoadedOgf) || (!hasLoadedOgf && (!isLogic || showLogic))) && isMarkerCategoryVisible(sp);
    const inMulti = idx === selectedSpawnIndex || multiSelectedSpawnIndices.has(idx);
    mesh.material = spawnMarkerMaterial(getSpawnMarkerBaseColor(sp), inMulti);
  });
}

function rebuildSpawnMarkers() {
  if (transformControl) transformControl.detach();
  if (spawnGroup) { mapScene.remove(spawnGroup); disposeStudioObject3D(spawnGroup); }
  spawnGroup = new THREE.Group();
  if (!_markerShared.geom) {
    _markerShared.geom = new THREE.OctahedronGeometry(0.45, 1);
    _markerShared.geom.userData.shared = true;
  }
  const showLogic = Boolean(document.getElementById('chkLogicZones')?.checked);
  const loadedOgf = loadedSpawnOgfIndexSet();

  currentSpawns.forEach((sp, i) => {
    normalizeSpawnObject(sp, i);
    const mesh = new THREE.Mesh(
      _markerShared.geom,
      spawnMarkerMaterial(getSpawnMarkerBaseColor(sp), i === selectedSpawnIndex)
    );
    mesh.position.set(sp.position[0], sp.position[1] + 1.2, sp.position[2]);
    const isLogic = isInvisibleLogicSpawn(sp);
    mesh.userData = { spawnIndex: i, isMarkerSphere: true, isLogicZone: isLogic };
    const hasLoadedOgf = loadedOgf.has(i);
    mesh.visible = ((i === selectedSpawnIndex && !hasLoadedOgf) || (!hasLoadedOgf && (!isLogic || showLogic))) && isMarkerCategoryVisible(sp);
    spawnGroup.add(mesh);
  });
  mapScene.add(spawnGroup);
}

// Entity-category visibility for 3D spawn markers / meshes in the World tab.
// Default: every entity category's 3D markers are visible. Toggled from the
// World left sidebar (Marker Categories). Keys match spawnCategory() keys.
const MARKER_CATEGORY_KEYS = [
  'transitions', 'smart', 'anomalies', 'logic', 'npcs', 'mutants',
  'items', 'props', 'other',
];
const markerCategoryVisibility = Object.fromEntries(
  MARKER_CATEGORY_KEYS.map((key) => [key, true])
);

// Pure: category key for a spawn (first element of the spawnCategory pair).
function markerCategoryKey(sp) {
  const cat = spawnCategory(sp);
  return (cat && cat[0]) || 'other';
}

// Pure: is this spawn's entity category currently visible in the 3D viewport?
function isMarkerCategoryVisible(sp) {
  return markerCategoryVisibility[markerCategoryKey(sp)] !== false;
}

window.toggleMarkerCategory = function (key) {
  if (!(key in markerCategoryVisibility)) return;
  markerCategoryVisibility[key] = !markerCategoryVisibility[key];
  if (typeof window !== "undefined" && typeof rebuildSpawnMarkers === "function") {
    try { rebuildSpawnMarkers(); } catch (e) { /* viewport not ready yet */ }
  }
  if (typeof window !== "undefined" && typeof updateSpawnMarkerHighlight === "function") {
    try { updateSpawnMarkerHighlight(); } catch (e) { /* viewport not ready yet */ }
  }
};
window.getMarkerCategoryVisibility = function () {
  return { ...markerCategoryVisibility };
};
window.refreshMarkerCategoryChips = function () {
  const vis = getMarkerCategoryVisibility();
  MARKER_CATEGORY_KEYS.forEach((key) => {
    const el = document.getElementById('chkMarker-' + key);
    if (el) el.checked = vis[key] !== false;
  });
};

const SPAWN_LIST_RENDER_CAP = 350;
const SPAWN_GROUP_RENDER_CAP = 100;
const spawnListState = { category: 'all', expanded: new Set(), shown: {} };

function spawnCategory(sp) {
  const sec = (sp.section_name || sp.section || '').toLowerCase();
  const name = (sp.entity_name || sp.name || '').toLowerCase();
  const vis = (sp.visual || '').toLowerCase();
  if (sp.level_changer || sec.includes('level_changer')) return ['transitions', 'Transitions'];
  if (sec.includes('smart_terrain') || name.includes('smart_terrain')) return ['smart', 'Smart Terrains'];
  if (sec.includes('anomal') || sec.includes('zone_') || name.includes('anomal_zone')) return ['anomalies', 'Anomaly Zones'];
  if (sec.includes('space_restrictor') || sec.includes('smart_cover') || sec.includes('camp_zone') || sec.includes('graph_point')) return ['logic', 'Logic / Restrictors'];
  if (/stalker|bandit|military|monolith|ecolog|duty|freedom|mercenary|actor|npc|trader|mechanic/.test(sec + ' ' + vis)) return ['npcs', 'NPCs'];
  if (/boar|flesh|dog|pseudodog|bloodsucker|snork|chimera|burer|controller|poltergeist|zombie|mutant|rat|cat|tushkano|izlom|gigant|psysucker/.test(sec + ' ' + vis)) return ['mutants', 'Mutants'];
  if (vis.includes('dynamics/') || /wpn_|ammo|medkit|bandage|food|drink|device|detector|artefact|artifact|box|inventory|item/.test(sec)) return ['items', 'Items & Props'];
  if (vis) return ['props', 'Props & Objects'];
  return ['other', 'Other'];
}

function spawnItemElement(sp) {
  const realIndex = currentSpawns.indexOf(sp);
  normalizeSpawnObject(sp, realIndex >= 0 ? realIndex : 0);
  const div = document.createElement('div');
  div.className = 'list-item spawn-item' + ((realIndex === selectedSpawnIndex || multiSelectedSpawnIndices.has(realIndex)) ? ' selected' : '');
  div.dataset.spawnIndex = String(realIndex);
  const spawnName = sp.entity_name || sp.name || '(unnamed)';
  const spawnSection = sp.section_name || sp.section || '';
  const visBadge = sp.visual ? `<span class="spawn-ogf-badge" title="${escapeHtml(sp.visual)}">3D</span>` : '';
  const navBits = [];
  if (sp.game_vertex_id !== null && sp.game_vertex_id !== undefined) navBits.push(`GVID ${sp.game_vertex_id}`);
  if (sp.level_vertex_id !== null && sp.level_vertex_id !== undefined) navBits.push(`LVID ${sp.level_vertex_id}`);
  if (sp.level_changer && sp.level_changer.dest_level) navBits.push(`→ ${sp.level_changer.dest_level}`);
  if (sp.source) navBits.push(sp.source);
  div.title = [spawnName, spawnSection, sp.visual || '', navBits.join(' · ')].filter(Boolean).join('\n');
  div.innerHTML = `
    <div class="spawn-main">
      <div class="spawn-name-row"><strong class="spawn-name">${escapeHtml(spawnName)}</strong>${visBadge}</div>
      <div class="sub spawn-meta">${escapeHtml(spawnSection)}${navBits.length ? ' · ' + escapeHtml(navBits.join(' · ')) : ''}</div>
    </div>
    <span class="spawn-index">#${sp.idx ?? sp.spawn_id ?? realIndex}</span>`;
  div.onclick = () => selectSpawn(realIndex, true);
  return div;
}

function renderSpawnList(spawns) {
  const container = document.getElementById('spawnList');
  container.innerHTML = '';
  if (!spawns.length) {
    const empty = document.createElement('div');
    empty.className = 'list-item';
    empty.style.cursor = 'default';
    empty.innerHTML = '<div><strong>No spawns match</strong>'
      + '<div class="sub">Clear the filter or load a level with spawns.</div></div>';
    container.appendChild(empty);
    return;
  }
  const searching = Boolean(document.getElementById('spawnSearch')?.value.trim());
  const groups = new Map();
  spawns.forEach((sp) => {
    const [key, label] = spawnCategory(sp);
    if (!groups.has(key)) groups.set(key, { key, label, items: [] });
    groups.get(key).items.push(sp);
  });
  const ordered = [...groups.values()].sort((a, b) => b.items.length - a.items.length);

  const chips = document.createElement('div');
  chips.className = 'spawn-chips';
  const chipDefs = [['all', 'All', spawns.length],
    ...ordered.map(g => [g.key, g.label, g.items.length])];
  chipDefs.forEach(([key, label, count]) => {
    const chip = document.createElement('button');
    chip.type = 'button';
    chip.className = 'spawn-chip' + (spawnListState.category === key ? ' active' : '');
    chip.textContent = `${label} ${count}`;
    chip.onclick = () => {
      spawnListState.category = key;
      if (key !== 'all') spawnListState.expanded.add(key);
      renderSpawnList(spawns);
    };
    chips.appendChild(chip);
  });
  container.appendChild(chips);

  ordered.forEach((group) => {
    if (spawnListState.category !== 'all' && spawnListState.category !== group.key) return;
    const expanded = searching || spawnListState.category === group.key
      || spawnListState.expanded.has(group.key);
    const head = document.createElement('button');
    head.type = 'button';
    head.className = 'spawn-group-head';
    head.setAttribute('aria-expanded', expanded ? 'true' : 'false');
    head.innerHTML = `<span class="spawn-group-caret">${expanded ? '▾' : '▸'}</span>`
      + `<span class="spawn-group-label">${escapeHtml(group.label)}</span>`
      + `<span class="spawn-group-count">${group.items.length}</span>`;
    head.onclick = () => {
      if (spawnListState.expanded.has(group.key)) spawnListState.expanded.delete(group.key);
      else spawnListState.expanded.add(group.key);
      if (spawnListState.category === group.key) spawnListState.category = 'all';
      renderSpawnList(spawns);
    };
    container.appendChild(head);
    if (!expanded) return;
    const shown = spawnListState.shown[group.key] || SPAWN_GROUP_RENDER_CAP;
    group.items.slice(0, shown).forEach(sp => container.appendChild(spawnItemElement(sp)));
    if (group.items.length > shown) {
      const more = document.createElement('button');
      more.type = 'button';
      more.className = 'spawn-show-more';
      more.textContent = `Show more (${shown} of ${group.items.length})`;
      more.onclick = () => {
        spawnListState.shown[group.key] = shown + SPAWN_GROUP_RENDER_CAP;
        renderSpawnList(spawns);
      };
      container.appendChild(more);
    }
  });
}

// M3.2: Placed Objects outliner on the left sidebar. Renders
// window.placedStudioObjects (synced from the backend on level load /
// place / delete) and writes each click through the shared
// studioStore selection contract so Outliner, viewport ring/gizmo and
// Inspector stay in sync for `kind: placed`.
let _placedListSelectionAnchor = null;

window.syncPlacedSelectionToStore = function syncPlacedSelectionToStore(primaryId) {
  const existing = new Set(
    (window.placedStudioObjects || []).map((o) => o.id));
  const ids = (window.selectedStudioObjectIds || [])
    .filter((id) => existing.has(id));
  if (primaryId && existing.has(primaryId) && !ids.includes(primaryId)) {
    ids.push(primaryId);
  }
  if (!primaryId && window.selectedStudioObjectId
      && existing.has(window.selectedStudioObjectId)) {
    if (!ids.includes(window.selectedStudioObjectId)) {
      ids.push(window.selectedStudioObjectId);
    }
  }
  window.selectedStudioObjectIds = ids;
  if (typeof window.studioStore?.select === 'function') {
    if (!ids.length) {
      window.studioStore.clearSelection?.();
    } else {
      const active = primaryId || window.selectedStudioObjectId || ids[0];
      window.studioStore.select(
        ids.map((id) => `placed:${id}`),
        {
          active: `placed:${active}`,
          mode: window.editorMode || 'translate',
          kind: 'placed',
        });
    }
  }
}

window.applyPlacedOutlinerPointerSelect = function (clickedId, event) {
  const objects = placedObjectsForOutliner();
  const visibleIds = objects.map((o) => o.id);
  const wire = window.StudioQuestWire;
  const cur = (window.selectedStudioObjectIds || []).slice();
  let result = { ids: clickedId ? [clickedId] : [], primary: clickedId || null,
    anchor: _placedListSelectionAnchor };
  if (wire && typeof wire.placedListSelectionClick === 'function' && clickedId) {
    result = wire.placedListSelectionClick({
      visibleIds,
      currentIds: cur,
      clickedId,
      anchorId: _placedListSelectionAnchor,
      shiftKey: Boolean(event && event.shiftKey),
      ctrlOrMeta: Boolean(event && (event.ctrlKey || event.metaKey)),
    });
  }
  _placedListSelectionAnchor = result.anchor;
  window.selectedStudioObjectIds = result.ids;
  const primary = result.primary;
  if (primary) {
    if (typeof window.selectStudioPlaced3DObject === 'function') {
      window.selectStudioPlaced3DObject(primary,
        result.ids.length === 1 && !(event && event.shiftKey),
        { keepMulti: true });
    }
  } else {
    window.selectedStudioObjectId = null;
    window.renderPlacedList?.();
    if (typeof window.renderPlaced3DObjectsOnMap === 'function') {
      window.renderPlaced3DObjectsOnMap();
    }
    window.syncPlacedSelectionToStore(null);
  }
};

function placedObjectsForOutliner() {
  const all = Array.isArray(window.placedStudioObjects) ? window.placedStudioObjects : [];
  const wire = window.StudioQuestWire;
  const query = document.getElementById('inpPlacedSearch')?.value || '';
  const group = document.getElementById('selPlacedGroupFilter')?.value || '';
  return wire ? wire.filterPlacedObjects(all, query, group) : all;
}

function renderPlacedList() {
  const container = document.getElementById('placedList');
  if (!container) return;
  const badge = document.getElementById('placedCountBadge');
  const allObjects = Array.isArray(window.placedStudioObjects) ? window.placedStudioObjects : [];
  const objects = placedObjectsForOutliner();
  if (badge) badge.textContent = String(allObjects.length);
  container.innerHTML = '';
  if (!objects.length) {
    const empty = document.createElement('div');
    empty.className = 'list-item';
    empty.style.cursor = 'default';
    empty.innerHTML = '<div><strong>No placed objects</strong>'
      + '<div class="sub">Place objects in the 3D viewport (R / palette) or import them from a project.</div></div>';
    container.appendChild(empty);
    return;
  }
  const selectedIds = new Set(window.selectedStudioObjectIds || []);
  if (window.selectedStudioObjectId) selectedIds.add(window.selectedStudioObjectId);
  objects.forEach((obj) => {
    const isSelected = selectedIds.has(obj.id);
    const div = document.createElement('div');
    div.className = 'list-item' + (isSelected ? ' selected' : '');
    div.title = `${obj.name || obj.id} [${obj.section || '-'}]`;
    div.innerHTML = `<div class="spawn-main"><div class="spawn-name-row"><strong class="spawn-name">${escapeHtml(obj.name || obj.id)}</strong></div><div class="sub spawn-meta">${escapeHtml(obj.section || '-')} · ${Number(obj.x || 0).toFixed(1)}, ${Number(obj.y || 0).toFixed(1)}, ${Number(obj.z || 0).toFixed(1)}</div></div><span class="spawn-index">${String(obj.id).slice(-6)}</span>`;
    div.onclick = (e) => {
      window.applyPlacedOutlinerPointerSelect?.(obj.id, e);
    };
    container.appendChild(div);
  });
}

// M3.2 Place palette: user picks a preset → enters Place mode → ghost follows
// cursor on CFORM → click places. `window.studioPlacePaletteSpec` is read first
// by getActivePlacementSpec() in placement_3d_workspace.js before any other
// preset source. Additive — default behaviour unchanged when the palette is unused.
window.studioPlacePaletteSpec = null;

window.placePalettePick = function (section, mesh, category) {
  window.studioPlacePaletteSpec = { section: section || "", mesh: mesh || "", category: category || "item" };
  const status = document.getElementById('placePaletteStatus');
  if (status) status.textContent = `(section: ${escapeHtml(section || '-')}) · ${escapeHtml(category || 'item')}`;
  // Enter Place mode so the ghost follows the cursor and click places.
  if (typeof window.setGizmoMode === 'function') window.setGizmoMode('place');
  if (typeof window.showStudioToast === 'function') {
    window.showStudioToast(`Place palette: ${escapeHtml(category || 'item')} ready — click terrain to place`, true);
  }
};

window.togglePlacePalette = function () {
  const panel = document.getElementById('placePalette');
  if (!panel) return;
  const hidden = panel.style.display === 'none';
  panel.style.display = hidden ? '' : 'none';
};

window.toggleMarkerCategoryMenu = function () {
  const panel = document.getElementById('markerCategory');
  if (!panel) return;
  const hidden = panel.style.display === 'none';
  panel.style.display = hidden ? '' : 'none';
  if (!hidden) window.refreshMarkerCategoryChips?.();
};

function filterSpawns() {
  const tokens = document.getElementById('spawnSearch').value
    .toLowerCase().split(/\s+/).filter(Boolean);
  const filtered = currentSpawns.filter(s => {
    if (!tokens.length) return true;
    const hay = [s.entity_name || s.name || '',
                 s.section_name || s.section || '',
                 s.visual || '', s.story_id || '', s.source || '',
                 spawnCategory(s)[1]]
      .join(' ').toLowerCase();
    return tokens.every(t => hay.includes(t));
  });
  renderSpawnList(filtered);
}

function syncSpawn3DAndMarkerPositions(index) {
  const sp = currentSpawns[index];
  if (!sp) return;
  normalizeSpawnObject(sp, index);
  if (spawnGroup) {
    spawnGroup.children.forEach(m => {
      if (m.userData.spawnIndex === index && m !== transformControl?.object) {
        m.position.set(sp.position[0], sp.position[1] + 1.2, sp.position[2]);
      }
    });
  }
  if (spawnOgfGroup) {
    spawnOgfGroup.children.forEach(c => {
      if (c.userData.spawnIndex === index && c !== transformControl?.object) {
        c.position.set(sp.position[0], sp.position[1], sp.position[2]);
        c.rotation.set(sp.rotation[0], sp.rotation[1], sp.rotation[2], 'YXZ');
      }
    });
  }
  if (transformControl) {
    transformControl.updateMatrixWorld();
  }
  if (selectionRingMesh && selectionRingMesh.visible) {
    selectionRingMesh.position.set(sp.position[0], sp.position[1] + 0.15, sp.position[2]);
  }
}

window._sdkAxisLock = 'XYZ';
function applySdkAxisLock(axisMode) {
  window._sdkAxisLock = axisMode || 'XYZ';
  if (!transformControl) return;
  transformControl.showX = axisMode.includes('X');
  transformControl.showY = axisMode.includes('Y');
  transformControl.showZ = axisMode.includes('Z');
}

function alignSpawnRotationToNormal(sp, normalVec) {
  if (!normalVec || !sp) return;
  const up = new THREE.Vector3(0, 1, 0);
  const n = normalVec.clone().normalize();
  if (n.y < 0) n.negate();
  const q = new THREE.Quaternion().setFromUnitVectors(up, n);
  const yaw = (sp.rotation && sp.rotation[1]) ? sp.rotation[1] : 0;
  const qYaw = new THREE.Quaternion().setFromAxisAngle(up, yaw);
  q.multiply(qYaw);
  const eul = new THREE.Euler().setFromQuaternion(q, 'YXZ');
  sp.rotation = sp.angle = [Number(eul.x.toFixed(3)), Number(eul.y.toFixed(3)), Number(eul.z.toFixed(3))];
  const rx = document.getElementById('inspRotX'), ry = document.getElementById('inspRotY'), rz = document.getElementById('inspRotZ');
  if (rx) rx.value = Number((sp.rotation[0] * RAD2DEG).toFixed(1));
  if (ry) ry.value = Number((sp.rotation[1] * RAD2DEG).toFixed(1));
  if (rz) rz.value = Number((sp.rotation[2] * RAD2DEG).toFixed(1));
}

function applyGizmoScaleAxisPolicy() {
  if (!transformControl || transformControl.getMode() !== 'scale') return;
  const obj = transformControl.object;
  const uniformPlaced = Boolean(obj?.userData?.studioObjectId);
  transformControl.showX = true;
  transformControl.showY = !uniformPlaced;
  transformControl.showZ = !uniformPlaced;
}

function reattachActiveObjectToGizmo() {
  if (!transformControl || editorMode === 'place') return;
  if (transformControl.object) {
    applyGizmoScaleAxisPolicy();
    return;
  }
  if (window.selectedStudioObjectId && window.studioPlacementGroup3D) {
    const g = window.studioPlacementGroup3D.children.find(c => c.userData?.studioObjectId === window.selectedStudioObjectId);
    if (g) { transformControl.attach(g); return; }
  }
  if (selectedSpawnIndex >= 0) {
    selectSpawn(selectedSpawnIndex, false);
  }
}

function setGizmoMode(mode) {
  editorMode = mode;
  window.editorMode = mode;
  if (typeof window.onStudioGizmoModeChanged === 'function') {
    window.onStudioGizmoModeChanged(mode);
  }
  ['btnModeSelect', 'btnModeRotate', 'btnModeScale', 'btnModePlace'].forEach(id => {
    const el = document.getElementById(id);
    if (el) el.classList.remove('btn-primary');
  });
  if (mode === 'translate') {
    document.getElementById('btnModeSelect')?.classList.add('btn-primary');
    if (transformControl) {
      transformControl.setMode('translate');
      applySdkAxisLock(window._sdkAxisLock);
      reattachActiveObjectToGizmo();
      transformControl.showX = true;
      transformControl.showY = true;
      transformControl.showZ = true;
    }
  } else if (mode === 'rotate') {
    document.getElementById('btnModeRotate')?.classList.add('btn-primary');
    if (transformControl) {
      transformControl.setMode('rotate');
      applySdkAxisLock(window._sdkAxisLock);
      reattachActiveObjectToGizmo();
      transformControl.showX = true;
      transformControl.showY = true;
      transformControl.showZ = true;
    }
  } else if (mode === 'scale') {
    document.getElementById('btnModeScale')?.classList.add('btn-primary');
    if (transformControl) {
      transformControl.setMode('scale');
      applySdkAxisLock(window._sdkAxisLock);
      reattachActiveObjectToGizmo();
      applyGizmoScaleAxisPolicy();
    }
  } else if (mode === 'place') {
    document.getElementById('btnModePlace')?.classList.add('btn-primary');
    if (transformControl) transformControl.detach();
  }
}

function raycastGroundAt(x, y, z, includeStatic = true) {
  const targets = [];
  if (cformMeshes[0]) targets.push(cformMeshes[0]);
  if (includeStatic && cformMeshes[1]) targets.push(cformMeshes[1]);
  if (includeStatic && cformMeshes[2]) targets.push(cformMeshes[2]);
  if (targets.length === 0) return null;
  const curY = Number.isFinite(y) ? y : 50.0;
  const downDir = new THREE.Vector3(0, -1, 0);
  const ray = new THREE.Raycaster(new THREE.Vector3(x, curY + 120.0, z), downDir, 0.01, 500.0);
  ray.firstHitOnly = false;
  const hits = ray.intersectObjects(targets, false);
  if (!hits || hits.length === 0) return null;
  const belowHits = hits.filter(h => h.point && h.point.y <= curY + 0.45);
  if (belowHits.length > 0) {
    belowHits.sort((a, b) => b.point.y - a.point.y);
    return belowHits[0];
  }
  const sortedAsc = hits.slice().sort((a, b) => a.point.y - b.point.y);
  return sortedAsc[0];
}
window.raycastGroundAt = raycastGroundAt;

function alignThreeObjectToNormal(threeObj, normalVec, yawRad) {
  if (!threeObj || !normalVec) return;
  const up = new THREE.Vector3(0, 1, 0);
  const n = normalVec.clone().normalize();
  if (n.y < 0) n.negate();
  const q = new THREE.Quaternion().setFromUnitVectors(up, n);
  const qYaw = new THREE.Quaternion().setFromAxisAngle(up, yawRad || 0);
  q.multiply(qYaw);
  threeObj.quaternion.copy(q);
}
window.alignThreeObjectToNormal = alignThreeObjectToNormal;

// Paket AB: real AI-node snap.  The old "Vertex/AI-Snap" was a
// 0.7m grid fake (two different formulas, no AI data at all).
// Now Ground (G) with the checkbox on asks the backend for the
// nearest level.ai node (node_pos/distance/lvid) and moves the
// selection exactly onto it.  No level.ai, a far node (>10m:
// off-navmesh, snapping would teleport) or a stale selection
// after the fetch = honest error toast, nothing moves.
const AI_NODE_SNAP_MAX_DIST = 10.0;
async function fetchAiNodeSnap(level, x, y, z) {
  const res = await fetch(`/api/nearest_ai_node/${encodeURIComponent(level)}?x=${x}&y=${y}&z=${z}`);
  const data = await res.json().catch(() => ({}));
  if (!res.ok || data.error) {
    throw new Error(data.error || `nearest AI node request failed (HTTP ${res.status})`);
  }
  const pos = data.node_pos;
  if (!Array.isArray(pos) || pos.length !== 3 || !pos.every(Number.isFinite)
      || !Number.isFinite(data.distance)) {
    throw new Error('nearest AI node response has no usable node position');
  }
  if (data.distance > AI_NODE_SNAP_MAX_DIST) {
    throw new Error(`nearest AI node is ${data.distance.toFixed(1)}m away (limit ${AI_NODE_SNAP_MAX_DIST}m) -- selection is off the navmesh, nothing moved`);
  }
  return { x: pos[0], y: pos[1], z: pos[2], distance: data.distance, lvid: data.level_vertex_id };
}
window.fetchAiNodeSnap = fetchAiNodeSnap;

async function snapSelectedSpawnToGround() {
  const normalAlign = Boolean(document.getElementById('chkSdkNormalAlign')?.checked);
  const aiSnap = Boolean(document.getElementById('chkSdkVertexSnap')?.checked);
  const gridMode = document.getElementById('gridSnapSelect')?.value || 'off';
  const gridStep = (gridMode === '0.5' || gridMode === '1.0') ? parseFloat(gridMode) : (document.getElementById('chkGridSnap3D')?.checked ? 0.5 : 0);
  const levelAtStart = currentLevel;

  // Resolve the AI node first (before any mutation).  Returns
  // null when AI snap is off; throws -> caller toasts + aborts.
  async function aiNodeFor(x, y, z) {
    if (!aiSnap) return null;
    const node = await fetchAiNodeSnap(levelAtStart, x, y, z);
    if (currentLevel !== levelAtStart) {
      throw new Error('level changed while looking up the AI node, nothing moved');
    }
    return node;
  }
  function aiSuffix(node, usedNodeY) {
    return node ? ` onto AI node ${node.lvid} (${node.distance.toFixed(2)}m away${usedNodeY ? ', height from navmesh (no ground hit)' : ''})` : '';
  }

  // Case 1: Placed Studio 3D Object (SDK 0.7)
  if (window.selectedStudioObjectId && Array.isArray(window.placedStudioObjects)) {
    const obj = window.placedStudioObjects.find(o => o.id === window.selectedStudioObjectId);
    if (obj) {
      let node = null;
      try { node = await aiNodeFor(obj.x, obj.y, obj.z); }
      catch (err) { window.showStudioToast?.(`AI-Node Snap failed: ${err.message || err}`, true); return; }
      if (window.selectedStudioObjectId !== obj.id) {
        window.showStudioToast?.('AI-Node Snap aborted: selection changed, nothing moved', true); return;
      }
      // AI node wins over the grid: rounding to the grid would
      // move the object off the node again.
      const sx = node ? node.x : (gridStep > 0 ? Math.round(obj.x / gridStep) * gridStep : obj.x);
      const sz = node ? node.z : (gridStep > 0 ? Math.round(obj.z / gridStep) * gridStep : obj.z);
      const hit = raycastGroundAt(sx, obj.y, sz);
      if (!hit && !node) {
        window.showStudioToast?.(`No ground hit below '${obj.name}' -- nothing moved`, true);
        return;
      }
      obj.x = Number(sx.toFixed(3));
      obj.y = Number((hit ? hit.point.y : node.y).toFixed(3));
      obj.z = Number(sz.toFixed(3));
      const g = window.studioPlacementGroup3D?.children.find(c => c.userData?.studioObjectId === obj.id);
      if (g) {
        g.position.set(obj.x, obj.y, obj.z);
        if (normalAlign && hit && hit.face) {
          alignThreeObjectToNormal(g, hit.face.normal, ((obj.rot_y || 0) * Math.PI) / 180);
        }
        if (typeof window.commitStudioObjectGizmoTransform === 'function') {
          window.commitStudioObjectGizmoTransform(g);
        }
      }
      if (selectionRingMesh) {
        selectionRingMesh.position.set(obj.x, obj.y + 0.12, obj.z);
        selectionRingMesh.visible = true;
      }
      window.refreshPlacedObjectUiAfterTransform?.(obj, { reattachGizmo: true });
      window.showStudioToast?.(`Snapped '${obj.name}' to ground at Y=${obj.y.toFixed(2)}m${aiSuffix(node, !hit)}`, false);
      return;
    }
  }

  if (window._selectedStaticVisual?.proxyGroup) {
    window.showStudioToast?.(
      'Static level.geom geometry is read-only and cannot be moved. Edit spawns or placed Studio objects instead.',
      true
    );
    return;
  }

  // Case 3: Level Spawn (all.spawn)
  if (selectedSpawnIndex < 0 || !currentSpawns[selectedSpawnIndex]) return;
  const sp = currentSpawns[selectedSpawnIndex];
  const spawnIndexAtStart = selectedSpawnIndex;
  let node = null;
  try { node = await aiNodeFor(sp.position[0], sp.position[1], sp.position[2]); }
  catch (err) { window.showStudioToast?.(`AI-Node Snap failed: ${err.message || err}`, true); return; }
  if (selectedSpawnIndex !== spawnIndexAtStart || currentSpawns[selectedSpawnIndex] !== sp) {
    window.showStudioToast?.('AI-Node Snap aborted: selection changed, nothing moved', true); return;
  }
  const sx = node ? node.x : (gridStep > 0 ? Math.round(sp.position[0] / gridStep) * gridStep : sp.position[0]);
  const sz = node ? node.z : (gridStep > 0 ? Math.round(sp.position[2] / gridStep) * gridStep : sp.position[2]);
  const hit = raycastGroundAt(sx, sp.position[1], sz);
  if (!hit && !node) {
    window.showStudioToast?.(`No ground hit below '${sp.entity_name || sp.name}' -- nothing moved`, true);
    return;
  }
  pushUndoSnapshot(node ? 'Snap spawn to AI node' : 'Snap spawn to ground');
  sp.position[0] = Number(sx.toFixed(3));
  sp.position[1] = Number((hit ? hit.point.y : node.y).toFixed(3));
  sp.position[2] = Number(sz.toFixed(3));
  document.getElementById('inspPosX').value = sp.position[0];
  document.getElementById('inspPosY').value = sp.position[1];
  document.getElementById('inspPosZ').value = sp.position[2];
  if (normalAlign && hit && hit.face) {
    alignSpawnRotationToNormal(sp, hit.face.normal);
  }
  selectSpawn(selectedSpawnIndex, false);
  triggerAutoSaveSpawns();
  window.showStudioToast?.(`Snapped spawn '${sp.entity_name || sp.name}' to ground at Y=${sp.position[1].toFixed(2)}m${aiSuffix(node, !hit)}`, false);
}
window.snapSelectedSpawnToGround = snapSelectedSpawnToGround;

function updateUniversalPickCard(typeLabel, coordsText, title, subtitle, deepObj) {
  document.getElementById('pickTypeBadge').textContent = typeLabel;
  document.getElementById('pickCoordBadge').textContent = coordsText;
  document.getElementById('pickTitle').textContent = title;
  document.getElementById('pickSubtitle').textContent = subtitle;
  document.getElementById('pickDeepBody').textContent =
    typeof deepObj === 'string' ? deepObj : JSON.stringify(deepObj, null, 2);
}

function selectSpawn(index, flyTo = true, keepMultiSelection = false) {
  if (index < 0 || index >= currentSpawns.length) return;
  if (!keepMultiSelection) multiSelectedSpawnIndices = new Set([index]);
  if (window._selectedStaticVisual && window._selectedStaticVisual.proxyGroup) { mapScene.remove(window._selectedStaticVisual.proxyGroup); disposeStudioObject3D(window._selectedStaticVisual.proxyGroup); window._selectedStaticVisual = null; }
  window.selectedStudioObjectId = null;
  window.selectedStudioObjectIds = [];
  window.renderPlacedList?.();
  selectedSpawnIndex = index;
  // Write spawn selection through the shared studioStore selection
  // contract (World ids: spawn:<level>:<index>) so viewport, Outliner
  // and Inspector stay in sync.
  const spawnId = `spawn:${currentLevel}:${index}`;
  window.studioStore?.select([spawnId], { active: spawnId, mode: "translate", kind: 'spawn' });
  applyInspectorTransformFieldsReadOnly(false);
  // M3.2 §5.2: an object is selected → show the transform/edit fields and
  // hide the "No selection" empty state.
  const editFields = document.getElementById('inspectorEditFields');
  const emptyState = document.getElementById('inspectorEmptyState');
  if (editFields) editFields.style.display = '';
  if (emptyState) emptyState.style.display = 'none';
  // Paket I: quest-binding box follows the spawn selection.
  if (typeof window.refreshPlacedQuestBinding === 'function') {
    window.refreshPlacedQuestBinding();
  }
  const sp = normalizeSpawnObject(currentSpawns[index], index);
  document.getElementById('inspName').value = sp.entity_name || sp.name || '';
  document.getElementById('inspSection').value = sp.section_name || sp.section || '';
  document.getElementById('inspVisual').value = sp.visual || '';
  document.getElementById('inspPosX').value = sp.position[0];
  document.getElementById('inspPosY').value = sp.position[1];
  document.getElementById('inspPosZ').value = sp.position[2];
  document.getElementById('inspRotX').value = Number((sp.rotation[0] * RAD2DEG).toFixed(1));
  document.getElementById('inspRotY').value = Number((sp.rotation[1] * RAD2DEG).toFixed(1));
  document.getElementById('inspRotZ').value = Number((sp.rotation[2] * RAD2DEG).toFixed(1));
  document.getElementById('inspGvid').value = sp.game_vertex_id ?? sp.graph_id ?? '—';
  document.getElementById('inspLvid').value = sp.level_vertex_id ?? sp.node_id ?? '—';

  updateUniversalPickCard(
    'SPAWN / 3D-ENTITY',
    `${sp.position[0].toFixed(1)}, ${sp.position[1].toFixed(1)}, ${sp.position[2].toFixed(1)}`,
    `${sp.entity_name || sp.name || '(unnamed)'} [${sp.section_name || sp.section}]`,
    sp.level_changer && sp.level_changer.dest_level
      ? `Transition → ${sp.level_changer.dest_level}` +
        (sp.level_changer.dest_graph_point ? ` (${sp.level_changer.dest_graph_point})` : '') +
        ` · GVID ${sp.game_vertex_id ?? '—'} · LVID ${sp.level_vertex_id ?? '—'}`
      : (sp.visual ? `3D OGF: ${sp.visual}` : 'Logic / Smart-Terrain / Zone Object') +
        (sp.game_vertex_id !== null && sp.game_vertex_id !== undefined
          ? ` · GVID ${sp.game_vertex_id} · LVID ${sp.level_vertex_id ?? '—'}` : ''),
    sp
  );

  if (selectionRingMesh) {
    selectionRingMesh.position.set(sp.position[0], sp.position[1] + 0.15, sp.position[2]);
    selectionRingMesh.visible = true;
  }

  // Immediately load the real 3D OGF model + DDS texture for the clicked spawn!
  if (sp.visual) {
    spawnSingle3DOgfInMap(sp, index);
  }

  updateSpawnMarkerHighlight();
  // Spawn-Liste mit Auswahl synchronisieren (auch bei 3D-Klick/Marquee).
  document.querySelectorAll('#spawnList .list-item').forEach(el => {
    const idx = Number(el.dataset.spawnIndex);
    const isSel = idx === index || multiSelectedSpawnIndices.has(idx);
    el.classList.toggle('selected', isSel);
    if (idx === index) el.scrollIntoView({ block: 'nearest' });
  });

  // Attach 3D Transform Gizmo to the selected spawn's marker sphere or 3D OGF!
  if (transformControl && editorMode !== 'place') {
    const ogfObj = spawnOgfGroup?.children.find(c => c.userData.spawnIndex === index);
    const markerObj = spawnGroup?.children.find(c => c.userData.spawnIndex === index);
    const targetObj = ogfObj || markerObj;
    if (targetObj) {
      transformControl.attach(targetObj);
      transformControl.setMode(editorMode === 'rotate' ? 'rotate' : (editorMode === 'scale' ? 'scale' : 'translate'));
    }
  }

  if (flyTo) {
    mapControls.target.set(sp.position[0], sp.position[1], sp.position[2]);
    mapCamera.position.set(sp.position[0] + 14, sp.position[1] + 12, sp.position[2] + 14);
    mapControls.update();
  }
}

// Echte Marquee-Mehrfachauswahl (Shift+Drag in studio_pro_tabs.js):
// Indizes werden markiert (Liste + Marker), erster Treffer wird aktiv.
window.getMarqueeSpawnPositions = function () {
  return currentSpawns.map((sp, index) => ({
    index, x: sp.position[0], y: sp.position[1], z: sp.position[2]
  }));
};
window.applyMarqueeSpawnSelection = function (indices) {
  const valid = (indices || []).filter(i => i >= 0 && i < currentSpawns.length);
  multiSelectedSpawnIndices = new Set(valid);
  if (valid.length > 0) {
    selectSpawn(valid[0], false, true);
  } else {
    document.querySelectorAll('#spawnList .list-item').forEach(el => el.classList.remove('selected'));
    updateSpawnMarkerHighlight();
    window.studioStore?.clearSelection();
    clearInspector();
  }
  window.showStudioToast?.(
    valid.length > 0 ? `${valid.length} spawn(s) selected (marquee)` : 'Marquee: no spawns in selection',
    valid.length === 0
  );
  return valid.length;
};
window.getSelectedSpawnPlacementSpec = function () {
  if (window.selectedStudioObjectId && Array.isArray(window.placedStudioObjects)) {
    const o = window.placedStudioObjects.find(x => x.id === window.selectedStudioObjectId);
    if (o) return { section: o.section, mesh: o.mesh, category: o.category || 'item' };
  }
  const sp = currentSpawns[selectedSpawnIndex];
  if (!sp) return null;
  return {
    section: sp.section_name || sp.section,
    mesh: sp.visual || '',
    category: 'spawn_clone'
  };
};

function openSelectedSpawnInOgfViewer() {
  const vis = document.getElementById('inspVisual').value;
  if (!vis) return;
  if (typeof window.studioStore?.select === 'function') {
    window.studioStore.select([vis], { active: vis, mode: 'translate', kind: 'asset' });
  }
  switchTab('ogf');
  window.loadOgfModel?.(vis, currentLevel);
}

let autoSaveTimer = null;

function updateUndoRedoButtons() {
  window.syncStudioHistoryButtons?.();
}

function applySpawnSnapshot(snap) {
  currentSpawns = JSON.parse(snap).map((sp, i) => normalizeSpawnObject(sp, i));
  if (transformControl) transformControl.detach();
  document.getElementById('spawnCountBadge').textContent = currentSpawns.length;
  rebuildSpawnMarkers();
  refreshSpawn3DOgfSceneAfterHistory();
  filterSpawns();
  if (currentSpawns.length > 0) {
    selectedSpawnIndex = Math.min(Math.max(0, selectedSpawnIndex), currentSpawns.length - 1);
    syncSpawn3DAndMarkerPositions(selectedSpawnIndex);
    selectSpawn(selectedSpawnIndex, false);
  } else {
    selectedSpawnIndex = -1;
  }
  triggerAutoSaveSpawns();
}

// Records the pre-edit state in the ONE studio history. Dispatches by
// what is actually selected: a placed object records via its backend
// commit (coalesced there); static level visuals are inspect-only;
// otherwise the spawn list is snapshotted.
function pushUndoSnapshot(label = 'Spawn edit') {
  if (!window.studioHistory) return;
  if (window.selectedStudioObjectId) return;
  if (window._selectedStaticVisual?.proxyGroup) return;
  window.studioHistory.recordSnapshot({
    kind: 'spawn',
    label,
    before: JSON.stringify(currentSpawns),
    capture: () => JSON.stringify(currentSpawns),
    restore: applySpawnSnapshot,
  });
}

function refreshSpawn3DOgfSceneAfterHistory() {
  if (!spawnOgfGroup) return;
  const toRemove = [];
  spawnOgfGroup.children.forEach(c => {
    const idx = c.userData.spawnIndex;
    const sp = currentSpawns[idx];
    if (!sp || sp.visual !== c.userData.visual) {
      toRemove.push(c);
    } else {
      c.position.set(sp.position[0], sp.position[1], sp.position[2]);
      c.rotation.set(sp.rotation[0], sp.rotation[1], sp.rotation[2], 'YXZ');
    }
  });
  toRemove.forEach(c => { spawnOgfGroup.remove(c); disposeStudioObject3D(c); });
}

// Map-tab buttons undo/redo the unified history (last action overall),
// exactly like Ctrl+Z/Y and the quest/top-bar buttons.
function undoSpawnEdit() {
  return window.triggerStudioUndo?.();
}

function redoSpawnEdit() {
  return window.triggerStudioRedo?.();
}

function triggerAutoSaveSpawns() {
  if (!document.getElementById('chkAutoSave')?.checked) return;
  if (levelLoading || loadedLevelName !== currentLevel) return;
  // An Level + Snapshot binden: ein spaeterer Levelwechsel darf diesen
  // Snapshot nie unter dem neuen Level speichern.
  const boundLevel = currentLevel;
  const boundSnapshot = JSON.stringify(currentSpawns);
  if (autoSaveTimer) clearTimeout(autoSaveTimer);
  document.getElementById('saveSpawnStatus').textContent = '⏳ Live Auto-Save...';
  autoSaveTimer = setTimeout(() => {
    saveCurrentSpawns(true, boundLevel, boundSnapshot);
  }, 450);
}

function updateSelectedSpawnField() {
  if (window.selectedStudioObjectId && typeof window.updateStudioObjectFromInspector === 'function') {
    window.updateStudioObjectFromInspector();
    return;
  }
  if (window._selectedStaticVisual?.proxyGroup) return;
  if (selectedSpawnIndex < 0 || !currentSpawns[selectedSpawnIndex]) return;
  const sp = currentSpawns[selectedSpawnIndex];
  const ename = document.getElementById('inspName').value || `spawn_${sp.idx ?? selectedSpawnIndex}`;
  const sname = document.getElementById('inspSection').value || 'stalker';
  sp.entity_name = sp.name = ename;
  sp.section_name = sp.section = sname;
  sp.position = [
    parseFloat(document.getElementById('inspPosX').value) || 0,
    parseFloat(document.getElementById('inspPosY').value) || 0,
    parseFloat(document.getElementById('inspPosZ').value) || 0
  ];
  // Inspektor zeigt Grad, Backend/Spawn-Format bleibt Radiant.
  sp.rotation = sp.angle = [
    (parseFloat(document.getElementById('inspRotX').value) || 0) * DEG2RAD,
    (parseFloat(document.getElementById('inspRotY').value) || 0) * DEG2RAD,
    (parseFloat(document.getElementById('inspRotZ').value) || 0) * DEG2RAD
  ];
  normalizeSpawnObject(sp, selectedSpawnIndex);
  // Live-update 3D marker, 3D OGF model, and TransformControl gizmo without rebuilding scene!
  if (spawnGroup) {
    spawnGroup.children.forEach(m => {
      if (m.userData.spawnIndex === selectedSpawnIndex) {
        m.position.set(sp.position[0], sp.position[1] + 1.2, sp.position[2]);
      }
    });
  }
  if (spawnOgfGroup) {
    spawnOgfGroup.children.forEach(c => {
      if (c.userData.spawnIndex === selectedSpawnIndex) {
        c.position.set(sp.position[0], sp.position[1], sp.position[2]);
        c.rotation.set(sp.rotation[0], sp.rotation[1], sp.rotation[2], 'YXZ');
      }
    });
  }
  if (selectionRingMesh && selectionRingMesh.visible) {
    selectionRingMesh.position.set(sp.position[0], sp.position[1] + 0.15, sp.position[2]);
  }
  filterSpawns();
  triggerAutoSaveSpawns();
}

function duplicateSelectedSpawn() {
  if (window.selectedStudioObjectId && Array.isArray(window.placedStudioObjects) && typeof window.placeStudio3DObject === 'function') {
    const origObj = window.placedStudioObjects.find(o => o.id === window.selectedStudioObjectId);
    if (origObj) {
      window.placeStudio3DObject({
        x: Number((origObj.x + 1.5).toFixed(2)),
        y: Number(origObj.y.toFixed(2)),
        z: Number((origObj.z + 1.5).toFixed(2)),
        section: origObj.section,
        mesh: origObj.mesh,
        category: origObj.category || 'item',
        rot_y: origObj.rot_y || 0
      });
      return;
    }
  }
  if (selectedSpawnIndex < 0 || !currentSpawns[selectedSpawnIndex]) return;
  pushUndoSnapshot('Duplicate spawn');
  const orig = normalizeSpawnObject(currentSpawns[selectedSpawnIndex], selectedSpawnIndex);
  const copy = JSON.parse(JSON.stringify(orig));
  copy.idx = copy.spawn_id = currentSpawns.length;
  copy.entity_name = copy.name = (orig.entity_name || orig.name || 'spawn') + '_copy_' + copy.idx;
  copy.section_name = copy.section = orig.section_name || orig.section || 'stalker';
  copy.position = [orig.position[0] + 2.0, orig.position[1], orig.position[2] + 2.0];
  copy.rotation = copy.angle = [...(orig.rotation || orig.angle || [0, 0, 0])];
  normalizeSpawnObject(copy, copy.idx);
  currentSpawns.push(copy);
  document.getElementById('spawnCountBadge').textContent = currentSpawns.length;
  filterSpawns();
  selectSpawn(currentSpawns.length - 1, true);
  triggerAutoSaveSpawns();
}

// Inspector empty state for the World tab (M3.2 acceptance bullet #3:
// "Nothing selected: Inspector title 'No selection'; body one sentence.
// Transform fields hidden."). Clears identity/transform fields, hides the
// gizmo ring and shows the empty-state pick card.
function clearInspector() {
  const el = (id) => document.getElementById(id);
  ['inspName', 'inspSection', 'inspVisual'].forEach((id) => { const e = el(id); if (e) e.value = ''; });
  ['inspPosX', 'inspPosY', 'inspPosZ', 'inspRotX', 'inspRotY', 'inspRotZ', 'inspGvid', 'inspLvid'].forEach((id) => { const e = el(id); if (e) e.value = ''; });
  const badge = el('pickTypeBadge');
  if (badge) badge.textContent = 'No selection';
  const coord = el('pickCoordBadge');
  if (coord) coord.textContent = '—';
  const title = el('pickTitle');
  if (title) title.textContent = 'Click an object in the 3D viewport';
  const sub = el('pickSubtitle');
  if (sub) sub.textContent = 'Spawns, 3D models, patrol points, AI NavMesh, or buildings/terrain';
  const deep = el('pickDeepBody');
  if (deep) deep.textContent = 'Nothing selected yet.';
  const status = el('saveSpawnStatus');
  if (status) status.textContent = '';
  const btnDel = el('btnDeleteSpawn');
  if (btnDel) btnDel.disabled = true;
  // M3.2 §5.2: nothing selected → show the "No selection" empty state and
  // hide the transform/edit fields so the Inspector stays uncluttered.
  const editFields = el('inspectorEditFields');
  const emptyState = el('inspectorEmptyState');
  if (editFields) editFields.style.display = 'none';
  if (emptyState) emptyState.style.display = '';
  if (selectionRingMesh) selectionRingMesh.visible = false;
  if (transformControl) transformControl.detach();
}

function deleteSelectedSpawn() {
  if (window.selectedStudioObjectId && typeof window.deleteSelectedStudio3DObject === 'function') {
    window.deleteSelectedStudio3DObject();
    clearInspector();
    return;
  }
  if (selectedSpawnIndex < 0 || !currentSpawns[selectedSpawnIndex]) return;
  pushUndoSnapshot('Delete spawn');
  const delIdx = selectedSpawnIndex;
  if (transformControl) transformControl.detach();
  if (spawnOgfGroup) {
    const toRemove = spawnOgfGroup.children.filter(c => c.userData.spawnIndex === delIdx);
    toRemove.forEach(c => { spawnOgfGroup.remove(c); disposeStudioObject3D(c); });
    spawnOgfGroup.children.forEach(c => {
      if (c.userData.spawnIndex > delIdx) {
        c.userData.spawnIndex -= 1;
        const newIdx = c.userData.spawnIndex;
        c.traverse(m => { m.userData = { ...m.userData, spawnIndex: newIdx }; });
      }
    });
  }
  currentSpawns.splice(delIdx, 1);
  currentSpawns.forEach((sp, i) => {
    sp.idx = sp.spawn_id = i;
    normalizeSpawnObject(sp, i);
  });
  document.getElementById('spawnCountBadge').textContent = currentSpawns.length;
  rebuildSpawnMarkers();
  filterSpawns();
  if (currentSpawns.length > 0) {
    const nextIdx = Math.min(delIdx, currentSpawns.length - 1);
    selectSpawn(nextIdx, false);
  } else {
    selectedSpawnIndex = -1;
    clearInspector();
  }
  triggerAutoSaveSpawns();
}

async function saveCurrentSpawns(isAuto = false, boundLevel = null, boundSnapshot = null) {
  const statusEl = document.getElementById('saveSpawnStatus');
  const levelToSave = boundLevel || currentLevel;
  if (!boundLevel && (levelLoading || loadedLevelName !== currentLevel)) {
    if (statusEl) {
      statusEl.style.color = '#d29a86';
      statusEl.textContent = 'Save blocked: current level is not fully loaded yet.';
    }
    return false;
  }
  let spawnsToSave;
  if (boundSnapshot) {
    try { spawnsToSave = JSON.parse(boundSnapshot); } catch (e) { return false; }
  } else {
    currentSpawns.forEach((sp, i) => normalizeSpawnObject(sp, i));
    spawnsToSave = JSON.parse(JSON.stringify(currentSpawns));
  }
  try {
    const res = await fetch('/api/save_spawns', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ level: levelToSave, spawns: spawnsToSave })
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok || !data.ok) {
      throw new Error(data.error || data.message_en || `HTTP ${res.status}`);
    }
    const cnt = data.count ?? spawnsToSave.length;
    if (statusEl && levelToSave === currentLevel) {
      statusEl.style.color = '';
      statusEl.textContent = `${cnt} Spawns saved for ${levelToSave}!`;
      setTimeout(() => statusEl.textContent = '', 4000);
    }
    return true;
  } catch (err) {
    if (statusEl && levelToSave === currentLevel) {
      statusEl.style.color = '#d29a86';
      statusEl.textContent = `Spawn save failed: ${err.message || err}`;
    }
    return false;
  }
}

const CAT_NAMES = [
  'Terrain & Roads (CFORM)',
  'Buildings, Walls, Roofs & Props (CFORM)',
  'Water Surface (CFORM)',
  'Baum-Geometrie (CFORM)',
  'Busch-Kollisionskapsel (CFORM)',
  'Unsichtbare Level-Grenze / Fake-Wall (CFORM)'
];


window._selectedStaticVisual = null;
window._staticVisualSelectionBox = null;

const STATIC_LEVEL_GEOM_READ_ONLY_NOTICE =
  'Read-only: static level.geom geometry is baked into the level and cannot be moved or saved. Use spawns or placed Studio objects for movable content.';

function applyInspectorTransformFieldsReadOnly(readOnly) {
  const ids = ['inspName', 'inspSection', 'inspPosX', 'inspPosY', 'inspPosZ', 'inspRotX', 'inspRotY', 'inspRotZ'];
  ids.forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.readOnly = readOnly;
  });
}
window.applyInspectorTransformFieldsReadOnly = applyInspectorTransformFieldsReadOnly;

function selectStaticLevelVisualFromHit(hit) {
  if (!hit || !hit.object || hit.faceIndex === undefined) return false;
  const groupsMeta = window._currentLevelGeomGroups;
  const geom = hit.object.geometry;
  if (!Array.isArray(groupsMeta) || !geom || !geom.index) return false;
  const triIdx3 = hit.faceIndex * 3;
  let foundGroup = null;
  let foundDraw = null;
  let drawIdxInGroup = -1;
  for (let gi = 0; gi < groupsMeta.length; gi++) {
    const g = groupsMeta[gi];
    if (triIdx3 >= g.start && triIdx3 < g.start + g.count) {
      foundGroup = { ...g, groupIndex: gi };
      if (Array.isArray(g.draws)) {
        for (let di = 0; di < g.draws.length; di++) {
          const dr = g.draws[di];
          if (triIdx3 >= dr[0] && triIdx3 < dr[0] + dr[1]) {
            foundDraw = dr;
            drawIdxInGroup = di;
            break;
          }
        }
      }
      break;
    }
  }
  if (!foundGroup) return false;

  const dStart = foundDraw ? foundDraw[0] : foundGroup.start;
  const dCount = foundDraw ? foundDraw[1] : foundGroup.count;
  const posAttr = geom.getAttribute('position');
  const normAttr = geom.getAttribute('normal');
  const uvAttr = geom.getAttribute('uv');
  const idxArr = geom.index.array;

  // Extract the exact connected 3D object component starting from the clicked triangle (merging across UV/normal seams via 5cm spatial quantization, capped at 16m radius from hit.point so long fences/roads stay local)
  const numTris = Math.floor(dCount / 3);
  const clickedLocalTri = Math.floor((triIdx3 - dStart) / 3);
  const vKey = (vi) => `${Math.round(posAttr.getX(vi) * 20)},${Math.round(posAttr.getY(vi) * 20)},${Math.round(posAttr.getZ(vi) * 20)}`;

  let selectedTriIndices = [];
  if (numTris > 0 && clickedLocalTri >= 0 && clickedLocalTri < numTris && numTris <= 25000) {
    const vertToTris = new Map();
    for (let t = 0; t < numTris; t++) {
      const base = dStart + t * 3;
      const k0 = vKey(idxArr[base]);
      const k1 = vKey(idxArr[base + 1]);
      const k2 = vKey(idxArr[base + 2]);
      let l0 = vertToTris.get(k0); if (!l0) { l0 = []; vertToTris.set(k0, l0); } l0.push(t);
      let l1 = vertToTris.get(k1); if (!l1) { l1 = []; vertToTris.set(k1, l1); } l1.push(t);
      let l2 = vertToTris.get(k2); if (!l2) { l2 = []; vertToTris.set(k2, l2); } l2.push(t);
    }
    const visited = new Uint8Array(numTris);
    const queue = [clickedLocalTri];
    visited[clickedLocalTri] = 1;
    const hx = hit.point.x, hy = hit.point.y, hz = hit.point.z;
    const maxDistSq = 16.0 * 16.0;
    while (queue.length > 0 && selectedTriIndices.length < 6000) {
      const curr = queue.pop();
      selectedTriIndices.push(curr);
      const base = dStart + curr * 3;
      const keys = [vKey(idxArr[base]), vKey(idxArr[base + 1]), vKey(idxArr[base + 2])];
      for (let ki = 0; ki < 3; ki++) {
        const nbrs = vertToTris.get(keys[ki]);
        if (!nbrs) continue;
        for (let ni = 0; ni < nbrs.length; ni++) {
          const nb = nbrs[ni];
          if (!visited[nb]) {
            const nbVi = idxArr[dStart + nb * 3];
            const dx = posAttr.getX(nbVi) - hx, dy = posAttr.getY(nbVi) - hy, dz = posAttr.getZ(nbVi) - hz;
            if (dx * dx + dy * dy + dz * dz <= maxDistSq) {
              visited[nb] = 1;
              queue.push(nb);
            }
          }
        }
      }
    }
  }

  let minX = Infinity, minY = Infinity, minZ = Infinity;
  let maxX = -Infinity, maxY = -Infinity, maxZ = -Infinity;
  const vertMap = new Map();
  const subPos = [];
  const subNorm = [];
  const subUv = [];
  const subIdx = [];

  const addVertexIndex = (vi) => {
    let localVi = vertMap.get(vi);
    if (localVi === undefined) {
      localVi = subPos.length / 3;
      vertMap.set(vi, localVi);
      const vx = posAttr.getX(vi), vy = posAttr.getY(vi), vz = posAttr.getZ(vi);
      subPos.push(vx, vy, vz);
      if (normAttr) subNorm.push(normAttr.getX(vi), normAttr.getY(vi), normAttr.getZ(vi));
      if (uvAttr) subUv.push(uvAttr.getX(vi), uvAttr.getY(vi));
      if (vx < minX) minX = vx; if (vx > maxX) maxX = vx;
      if (vy < minY) minY = vy; if (vy > maxY) maxY = vy;
      if (vz < minZ) minZ = vz; if (vz > maxZ) maxZ = vz;
    }
    subIdx.push(localVi);
  };

  if (selectedTriIndices.length > 0) {
    for (let ti = 0; ti < selectedTriIndices.length; ti++) {
      const base = dStart + selectedTriIndices[ti] * 3;
      addVertexIndex(idxArr[base]);
      addVertexIndex(idxArr[base + 1]);
      addVertexIndex(idxArr[base + 2]);
    }
  } else {
    for (let i = dStart; i < dStart + dCount; i++) {
      addVertexIndex(idxArr[i]);
    }
  }
  if (!subPos.length) return false;

  const cx = (minX + maxX) * 0.5;
  const cy = (minY + maxY) * 0.5;
  const cz = (minZ + maxZ) * 0.5;
  const sx = Math.max(0.25, maxX - minX);
  const sy = Math.max(0.25, maxY - minY);
  const sz = Math.max(0.25, maxZ - minZ);

  for (let i = 0; i < subPos.length; i += 3) {
    subPos[i] -= cx;
    subPos[i + 1] -= cy;
    subPos[i + 2] -= cz;
  }

  if (window._selectedStaticVisual && window._selectedStaticVisual.proxyGroup) {
    if (transformControl && transformControl.object === window._selectedStaticVisual.proxyGroup) {
      transformControl.detach();
    }
    mapScene.remove(window._selectedStaticVisual.proxyGroup);
    disposeStudioObject3D(window._selectedStaticVisual.proxyGroup);
  }

  // Deselect any active Studio placed object or spawn so only this clicked 3D object is selected
  if (window.selectedStudioObjectId) {
    window.selectedStudioObjectId = null;
    window.selectedStudioObjectIds = [];
    window.renderPlacedList?.();
    if (typeof window.renderPlaced3DObjectsOnMap === 'function') {
      window.renderPlaced3DObjectsOnMap();
    }
  }
  selectedSpawnIndex = -1;

  const boxWire = new THREE.Mesh(
    new THREE.BoxGeometry(sx + 0.08, sy + 0.08, sz + 0.08),
    new THREE.MeshBasicMaterial({ color: 0x7d8a5f, wireframe: true, transparent: true, opacity: 0.9, depthTest: false })
  );
  boxWire.renderOrder = 995;

  const proxyGroup = new THREE.Group();
  proxyGroup.position.set(cx, cy, cz);
  const objName = `level_visual_${(foundGroup.tex || 'obj').split('/').pop()}_${drawIdxInGroup >= 0 ? drawIdxInGroup : foundGroup.groupIndex}`;
  const triCount = Math.round(subIdx.length / 3);
  proxyGroup.userData = {
    isStaticLevelVisual: true,
    name: objName,
    tex: foundGroup.tex || 'unknown',
    dStart,
    dCount,
    triangles: triCount,
    bboxSize: [sx, sy, sz]
  };
  proxyGroup.add(boxWire);
  mapScene.add(proxyGroup);

  window._selectedStaticVisual = {
    proxyGroup,
    name: objName,
    tex: foundGroup.tex || 'unknown',
    dStart,
    dCount,
    triangles: triCount,
    bboxSize: [sx, sy, sz]
  };

  applyInspectorTransformFieldsReadOnly(true);
  document.getElementById('inspName').value = objName;
  document.getElementById('inspSection').value = 'static_level_visual';
  document.getElementById('inspVisual').value = `textures/${foundGroup.tex}.dds`;
  document.getElementById('inspPosX').value = Number(cx.toFixed(2));
  document.getElementById('inspPosY').value = Number(cy.toFixed(2));
  document.getElementById('inspPosZ').value = Number(cz.toFixed(2));
  document.getElementById('inspRotX').value = 0;
  document.getElementById('inspRotY').value = 0;
  document.getElementById('inspRotZ').value = 0;

  const statusEl = document.getElementById('saveSpawnStatus');
  if (statusEl) {
    statusEl.style.color = 'var(--text-muted)';
    statusEl.textContent = STATIC_LEVEL_GEOM_READ_ONLY_NOTICE;
  }
  updateUniversalPickCard(
    'STATIC LEVEL GEOMETRY (read-only)',
    `${cx.toFixed(2)}, ${cy.toFixed(2)}, ${cz.toFixed(2)}`,
    `${objName} [${foundGroup.tex}]`,
    `${STATIC_LEVEL_GEOM_READ_ONLY_NOTICE} Tris: ${triCount}; size ${sx.toFixed(1)} x ${sy.toFixed(1)} x ${sz.toFixed(1)} m; texture ${foundGroup.tex}.dds.`,
    {
      type: 'static_level_visual',
      name: objName,
      texture: foundGroup.tex,
      triangles: triCount,
      center: [Number(cx.toFixed(2)), Number(cy.toFixed(2)), Number(cz.toFixed(2))],
      dimensions_m: [Number(sx.toFixed(2)), Number(sy.toFixed(2)), Number(sz.toFixed(2))]
    }
  );

  if (selectionRingMesh) {
    selectionRingMesh.position.set(cx, minY + 0.08, cz);
    selectionRingMesh.visible = true;
  }
  if (transformControl) transformControl.detach();
  return true;
}

// Paket AC: hover highlight.  clearStudioHover is the single
// exit path (no hit, pointer leave, place/quest-pick mode,
// gizmo drag) so a stale ring/tooltip can never linger.
function clearStudioHover() {
  window.studioHover = null;
  if (hoverRingMesh) hoverRingMesh.visible = false;
  const tip = document.getElementById('hoverTooltip');
  if (tip) tip.style.display = 'none';
  if (mapRenderer) {
    mapRenderer.domElement.style.cursor =
      (editorMode === 'place') ? 'crosshair' : 'default';
  }
}

function onMapPointerMove(e) {
  const tip = document.getElementById('hoverTooltip');
  if (!tip || !mapRenderer) return;
  // While dragging the gizmo the hover would chase the dragged
  // object and fight the transform feedback -- stay quiet.
  if (window._transformDragging || (transformControl && transformControl.axis)) {
    clearStudioHover();
    return;
  }
  const rect = mapRenderer.domElement.getBoundingClientRect();
  mouse.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
  mouse.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
  raycaster.setFromCamera(mouse, mapCamera);

  if ((editorMode === 'place' || (window.quest3DPickState && window.quest3DPickState.active)) && typeof window.updateStudio3DGhostPreview === 'function') {
    clearStudioHover();
    const handled = window.updateStudio3DGhostPreview(e, raycaster, cformMeshes, tip, mapRenderer);
    if (handled) return;
  } else if (typeof window.hideStudio3DGhostPreview === 'function') {
    window.hideStudio3DGhostPreview();
  }

  const interactiveTargets = [];
  if (window.studioPlacementGroup3D && window.studioPlacementGroup3D.visible) interactiveTargets.push(...window.studioPlacementGroup3D.children.filter(c => c.visible));
  if (spawnOgfGroup && spawnOgfGroup.visible) interactiveTargets.push(...spawnOgfGroup.children.filter(c => c.visible));
  if (spawnGroup && spawnGroup.visible) interactiveTargets.push(...spawnGroup.children.filter(c => c.visible));
  // Paket AC: patrol lines were never in the targets, so the
  // patrol tooltip below was dead code.
  if (patrolGroup && patrolGroup.visible) interactiveTargets.push(...patrolGroup.children.filter(c => c.visible));

  // First resolvable hit wins (nearest first): a placed object
  // in front of a spawn shows the placed object, and an
  // unresolvable hit (e.g. a decoration mesh) no longer hides
  // the spawn behind it.  Before Paket AC only hits[0] was
  // checked and placed objects resolved to nothing at all.
  const hits = raycaster.intersectObjects(interactiveTargets, true);
  for (const hit of hits) {
    let obj = hit.object;
    while (obj && obj.userData?.studioObjectId === undefined
        && obj.userData?.spawnIndex === undefined
        && obj.userData?.patrolIndex === undefined) {
      obj = obj.parent;
    }
    if (!obj) continue;
    const showTip = (html) => {
      mapRenderer.domElement.style.cursor = 'pointer';
      tip.style.display = 'block';
      tip.style.left = (e.clientX + 14) + 'px';
      tip.style.top = (e.clientY + 14) + 'px';
      tip.innerHTML = html;
    };
    if (obj.userData?.studioObjectId !== undefined) {
      const placed = (window.placedStudioObjects || [])
        .find(o => o.id === obj.userData.studioObjectId)
        || obj.userData.placedObject;
      if (!placed) continue;
      const isPrimary = placed.id === window.selectedStudioObjectId;
      const inMulti = !isPrimary
        && (window.selectedStudioObjectIds || []).includes(placed.id);
      window.studioHover = { kind: 'placed', id: placed.id };
      if (hoverRingMesh) {
        hoverRingMesh.position.set(placed.x || 0,
          (placed.y || 0) + 0.06, placed.z || 0);
        // The primary already carries the green selection ring.
        hoverRingMesh.visible = !isPrimary;
      }
      showTip(`<strong style="color:#d6a055;">${escapeHtml(placed.name || placed.id)}</strong><br/>Section: <code>${escapeHtml(placed.section || '')}</code>`
        + (placed.group ? `<br/>Group: ${escapeHtml(placed.group)}` : '')
        + `<br/>Pos: ${escapeHtml(placed.x)}, ${escapeHtml(placed.y)}, ${escapeHtml(placed.z)}`
        + (isPrimary ? '<br/>Selected (primary)'
          : inMulti ? '<br/>In multi-selection' : '<br/>Click to select'));
      return;
    }
    if (obj.userData?.spawnIndex !== undefined) {
      const sp = currentSpawns[obj.userData.spawnIndex];
      if (!sp) continue;
      window.studioHover = { kind: 'spawn', index: obj.userData.spawnIndex };
      if (hoverRingMesh && Array.isArray(sp.position)) {
        hoverRingMesh.position.set(sp.position[0] || 0,
          (sp.position[1] || 0) + 0.06, sp.position[2] || 0);
        hoverRingMesh.visible =
          obj.userData.spawnIndex !== selectedSpawnIndex;
      }
      showTip(`<strong style="color:var(--accent);">${escapeHtml(sp.entity_name || sp.name || '(unnamed)')}</strong><br/>Section: <code>${escapeHtml(sp.section_name || sp.section || '')}</code>${sp.visual ? '<br/>3D: <code>' + escapeHtml(sp.visual) + '</code>' : ''}`);
      return;
    }
    if (obj.userData?.patrolIndex !== undefined) {
      window.studioHover = { kind: 'patrol', index: obj.userData.patrolIndex };
      if (hoverRingMesh) hoverRingMesh.visible = false;
      showTip(`<strong style="color:var(--accent-blue);">Patrol Path: ${escapeHtml(obj.userData.patrolName)}</strong><br/>Waypoints: ${escapeHtml(obj.userData.pointCount)}`);
      return;
    }
  }
  clearStudioHover();
}

function onMapPointerUp(e) {
  if (e.button !== 0) return;
  // Never process map click while or immediately after dragging TransformControls gizmo!
  if (window._transformDragging || (transformControl && transformControl.axis) || (performance.now() - (window._lastTransformDragEnd || 0) < 120)) return;
  // Ignore if user dragged camera (> 5px movement)
  const dx = e.clientX - pointerDownPos.x;
  const dy = e.clientY - pointerDownPos.y;
  if (Math.hypot(dx, dy) > 5) return;

  const rect = mapRenderer.domElement.getBoundingClientRect();
  mouse.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
  mouse.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
  raycaster.setFromCamera(mouse, mapCamera);

  // 0. If in Quest Target 3D Pick Mode or "Click-to-Place" mode, raycast terrain/buildings!
  const visibleCform = cformMeshes.filter((m, idx) => m && m.visible && idx <= 2);
  if (window.quest3DPickState && window.quest3DPickState.active) {
    const qhits = raycaster.intersectObjects(visibleCform, false);
    if (qhits.length > 0 && typeof window.completeQuest3DPickAtPoint === 'function') {
      window.completeQuest3DPickAtPoint(qhits[0].point);
      return;
    }
  }
  if (editorMode === 'place') {
    const chits = raycaster.intersectObjects(visibleCform, false);
    if (chits.length > 0) {
      let coords;
      if (window.studioGhostGroup3D && window.studioGhostGroup3D.visible) {
        const gp = window.studioGhostGroup3D.position;
        coords = { x: gp.x, y: gp.y, z: gp.z };
      } else if (typeof window.computePlacementSnapPoint === 'function') {
        coords = window.computePlacementSnapPoint(chits[0].point);
      } else {
        const pt = chits[0].point;
        coords = { x: pt.x, y: pt.y, z: pt.z };
      }
      if (typeof window.placeStudio3DObject === 'function') {
        window.placeStudio3DObject({
          x: coords.x,
          y: coords.y,
          z: coords.z,
          rot_y: window.studioGhostRotY || 0,
          fromMapClick: true,
          stayInPlaceMode: e.shiftKey
        });
        return;
      }
    }
  }

  // 1. Unified 3D Object Selection: Check ONLY visible Studio Placed 3D Objects + visible 3D Spawn OGFs + visible Spawn Markers!
  const pickCandidates = [];
  if (window.studioPlacementGroup3D && window.studioPlacementGroup3D.visible) {
    pickCandidates.push(...window.studioPlacementGroup3D.children.filter(c => c.visible));
  }
  if (spawnOgfGroup && spawnOgfGroup.visible) {
    pickCandidates.push(...spawnOgfGroup.children.filter(c => c.visible));
  }
  if (spawnGroup && spawnGroup.visible) {
    pickCandidates.push(...spawnGroup.children.filter(c => c.visible));
  }

  const objHits = raycaster.intersectObjects(pickCandidates, true);
  if (objHits.length > 0) {
    for (const h of objHits) {
      let cur = h.object;
      while (cur && cur.userData?.studioObjectId === undefined && cur.userData?.spawnIndex === undefined) {
        cur = cur.parent;
      }
      if (cur && cur.userData?.studioObjectId !== undefined) {
        if (highlightTriMesh) highlightTriMesh.visible = false;
        if (e.shiftKey || e.ctrlKey || e.metaKey) {
          window.applyPlacedOutlinerPointerSelect?.(cur.userData.studioObjectId, e);
        } else if (typeof window.selectStudioPlaced3DObject === 'function') {
          window.selectStudioPlaced3DObject(cur.userData.studioObjectId, false);
        }
        return;
      }
      if (cur && cur.userData?.spawnIndex !== undefined) {
        if (highlightTriMesh) highlightTriMesh.visible = false;
        selectSpawn(cur.userData.spawnIndex, false);
        return;
      }
    }
  }

  // 2. Check Static 3D Level Objects (Houses, Fences, Props, Barrels, Vehicles in cformMeshes[1]) on normal LMB click!
  if (cformMeshes[1] && cformMeshes[1].visible && !e.altKey) {
    const bldgHits = raycaster.intersectObject(cformMeshes[1], false);
    if (bldgHits.length > 0) {
      if (highlightTriMesh) highlightTriMesh.visible = false;
      if (selectStaticLevelVisualFromHit(bldgHits[0])) {
        return;
      }
    }
  }

  // 4. Check raw CFORM Collision Triangles ONLY on explicit Alt+Click
  if (!e.altKey) {
    if (highlightTriMesh) highlightTriMesh.visible = false;
    return;
  }
  if (visibleCform.length > 0) {
    const cHits = raycaster.intersectObjects(visibleCform, false);
    if (cHits.length > 0) {
      const hit = cHits[0];
      const cat = hit.object.userData.cformCategory ?? 0;
      const faceIdx = hit.faceIndex;
      const pt = hit.point;

      // Highlight the exact clicked 3D triangle!
      if (highlightTriMesh && hit.face) {
        const posAttr = hit.object.geometry.getAttribute('position');
        const a = hit.face.a, b = hit.face.b, c = hit.face.c;
        const hlPos = highlightTriMesh.geometry.getAttribute('position');
        hlPos.setXYZ(0, posAttr.getX(a), posAttr.getY(a), posAttr.getZ(a));
        hlPos.setXYZ(1, posAttr.getX(b), posAttr.getY(b), posAttr.getZ(b));
        hlPos.setXYZ(2, posAttr.getX(c), posAttr.getY(c), posAttr.getZ(c));
        hlPos.needsUpdate = true;
        highlightTriMesh.visible = true;
      }
      if (selectionRingMesh) {
        selectionRingMesh.position.set(pt.x, pt.y + 0.12, pt.z);
        selectionRingMesh.visible = true;
      }

      const matId = (cformTriMats[cat] && faceIdx !== undefined) ? cformTriMats[cat][faceIdx] : 0;
      const sectorId = (cformTriSectors[cat] && faceIdx !== undefined) ? cformTriSectors[cat][faceIdx] : 0;
      const matInfo = (overviewData?.materials && overviewData.materials[String(matId)]) || {
        id: matId,
        name: `material_${matId}`,
        flags: '—',
        friction: '—',
        damping: '—'
      };

      updateUniversalPickCard(
        `LEVEL GEOMETRY (${CAT_NAMES[cat] || 'CFORM'})`,
        `${pt.x.toFixed(2)}, ${pt.y.toFixed(2)}, ${pt.z.toFixed(2)}`,
        `Material: ${matInfo.name} (ID ${matId})`,
        `Sector #${sectorId} · Triangle #${faceIdx} · Friction: ${matInfo.friction}`,
        {
          category_layer: CAT_NAMES[cat],
          cform_triangle_index: faceIdx,
          hit_world_position: [Number(pt.x.toFixed(3)), Number(pt.y.toFixed(3)), Number(pt.z.toFixed(3))],
          face_normal: hit.face ? [Number(hit.face.normal.x.toFixed(3)), Number(hit.face.normal.y.toFixed(3)), Number(hit.face.normal.z.toFixed(3))] : null,
          sector_id: sectorId,
          gamemtl: matInfo
        }
      );
    }
  }
}

// Paket AG: plain (no-texture) mode + gizmo space.  Plain mode
// stashes each textured material's map/colour/vertexColors and
// restores exactly that on switch-off; materials without a map
// (markers, rings, cages, already-plain fallbacks) are never
// touched, so selection colours cannot be flattened by accident.
// Late-arriving materials (atlas pages, terrain splat, spawn /
// placed OGFs) re-run toggleMapLayers() after they are added, so
// they join the current mode instead of popping in textured.
const _plainMaterialStash = new WeakMap();
function applyPlainToMaterial(mat, plain, plainColor) {
  if (!mat) return;
  if (plain) {
    if (mat.map && !_plainMaterialStash.has(mat)) {
      _plainMaterialStash.set(mat, {
        map: mat.map,
        color: mat.color ? mat.color.getHex() : null,
        vertexColors: Boolean(mat.vertexColors),
      });
      mat.map = null;
      // Textured materials are tinted white; plain white would
      // blow out, so fall back to the same grey the untextured
      // fallbacks use.  Non-white tints stay as they are.
      if (mat.color) mat.color.setHex(plainColor || 0x9a9a92);
      mat.vertexColors = false;
      mat.needsUpdate = true;
    }
  } else {
    const stash = _plainMaterialStash.get(mat);
    if (stash) {
      mat.map = stash.map;
      if (mat.color && stash.color !== null) mat.color.setHex(stash.color);
      mat.vertexColors = stash.vertexColors;
      _plainMaterialStash.delete(mat);
      mat.needsUpdate = true;
    }
  }
}
window.studioPlainTexturesActive = function () {
  return Boolean(document.getElementById('chkPlainTextures')?.checked);
};

// Gizmo axes: world (map) vs local (object facing).  Anything
// that is not exactly 'local' means world, so a corrupt stored
// value can never wedge the gizmo.  Scale stays local in
// TransformControls itself; the select title says so.
function applyGizmoSpace(value) {
  const space = value === 'local' ? 'local' : 'world';
  const sel = document.getElementById('gizmoSpaceSelect');
  if (sel) sel.value = space;
  if (typeof transformControl !== 'undefined' && transformControl) {
    if (typeof transformControl.setSpace === 'function') transformControl.setSpace(space);
    else transformControl.space = space;
  }
  window.studioStorageSet('anomaly_studio_gizmo_space', space);
  return space;
}
window.applyGizmoSpace = applyGizmoSpace;

function toggleMapLayers() {
  const layerIds = ['chkTerrain', 'chkBuildings', 'chkWater', 'chkTrees', 'chkBushes', 'chkBorders'];
  const wire = document.getElementById('chkWireframe').checked;
  const plain = window.studioPlainTexturesActive();
  // Plain is a real view mode: one neutral colour per category
  // (terrain olive-grey, buildings warm grey, water petrol,
  // trees/bushes olive, fake-walls amber-grey), never the neon
  // CFORM vertex colours.
  const plainCategoryColors = [0x454a3a, 0x6f6a5c, 0x174b50, 0x39402c, 0x424834, 0x5f533a];
  const applyViewMode = (mat, category) => {
    if (!mat) return;
    mat.wireframe = wire;
    applyPlainToMaterial(mat, plain, plainCategoryColors[category] || 0x55554e);
  };
  // Terrain shader material has no map to stash: swap materials.
  const terrainMesh = cformMeshes[0];
  if (terrainMesh && terrainMesh.userData.texturedMaterial) {
    if (plain) {
      if (!terrainMesh.userData.plainMaterial) {
        terrainMesh.userData.plainMaterial = new THREE.MeshLambertMaterial({
          color: plainCategoryColors[0], side: THREE.DoubleSide,
          polygonOffset: true, polygonOffsetFactor: 2, polygonOffsetUnits: 2,
        });
      }
      terrainMesh.material = terrainMesh.userData.plainMaterial;
    } else {
      terrainMesh.material = terrainMesh.userData.texturedMaterial;
    }
  }
  for (let i = 0; i < 6; i++) {
    if (cformMeshes[i]) {
      cformMeshes[i].visible = document.getElementById(layerIds[i]).checked;
      if (Array.isArray(cformMeshes[i].material)) cformMeshes[i].material.forEach(m => applyViewMode(m, i)); else applyViewMode(cformMeshes[i].material, i);
    }
  }
  // Terrain in plain mode shows its vertex colours again (the
  // splat map replaced them); restoring puts vertexColors back
  // to exactly what the stash recorded.
  // (Plain terrain colour comes from applyPlainToMaterial /
  // the shader-material swap above; vertex colours stay off.)
  // Wireframe/plain nicht nur CFORM: auch Spawn-OGFs und
  // platzierte Objekte.
  const applyToRoot = (root) => root?.traverse?.(m => {
    if (m.isMesh && m.material) {
      (Array.isArray(m.material) ? m.material : [m.material]).forEach(applyViewMode);
    }
  });
  applyToRoot(spawnOgfGroup);
  applyToRoot(window.studioPlacementGroup3D);
  if (aiPoints) aiPoints.visible = document.getElementById('chkAI').checked;
  if (spawnGroup) spawnGroup.visible = document.getElementById('chkSpawns').checked;
  if (spawnOgfGroup) spawnOgfGroup.visible = document.getElementById('chkSpawnModels').checked;
  if (patrolGroup) patrolGroup.visible = document.getElementById('chkPatrols').checked;
}
window.toggleMapLayers = toggleMapLayers;

function resetCamera() {
  const c = levelBoundsCenter || [0, 0, 0];
  mapControls.target.set(c[0], c[1], c[2]);
  mapCamera.position.set(c[0], c[1] + 160, c[2] + 240);
  mapControls.update();
}

// M3.2 §4.1 — World toolbar popover toggle (View / Snap / Camera bookmarks).
// Only one popover is open at a time; clicking outside any .tgroup closes them.
window.toggleStudioMenu = function (menuId) {
  const menu = document.getElementById(menuId);
  if (!menu) return;
  const alreadyOpen = menu.style.display === 'grid' || menu.style.display === 'block';
  document.querySelectorAll('.studio-popover').forEach((m) => {
    m.style.display = 'none';
  });
  const btn = document.querySelector(`[onclick*="${menuId}"]`);
  if (btn) btn.setAttribute('aria-expanded', String(!alreadyOpen));
  if (!alreadyOpen) menu.style.display = 'grid';
};
window.addEventListener('click', (e) => {
  if (!e.target.closest('.tgroup')) {
    document.querySelectorAll('.studio-popover').forEach((m) => {
      m.style.display = 'none';
    });
    document.querySelectorAll('[aria-expanded="true"]').forEach((b) => {
      b.setAttribute('aria-expanded', 'false');
    });
  }
});

// Frame the current selection (Focus, Shortcut F). Falls back to the level
// overview (Home) when nothing is selected.
window.focusStudioSelection = function () {
  const id = window.selectedStudioObjectId;
  if (id && typeof window.selectStudioPlaced3DObject === 'function') {
    window.selectStudioPlaced3DObject(id, true, { keepMulti: true });
    return;
  }
  if (window.selectedSpawnIndex >= 0 && typeof window.selectSpawn === 'function') {
    window.selectSpawn(window.selectedSpawnIndex, true);
    return;
  }
  resetCamera();
};

// --- Camera bookmarks popover (Camera group) -------------------------------
function cameraBookmarksInstance() {
  return window.studioCameraBookmarks || window.createStudioCameraBookmarks?.();
}

function escapeHtmlText(value) {
  if (value === null || value === undefined) return '';
  return String(value)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

window.refreshCameraBookmarksMenu = function () {
  const cb = cameraBookmarksInstance();
  const status = document.getElementById('cameraBookmarksStatus');
  const list = document.getElementById('cameraBookmarksList');
  if (!cb) {
    if (status) status.textContent = 'Camera bookmarks are managed in the 3D Pro toolbar (right pane).';
    if (list) list.innerHTML = '';
    return;
  }
  const marks = cb.getBookmarks() || [];
  if (status) status.textContent = `${marks.length} bookmark${marks.length !== 1 ? 's' : ''} (stored in this browser).`;
  if (!list) return;
  list.innerHTML = '';
  if (marks.length === 0) {
    list.innerHTML = '<div style="font-size:11px;color:var(--text-muted);">No bookmarks yet — save a view below.</div>';
    return;
  }
  marks.forEach((b, i) => {
    const row = document.createElement('div');
    row.style.cssText = 'display:flex;gap:6px;align-items:center;';
    row.innerHTML = `<span style="flex:1;font-size:11px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escapeHtmlText(b.name)}</span>`;
    const applyBtn = document.createElement('button');
    applyBtn.className = 'btn';
    applyBtn.style.cssText = 'padding:2px 7px;font-size:11px;';
    applyBtn.textContent = 'Apply';
    applyBtn.onclick = () => { cb.applyByIndex(i); window.refreshCameraBookmarksMenu(); };
    const delBtn = document.createElement('button');
    delBtn.className = 'btn';
    delBtn.style.cssText = 'padding:2px 7px;font-size:11px;border-color:#b96a55;color:#d29a86;';
    delBtn.textContent = 'Del';
    delBtn.onclick = () => { cb.deleteByIndex(i); window.refreshCameraBookmarksMenu(); };
    row.appendChild(applyBtn);
    row.appendChild(delBtn);
    list.appendChild(row);
  });
};

window.saveCameraBookmark = function () {
  const cb = cameraBookmarksInstance();
  if (!cb) return;
  const input = document.getElementById('cameraBookmarkName');
  const name = input ? input.value : '';
  if (cb.save(name)) {
    if (input) input.value = '';
    window.refreshCameraBookmarksMenu();
  }
};

// --- 3D Ruler (More group) --------------------------------------------------
// Lazily builds the ruler tool (state lives in ruler_tool.js) the first time
// the Ruler button is clicked, since pro_toolbar.js skips its own injection
// once btn3DRuler is declared in index.html.
window.toggleStudioRuler = function () {
  let tool = window.studioRulerTool;
  if (!tool) {
    tool = window.createStudioRulerTool?.({
      getCamera: () => mapCamera,
      getScene: () => mapScene,
      distTextId: 'rulerDistText',
      btnId: 'btn3DRuler',
      onPointOne: () => {},
      onDistanceMeters: () => {},
      onClear: () => {},
    });
    if (tool) window.studioRulerTool = tool;
  }
  if (tool) {
    tool.toggle();
    const canvas = document.getElementById('mapCanvas');
    if (canvas && !canvas.__studioRulerClickWired) {
      canvas.__studioRulerClickWired = true;
      canvas.addEventListener('click', (ev) => tool.handleCanvasClick(ev));
    }
  }
};

// Open the bookmarks menu already filled in (lazy, so the bookmark module is ready).
const _origToggleBookmarks = null;
window.addEventListener('DOMContentLoaded', () => {
  const btn = document.getElementById('btnCameraBookmarks');
  if (btn) {
    const orig = btn.onclick;
    btn.onclick = (e) => {
      if (typeof orig === 'function') orig.call(btn, e);
      window.refreshCameraBookmarksMenu();
    };
  }
});
export function createStub() { return {}; }
if (typeof window !== "undefined") {
  window.updateSpawnSaveButtonState = updateSpawnSaveButtonState;
  window.disposeStudioObject3D = disposeStudioObject3D;
  window.getThreeTexture = getThreeTexture;
  window.switchTab = switchTab;
  window.initApp = initApp;
  window.renderAddonsPanel = renderAddonsPanel;
  window.onAddonFilterChange = onAddonFilterChange;
  window.renderLevelList = renderLevelList;
  window.filterLevels = filterLevels;
  window.initMap3D = initMap3D;
  window.cancelLevelLoad = cancelLevelLoad;
  window.loadLevel3D = loadLevel3D;
  window.describeLevelPartialLoad = describeLevelPartialLoad;
  window.loadLevel3DInner = loadLevel3DInner;
  window.fetchOgfCached = fetchOgfCached;
  window.createThreeObjectFromOgfData = createThreeObjectFromOgfData;
  window.spawnSingle3DOgfInMap = spawnSingle3DOgfInMap;
  window.loadSpawn3DModelsBatch = loadSpawn3DModelsBatch;
  window.onToggleSpawnModels = onToggleSpawnModels;
  window.normalizeSpawnObject = normalizeSpawnObject;
  window.applyGridSnap = applyGridSnap;
  window.isInvisibleLogicSpawn = isInvisibleLogicSpawn;
  window.getSpawnMarkerBaseColor = getSpawnMarkerBaseColor;
  window.spawnMarkerMaterial = spawnMarkerMaterial;
  window.loadedSpawnOgfIndexSet = loadedSpawnOgfIndexSet;
  window.updateSpawnMarkerHighlight = updateSpawnMarkerHighlight;
  window.rebuildSpawnMarkers = rebuildSpawnMarkers;
  window.spawnCategory = spawnCategory;
  window.spawnItemElement = spawnItemElement;
  window.renderSpawnList = renderSpawnList;
  window.filterSpawns = filterSpawns;
  window.syncSpawn3DAndMarkerPositions = syncSpawn3DAndMarkerPositions;
  window.applySdkAxisLock = applySdkAxisLock;
  window.alignSpawnRotationToNormal = alignSpawnRotationToNormal;
  window.applyGizmoScaleAxisPolicy = applyGizmoScaleAxisPolicy;
  window.reattachActiveObjectToGizmo = reattachActiveObjectToGizmo;
  window.setGizmoMode = setGizmoMode;
  window.raycastGroundAt = raycastGroundAt;
  window.alignThreeObjectToNormal = alignThreeObjectToNormal;
  window.fetchAiNodeSnap = fetchAiNodeSnap;
  window.snapSelectedSpawnToGround = snapSelectedSpawnToGround;
  window.updateUniversalPickCard = updateUniversalPickCard;
  window.selectSpawn = selectSpawn;
  window.openSelectedSpawnInOgfViewer = openSelectedSpawnInOgfViewer;
  window.updateUndoRedoButtons = updateUndoRedoButtons;
  window.applySpawnSnapshot = applySpawnSnapshot;
  window.pushUndoSnapshot = pushUndoSnapshot;
  window.refreshSpawn3DOgfSceneAfterHistory = refreshSpawn3DOgfSceneAfterHistory;
  window.undoSpawnEdit = undoSpawnEdit;
  window.redoSpawnEdit = redoSpawnEdit;
  window.triggerAutoSaveSpawns = triggerAutoSaveSpawns;
  window.updateSelectedSpawnField = updateSelectedSpawnField;
  window.duplicateSelectedSpawn = duplicateSelectedSpawn;
  window.deleteSelectedSpawn = deleteSelectedSpawn;
  window.saveCurrentSpawns = saveCurrentSpawns;
  window.applyInspectorTransformFieldsReadOnly = applyInspectorTransformFieldsReadOnly;
  window.selectStaticLevelVisualFromHit = selectStaticLevelVisualFromHit;
  window.clearStudioHover = clearStudioHover;
  window.onMapPointerMove = onMapPointerMove;
  window.onMapPointerUp = onMapPointerUp;
  window.applyPlainToMaterial = applyPlainToMaterial;
  window.applyGizmoSpace = applyGizmoSpace;
  window.toggleMapLayers = toggleMapLayers;
  window.resetCamera = resetCamera;
}
