/** frontend/modules/map_viewport_ui.js  (M2.3: map_viewport.js split)
 * World-tab UI panels: tab switching, level/addon lists, place palette,
 * camera bookmarks and the 3D ruler toggle.
 */
"use strict";

import {
  getOverviewData, setOverviewData,
  getAllLevels, setAllLevels,
  getCurrentLevel, getLoadedLevelName, escapeHtml,
} from "./map_viewport_state.js";
import { loadLevel3D } from "./map_viewport_level.js";
import { resetCamera } from "./map_viewport_camera.js";
import { createStudioCameraBookmarks } from "./camera_bookmarks.js";

window.studioPlacePaletteSpec = null;

function levelKeyOf(l) {
  return (l && l.addon && l.addon !== 'anomaly153')
    ? `${l.addon}:${l.level}` : (l && l.level);
}

export function isWorldDataMounted() {
  const overview = getOverviewData();
  if (!overview) return false;
  return overview.vfs_mounted !== false;
}

export function getLoadableLevelKeys() {
  if (!isWorldDataMounted()) return [];
  return (getAllLevels() || [])
    .filter((l) => l && l.available !== false)
    .map(levelKeyOf)
    .filter(Boolean);
}

export function showWorldTabNoLevelEmptyState(overviewError = '') {
  const vfsMounted = isWorldDataMounted();
  const meta = document.getElementById('infoLevelMeta');
  if (meta) {
    meta.textContent = overviewError
      ? `Level overview failed to load (${overviewError}). Nothing is shown; reload to retry -- do not change paths for this.`
      : (vfsMounted
        ? 'No levels found in the mounted data. Set the Anomaly / addon path in Settings, then pick a level on the left.'
        : 'Anomaly .db0 VFS is not mounted. Open Settings, set the game path, and reload.');
  }
  const badge = document.getElementById('currentLevelBadge');
  if (badge) badge.textContent = 'no level';
  const infoName = document.getElementById('infoLevelName');
  if (infoName) infoName.textContent = 'no level';
  if (!overviewError) {
    renderMapViewportEmptyState(
      vfsMounted ? 'No level selected' : 'Game data not mounted',
      vfsMounted
        ? 'Pick a level from the list on the left once your Anomaly path is configured. Level geometry loads from packed .db0 archives.'
        : 'Packed .db0 archives were not found for this session. Set the S.T.A.L.K.E.R. Anomaly 1.5.3 installation path in Settings, save, then reload Studio. Catalog triangle counts in the level list are reference-only until data is mounted.',
    );
  }
  if (typeof window.clearInspector === 'function') window.clearInspector();
}

export function placePalettePick(section, mesh, category) {
  window.studioPlacePaletteSpec = { section: section || "", mesh: mesh || "", category: category || "item" };
  const status = document.getElementById('placePaletteStatus');
  if (status) status.textContent = `(section: ${escapeHtml(section || '-')}) · ${escapeHtml(category || 'item')}`;
  if (typeof window.gizmo?.setGizmoMode === 'function') window.gizmo.setGizmoMode('place');
  if (typeof window.showStudioToast === 'function') {
    window.showStudioToast(`Place palette: ${escapeHtml(category || 'item')} ready — click terrain to place`, true);
  }
}
window.placePalettePick = placePalettePick;

export function togglePlacePalette() {
  const panel = document.getElementById('placePalette');
  if (!panel) return;
  const hidden = panel.style.display === 'none';
  panel.style.display = hidden ? '' : 'none';
}
window.togglePlacePalette = togglePlacePalette;

