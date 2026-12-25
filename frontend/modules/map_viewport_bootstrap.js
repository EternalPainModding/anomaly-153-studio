/** frontend/modules/map_viewport_bootstrap.js  (M2.3: map_viewport.js thin shell)
 *
 * App bootstrap for the World (map) tab.
 * Extracted verbatim (behaviour-wise) from frontend/modules/map_viewport.js
 * initApp (lines 622-803). Calls initMap3D (from ./map_viewport_init.js) and
 * then runs the overview load, level restore and default model/LTX loading.
 *
 * The Three.js scene objects (`mapRenderer`, `mapCamera`, `mapControls`,
 * `mapScene`, `raycaster`, `studioStaticLevelVisual`) are exposed on `window`
 * by initMap3D, so this module reads them from there exactly as the original
 * module-scope locals did.
 */
"use strict";

import { initMap3D } from "./map_viewport_init.js";
import {
  setOverviewData, setAllLevels, getAllLevels, getOverviewData, escapeHtml, getCformMeshes,
} from "./map_viewport_state.js";
import {
  renderLevelList, renderAddonsPanel, renderMapViewportEmptyState, clearMapViewportEmptyState,
} from "./map_viewport_ui.js";
import { toggleMapLayers } from "./map_viewport_view.js";
import { loadLevel3D } from "./map_viewport_level.js";