export function switchTab(tab) {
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
      window.loadOgfModel(
        window.currentOgfPath || 'dynamics/weapons/wpn_ak74/wpn_ak74.ogf', null, { silent: true });
    }
  } else if (tab === 'ltx') {
    if (typeof window.refreshLtxOverrides === 'function') window.refreshLtxOverrides();
  } else if (tab === 'map') {
    if (!window.__level3DLoadedOnce && getOverviewData() && typeof loadLevel3D === 'function') {
      window.__level3DLoadedOnce = true;
      const loadable = getLoadableLevelKeys();
      if (loadable.length) {
        const cur = window.getCurrentLevel?.() || getCurrentLevel();
        const prefer = loadable.includes(cur)
          ? cur
          : (loadable.includes('l01_escape') ? 'l01_escape' : loadable[0]);
        loadLevel3D(prefer);
      } else if (!getLoadedLevelName()) {
        showWorldTabNoLevelEmptyState();
      }
    }
    const mc = document.getElementById('mapCanvas');
    if (mc && window.mapRenderer && window.mapCamera) {
      const mw = mc.clientWidth || 960, mh = mc.clientHeight || 640;
      window.mapCamera.aspect = mw / mh;
      window.mapCamera.updateProjectionMatrix();
      window.mapRenderer.setSize(mw, mh, false);
      window.mapRenderer.domElement.style.cssText = 'width:100%;height:100%;display:block;';
      if (window.mapControls) window.mapControls.update();
      if (window.mapScene) window.mapRenderer.render(window.mapScene, window.mapCamera);
    }
  }
  window.requestAnimationFrame(() => {
    window.dispatchEvent(new Event('resize'));
  });
}
window.switchTab = switchTab;

export function renderAddonsPanel(addons) {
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
        ${a.ready ? 'READY (' + a.levels_count + ' Levels)' : 'NOT MOUNTED — set Anomaly path in Paths & Settings'}
      </span>
    `;
    container.appendChild(row);
  });
}

export function onAddonFilterChange() {
  const val = document.getElementById('addonSelector').value;
  const byAddon = getOverviewData()?.levels_by_addon || {};
  setAllLevels(byAddon.anomaly153 || getOverviewData().levels || []);
  filterLevels();
  const loadable = (getAllLevels() || []).filter((l) => l && l.available !== false);
  if (loadable.length > 0 && isWorldDataMounted()) {
    const first = loadable[0];
    loadLevel3D(levelKeyOf(first));
  } else {
    showWorldTabNoLevelEmptyState();
  }
  const hud = document.getElementById('mapHud');
  if (hud) hud.textContent = `Active Profile: ${val} (${getAllLevels().length} Levels — strictly isolated in addons/)`;
}

const levelListState = { expanded: new Set(['base']) };
export function renderLevelList(levels) {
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
      || group.items.some(l => l.level === getCurrentLevel());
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
      div.className = 'list-item spawn-item' + (l.level === getCurrentLevel() ? ' selected' : '');
      const spCount = getOverviewData()?.spawns_summary?.levels?.[l.level]?.spawns ?? l.spawns_count ?? 0;
      const tris = l.cform ? (l.cform.facecount / 1000).toFixed(0) + 'k tris' : '';
      const aiCnt = l.ai?.vertex_count ? (l.ai.vertex_count / 1000).toFixed(0) + 'k AI' : '0k AI';
      const unavailable = l.available === false;
      const vfsMounted = getOverviewData()?.vfs_mounted !== false;
      const catalogOnly = unavailable || !vfsMounted;
      const statsLine = tris || aiCnt !== '0k AI' ? `${tris}${tris && aiCnt ? ' · ' : ''}${aiCnt}` : '';
      const metaText = catalogOnly
        ? (statsLine ? `catalog ref · ${statsLine}` : 'not in mounted data')
        : (statsLine || 'mounted data stats pending');
      if (unavailable || !vfsMounted) div.style.opacity = '0.55';
      div.title = l.level;
      div.innerHTML = `<div class="spawn-main">
          <div class="spawn-name-row"><strong class="spawn-name">${escapeHtml(l.level)}</strong></div>
          <div class="sub spawn-meta">${escapeHtml(metaText)}</div>
        </div><span class="spawn-index">${unavailable ? '—' : spCount}</span>`;
      const lvlKey = (l.addon && l.addon !== 'anomaly153') ? `${l.addon}:${l.level}` : l.level;
      div.onclick = () => loadLevel3D(lvlKey);
      container.appendChild(div);
    });
  });
}

export function renderMapViewportEmptyState(title, detail) {
  const container = document.getElementById('mapCanvas');
  if (!container) return;
  let overlay = document.getElementById('mapViewportEmptyState');
  if (!overlay) {
    overlay = document.createElement('div');
    overlay.id = 'mapViewportEmptyState';
    overlay.style.cssText =
      'position:absolute;inset:0;display:flex;align-items:center;justify-content:center;'
      + 'padding:28px 36px;pointer-events:none;z-index:6;text-align:center;';
    if (!container.style.position) container.style.position = 'relative';
    container.appendChild(overlay);
  }
  overlay.innerHTML = `<div class="stat-card" style="max-width:520px;margin:0 auto;padding:18px 20px;`
    + `border:1px solid var(--rd-border-soft, #3b4044);border-radius:10px;background:rgba(32,35,38,0.92);">`
    + `<div style="font-weight:700;margin-bottom:8px;color:var(--rd-accent,#c58a3a);">`
    + `${escapeHtml(title)}</div>`
    + `<div style="color:var(--rd-text-2,#bdbcb2);font-size:12px;line-height:1.55;">`
    + `${escapeHtml(detail)}</div></div>`;
  overlay.style.display = 'flex';
}