// ---------------------------------------------------------------------------
// initApp — app bootstrap (unchanged behaviour)
// ---------------------------------------------------------------------------
export async function initApp() {
  setLanguage(currentLang);
  try {
    initMap3D();
  } catch (e) {
    console.error('WebGL / 3D viewport init failed:', e);
    const mapCanvas = document.getElementById('mapCanvas');
    if (mapCanvas) {
      mapCanvas.innerHTML = `
        <div class="stat-card" style="margin:12px;padding:14px;border:1px solid var(--border);border-radius:6px;background:#292d30;">
          <div style="font-weight:700;margin-bottom:6px;color:var(--accent);">3D map viewport unavailable</div>
          <div style="color:var(--text-muted);font-size:12px;line-height:1.55;">
            WebGL initialization failed (${escapeHtml(String((e && e.message) || e))}).
            Level lists, OGF/LTX editors, quest graph, and export still load — fix GPU drivers or reload to retry the 3D view.
          </div>
        </div>`;
    }
    window.showStudioToast?.(
      `3D map viewport could not start (WebGL): ${(e && e.message) || e}. Other tabs still work.`,
      true);
  }
  window.initOgf3D?.();

  let overviewError = '';
  try {
    const res = await fetch('/api/overview');
    const data = await res.json().catch(() => null);
    if (!res.ok || !data || data.ok === false
        || !Array.isArray(data.levels)) {
      throw new Error((data && data.error) || `HTTP ${res.status}`);
    }
    setOverviewData(data);
    setAllLevels(data.levels);
    renderLevelList(getAllLevels());
    renderAddonsPanel(data.addons || []);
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
  const levelKeyOf = (l) => (l && l.addon && l.addon !== 'anomaly153') ? `${l.addon}:${l.level}` : (l && l.level);
  const availableKeys = (getAllLevels() || [])
    .filter((l) => l && l.available !== false)
    .map(levelKeyOf).filter(Boolean);
  const initLvl = spInit.get('level')
    || (availableKeys.includes('l01_escape') ? 'l01_escape' : availableKeys[0] || null);
  if (initLvl) {
    await loadLevel3D(initLvl);
  } else {
    const meta = document.getElementById('infoLevelMeta');
    const vfsMounted = getOverviewData()?.vfs_mounted !== false;
    if (meta) {
      meta.textContent = overviewError
        ? `Level overview failed to load (${overviewError}). Nothing is shown; reload to retry -- do not change paths for this.`
        : (vfsMounted
          ? 'No levels found in the mounted data. Set the Anomaly / addon path in Settings, then pick a level on the left.'
          : 'Anomaly .db0 VFS is not mounted. Open Settings, set the game path, and reload.');
    }
    const badge = document.getElementById('currentLevelBadge');
    if (badge) badge.textContent = 'no level';
    if (!overviewError) {
      renderMapViewportEmptyState(
        vfsMounted ? 'No level selected' : 'Game data not mounted',
        vfsMounted
          ? 'Pick a level from the list on the left once your Anomaly path is configured. Level geometry loads from packed .db0 archives.'
          : 'Packed .db0 archives were not found for this session. Set the S.T.A.L.K.E.R. Anomaly 1.5.3 installation path in Settings, save, then reload Studio. Catalog triangle counts in the level list are reference-only until data is mounted.',
      );
    }
  }
  if (window.mapRenderer && window.mapScene && window.mapCamera) {
    window.mapRenderer.render(window.mapScene, window.mapCamera);
  }
  await new Promise(r => setTimeout(r, 350));
  if (window.mapRenderer && window.mapScene && window.mapCamera) {
    window.mapRenderer.render(window.mapScene, window.mapCamera);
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
          window.mapControls.target.set(-12, 5.5, 295);
          window.mapCamera.position.set(-12, 32, 235);
          window.mapControls.update();
        } else if (camPreset === 'rookie') {
          window.mapControls.target.set(-195.5, -18.5, -135.0);
          window.mapCamera.position.set(-182.0, -9.5, -114.0);
          window.mapControls.update();
        } else if (camPreset === 'tunnel') {
          window.mapControls.target.set(-76.2, -0.2, 159.6);
          window.mapCamera.position.set(-76.2, 1.4, 144.0);
          window.mapControls.update();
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
          window.mapCamera.aspect = mcEarly.clientWidth / mcEarly.clientHeight;
          window.mapCamera.updateProjectionMatrix();
          window.mapRenderer.setSize(mcEarly.clientWidth, mcEarly.clientHeight, false);
        }
        if (window.mapControls) window.mapControls.update();
        if (sp.get('demo_place') === '1' && typeof window.placeStudio3DObject === 'function') {
          try {
            await window.placeStudio3DObject({
              x: -192.5, y: -19.85, z: -132.5,
              section: 'stalker_sim_ecolog',
              mesh: 'actors\\stalker_ecologist\\stalker_ecolog.ogf',
              category: 'npc',
              rot_y: 35
            });
            if (typeof window.snapSelectedSpawnToGround === 'function') window.snapSelectedSpawnToGround();
          } catch (ePlace) { console.error(ePlace); }
          await new Promise(r => setTimeout(r, 750));
        }
        if (sp.get('demo_click_bldg') === '1' && getCformMeshes()[1] && typeof window.studioStaticLevelVisual?.selectStaticLevelVisualFromHit === 'function') {
          try {
            if (camPreset === 'rookie') {
              window.mapControls.target.set(-195.5, -18.5, -135.0);
              window.mapCamera.position.set(-182.0, -9.5, -114.0);
              window.mapControls.update();
            }
            window.raycaster.setFromCamera(new THREE.Vector2(-0.15, 0.1), window.mapCamera);
            const bh = window.raycaster.intersectObject(getCformMeshes()[1], false);
            if (bh.length > 0) window.studioStaticLevelVisual.selectStaticLevelVisualFromHit(bh[0]);
          } catch (eBldg) { console.error(eBldg); }
          await new Promise(r => setTimeout(r, 250));
        }
        const mcSnap = document.getElementById('mapCanvas');
        if (mcSnap && mcSnap.clientWidth > 0 && mcSnap.clientHeight > 0) {
          window.mapCamera.aspect = mcSnap.clientWidth / mcSnap.clientHeight;
          window.mapCamera.updateProjectionMatrix();
          window.mapRenderer.setSize(mcSnap.clientWidth, mcEarly.clientHeight, false);
        }
        if (window.mapControls) window.mapControls.update();
        window.mapRenderer.render(window.mapScene, window.mapCamera);
        const snapUrl = window.mapRenderer.domElement.toDataURL('image/png');
        const snapImg = document.createElement('img');
        snapImg.src = snapUrl;
        snapImg.style.cssText = 'position:absolute;inset:0;width:100%;height:100%;object-fit:fill;pointer-events:none;z-index:2;';
        document.getElementById('mapCanvas').appendChild(snapImg);
        await new Promise(r => { snapImg.onload = r; setTimeout(r, 200); });
      } catch (e) { console.error(e); }
    }
  }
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
  const ltxMatches = await window.searchLtxList?.();
  const defaultLtx = 'weapons/w_ak74.ltx';
  if (ltxMatches && ltxMatches.includes(defaultLtx)) {
    await window.loadLtxFile?.(defaultLtx, { silent: true });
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