export function clearMapViewportEmptyState() {
  const overlay = document.getElementById('mapViewportEmptyState');
  if (overlay) overlay.style.display = 'none';
}

export function filterLevels() {
  if (!Array.isArray(getAllLevels()) || getAllLevels().length === 0) return;
  const searchEl = document.getElementById('levelSearch');
  const q = (searchEl ? searchEl.value : '').toLowerCase();
  renderLevelList(getAllLevels().filter(l => (l.level || '').toLowerCase().includes(q)));
}

// --- Camera bookmarks popover (Camera group) ---
export function ensureMapCameraBookmarks() {
  if (window.studioCameraBookmarks) {
    return window.studioCameraBookmarks;
  }
  const factory = (typeof window.createStudioCameraBookmarks === 'function')
    ? window.createStudioCameraBookmarks
    : createStudioCameraBookmarks;
  window.studioCameraBookmarks = factory({
    storage: typeof localStorage !== 'undefined' ? localStorage : undefined,
    getCamera: () => window.mapCamera,
    getControls: () => window.mapControls,
    getElements: () => ({}),
    toast: (msg, isWarn) => window.showStudioToast?.(msg, isWarn),
  });
  window.studioCameraBookmarks.load();
  return window.studioCameraBookmarks;
}

function cameraBookmarksInstance() {
  return ensureMapCameraBookmarks();
}

export function escapeHtmlText(value) {
  if (value === null || value === undefined) return '';
  return String(value)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

export function refreshCameraBookmarksMenu() {
  const cb = cameraBookmarksInstance();
  const status = document.getElementById('cameraBookmarksStatus');
  const list = document.getElementById('cameraBookmarksList');
  if (!cb) {
    if (status) status.textContent = 'Camera bookmarks are unavailable in this session.';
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
}

export function saveCameraBookmark() {
  const cb = cameraBookmarksInstance();
  if (!cb) return;
  const input = document.getElementById('cameraBookmarkName');
  const name = input ? input.value : '';
  if (cb.save(name)) {
    if (input) input.value = '';
    window.refreshCameraBookmarksMenu();
  }
}

// --- 3D Ruler (More group) ---
export function toggleStudioRuler() {
  let tool = window.studioRulerTool;
  if (!tool) {
    tool = window.createStudioRulerTool?.({
      getCamera: () => window.mapCamera,
      getScene: () => window.mapScene,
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
}

// Open the bookmarks menu already filled in (lazy, so the bookmark module is ready).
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

window.renderMapViewportEmptyState = renderMapViewportEmptyState;
window.clearMapViewportEmptyState = clearMapViewportEmptyState;
window.showWorldTabNoLevelEmptyState = showWorldTabNoLevelEmptyState;
window.isWorldDataMounted = isWorldDataMounted;
window.getLoadableLevelKeys = getLoadableLevelKeys;
window.refreshCameraBookmarksMenu = refreshCameraBookmarksMenu;
window.saveCameraBookmark = saveCameraBookmark;
window.toggleStudioRuler = toggleStudioRuler;
