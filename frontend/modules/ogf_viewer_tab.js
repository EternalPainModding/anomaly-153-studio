/**
 * frontend/modules/ogf_viewer_tab.js  (M2.3 slice 26)
 * Tab 2: OGF viewer and grouped path list
 */
"use strict";

import { createVfsLazyTree } from "./vfs_lazy_tree.js";

let ogfScene, ogfCamera, ogfRenderer, ogfControls, ogfGroup = null;
let ogfLazyTree = null;
let ogfGridHelper = null;
let currentOgfPath = 'dynamics/weapons/wpn_ak74/wpn_ak74.ogf';

function escapeHtml(value) {
  if (typeof window !== "undefined" && typeof window.escapeHtml === "function") {
    return window.escapeHtml(value);
  }
  if (value === null || value === undefined) return "";
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function publishOgfViewportGlobals() {
  if (typeof window === "undefined") return;
  window.ogfScene = ogfScene;
  window.ogfCamera = ogfCamera;
  window.ogfRenderer = ogfRenderer;
  window.ogfControls = ogfControls;
  window.ogfGroup = ogfGroup;
  window.currentOgfPath = currentOgfPath;
}

// === TAB 2: 3D OGF VIEWER ===
function initOgf3D() {
  const container = document.getElementById('ogfCanvas');
  ogfScene = new THREE.Scene();
  ogfScene.background = new THREE.Color(0x202326);

  const initOw = Math.max(container.clientWidth || 0, 960);
  const initOh = Math.max(container.clientHeight || 0, 640);
  ogfCamera = new THREE.PerspectiveCamera(50, initOw / initOh, 0.01, 500);
  ogfCamera.position.set(0, 0.8, 2.2);

  ogfRenderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
  ogfRenderer.outputEncoding = THREE.sRGBEncoding;
  ogfRenderer.toneMapping = THREE.ACESFilmicToneMapping;
  ogfRenderer.toneMappingExposure = 1.25;
  ogfRenderer.setSize(initOw, initOh, false);
  ogfRenderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  ogfRenderer.domElement.style.cssText = 'width:100%;height:100%;display:block;';
  container.appendChild(ogfRenderer.domElement);

  ogfControls = new THREE.OrbitControls(ogfCamera, ogfRenderer.domElement);
  ogfControls.enableDamping = true;

  publishOgfViewportGlobals();

  ogfScene.add(new THREE.AmbientLight(0xffffff, 0.85));
  const dl1 = new THREE.DirectionalLight(0xfff0dd, 0.95);
  dl1.position.set(4, 8, 6);
  ogfScene.add(dl1);
  const dl2 = new THREE.DirectionalLight(0x8ab8b8, 0.5);
  dl2.position.set(-5, -3, -4);
  ogfScene.add(dl2);

  ogfGridHelper = new THREE.GridHelper(6, 12, 0x777873, 0x3b4044);
  ogfGridHelper.visible = false;
  ogfScene.add(ogfGridHelper);
}


const pathListState = { expanded: {}, shown: {} };
function renderGroupedPathList(container, matches, searching, onPick, stateKey, rerender) {
  if (rerender) container.innerHTML = '';
  const groups = new Map();
  matches.forEach(rel => {
    const parts = String(rel).split('/');
    const key = parts.length > 1 ? parts[0] : '(root)';
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(rel);
  });
  [...groups.entries()].sort((a, b) => b[1].length - a[1].length).forEach(([key, items]) => {
    const stateId = stateKey + ':' + key;
    const expanded = searching || pathListState.expanded[stateId];
    const head = document.createElement('button');
    head.type = 'button'; head.className = 'spawn-group-head';
    head.setAttribute('aria-expanded', expanded ? 'true' : 'false');
    head.innerHTML = `<span class="spawn-group-caret">${expanded ? '▾' : '▸'}</span>`
      + `<span class="spawn-group-label">${escapeHtml(key)}/</span>`
      + `<span class="spawn-group-count">${items.length}</span>`;
    head.onclick = () => {
      pathListState.expanded[stateId] = !pathListState.expanded[stateId];
      renderGroupedPathList(container, matches, searching, onPick, stateKey, true);
    };
    container.appendChild(head);
    if (!expanded) return;
    const shown = pathListState.shown[stateId] || 100;
    items.slice(0, shown).forEach(rel => {
      const div = document.createElement('div');
      div.className = 'list-item spawn-item';
      div.title = rel;
      const base = String(rel).split('/').pop();
      const dir = String(rel).slice(0, String(rel).length - base.length);
      div.innerHTML = `<div class="spawn-main">
        <div class="spawn-name-row"><strong class="spawn-name">${escapeHtml(base)}</strong></div>
        <div class="sub spawn-meta">${escapeHtml(dir)}</div></div>`;
      div.onclick = () => onPick(rel);
      container.appendChild(div);
    });
    if (items.length > shown) {
      const more = document.createElement('button');
      more.type = 'button'; more.className = 'spawn-show-more';
      more.textContent = `Show more (${shown} of ${items.length})`;
      more.onclick = () => {
        pathListState.shown[stateId] = shown + 100;
        renderGroupedPathList(container, matches, searching, onPick, stateKey, true);
      };
      container.appendChild(more);
    }
  });
}

function ensureOgfLazyTree() {
  const container = document.getElementById('ogfList');
  if (!container) return null;
  if (!ogfLazyTree) {
    ogfLazyTree = createVfsLazyTree({
      apiBrowse: "/api/ogf_browse",
      container,
      onPickFile: (rel) => loadOgfModel(rel),
      emptyHint: 'Base-game models need the Anomaly installation path in Settings.',
    });
  }
  return ogfLazyTree;
}

function renderOgfViewerIdleState(detail, heading) {
  const insp = document.getElementById('ogfInspector');
  if (insp) {
    insp.innerHTML = `<div class="stat-card">
      <div style="font-weight:700;margin-bottom:4px;">${heading || 'No model selected'}</div>
      <div style="color:var(--text-muted);font-size:11px;line-height:1.55;">
        ${detail || 'Browse folders on the left or search by name, then pick a model to preview it here.'}
      </div>
    </div>`;
  }
  const title = document.getElementById('ogfTitle');
  if (title) title.textContent = 'No model loaded';
}

async function searchOgfList() {
  // Latest search wins (kept on the function so the page-level function stays
  // self-contained when extracted for headless tests).
  const token = (searchOgfList._token = (searchOgfList._token || 0) + 1);
  const q = document.getElementById('ogfSearch')?.value || '';
  const container = document.getElementById('ogfList');
  if (!container) return [];
  let data;
  try {
    const res = await fetch(`/api/ogf_list?q=${encodeURIComponent(q)}&limit=250`);
    data = await res.json().catch(() => null);
    if (!res.ok || !data || data.ok === false || !Array.isArray(data.matches)) {
      throw new Error((data && data.error) || `HTTP ${res.status}`);
    }
  } catch (err) {
    if (token !== searchOgfList._token) return [];
    container.innerHTML = '';
    const div = document.createElement('div');
    div.className = 'stat-card';
    div.style.cssText = 'color:#d29a86;font-size:11px;line-height:1.55;';
    div.textContent = `OGF list could not be loaded (${(err && err.message) || err}). `
      + 'Nothing is listed; this is a backend error, not an empty mount. Search again to retry.';
    container.appendChild(div);
    return [];
  }
  // A newer keystroke already started its own search: do not let this older
  // response touch the list (its matches belong to a previous query).
  if (token !== searchOgfList._token) return data.matches;
  const matches = data.matches;
  const tree = ensureOgfLazyTree();
  if (tree) {
    try {
      await tree.load(q.trim());
    } catch (_e) { /* vfs_lazy_tree shows tree error */ }
  }
  if (token !== searchOgfList._token) return matches;
  if (matches.length === 0) {
    const treeHasRows = typeof container.querySelector === 'function'
      && container.querySelector('.spawn-item, .spawn-group-head');
    if (!treeHasRows) {
      container.innerHTML = '';
      const div = document.createElement('div');
      div.className = 'stat-card';
      div.style.cssText = 'color:var(--text-muted);font-size:11px;line-height:1.55;';
      div.textContent = q.trim()
        ? `No OGF models match "${q}" in the mounted data.`
        : 'No OGF models in the mounted data. Base-game models need the '
          + 'Anomaly installation path in Settings; addon-only data only '
          + 'contains that addon\'s models.';
      container.appendChild(div);
    }
  }
  return matches;
}

function reloadCurrentOgf() {
  if (currentOgfPath) loadOgfModel(currentOgfPath);
}

// Build the /api/texture/<rel> URL for a .dds texture (DDS->PNG conversion
// happens server-side via texture_pipeline.load_texture_bytes; the frontend
// just renders the resulting image with an honest fallback on 404/missing).
function ogfTextureUrl(texture, levelName) {
  if (!texture) return "";
  return `/api/texture/${encodeURIComponent(String(texture))}` + (levelName ? `?level=${encodeURIComponent(String(levelName))}` : '');
}

// Header for the texture card. The backend caps the list at 30 entries and
// reports the full count separately; say "showing first N of M" instead of
// pretending the capped list is complete.
function ogfTextureHeader(data) {
  const texList = Array.isArray(data && data.textures) ? data.textures : [];
  const texTotal = data && typeof data.textures_total === 'number'
    ? data.textures_total : texList.length;
  return data && data.textures_truncated
    ? `Textures (.dds) & Shaders (showing first ${texList.length} of ${texTotal})`
    : `Textures (.dds) & Shaders (${texList.length})`;
}

// One texture row: real .dds image swatch (fetched from /api/texture/) with a
// grey-box fallback when the texture is missing / Pillow unavailable / 404,
// plus the texture name and shader. Honest preview — never invents a texture.
function renderOgfTextureRow(t, levelName) {
  const tex = escapeHtml(String(t.texture || ""));
  const shader = escapeHtml(String(t.shader || ""));
  const url = ogfTextureUrl(t.texture, levelName);
  return `
    <div style="display:flex;align-items:center;gap:8px;margin-bottom:4px;">
      <div style="width:52px;height:52px;background:#1a1c1f;border:1px solid #3b3f44;display:flex;align-items:center;justify-content:center;flex-shrink:0;overflow:hidden;">
        <img src="${url}" style="max-width:100%;max-height:100%;display:block;" onerror="window.ogfTextureMissing?.(this)" alt="${tex}" />
      </div>
      <div style="font-size:10px;line-height:1.25;"><code>${tex}</code> <span style="color:var(--accent)">[${shader}]</span></div>
    </div>`;
}

// Honest fallback for a texture image that failed to load (missing .dds,
// Pillow not installed, or 404): replace the broken image with a grey box so
// the inspector stays readable instead of showing broken-image icons.
function ogfTextureMissing(img) {
  try {
    img.onerror = null;
    img.parentElement.innerHTML = '<div style="width:34px;height:34px;border:1px dashed #555;border-radius:2px;background:#24262a;"></div>';
  } catch (e) {
    // no-op: never break the inspector on a bad texture
  }
}
if (typeof window !== "undefined") {
  window.ogfTextureUrl = ogfTextureUrl;
  window.ogfTextureMissing = ogfTextureMissing;
  window.renderOgfTextureRow = renderOgfTextureRow;
}

async function loadOgfModel(rel, levelHint = null, opts = null) {
  const token = (loadOgfModel._token = (loadOgfModel._token || 0) + 1);
  currentOgfPath = rel;
  const titleEl = document.getElementById('ogfTitle');
  if (titleEl) titleEl.textContent = `Loading ${rel}…`;
  const loadingInsp = document.getElementById('ogfInspector');
  if (loadingInsp) {
    loadingInsp.innerHTML = `<div class="stat-card" style="color:var(--text-muted);font-size:11px;">`
      + `Loading <code>${escapeHtml(rel)}</code>…</div>`;
  }
  // Route OGF/asset selection through the shared studioStore contract so the
  // Outliner/viewport/Inspector stay in sync for `kind: asset`.
  if (typeof window.studioStore?.select === 'function') {
    window.studioStore.select([rel], { active: rel, mode: "translate", kind: 'asset' });
  }
  const url = `/api/ogf/${encodeURIComponent(rel)}` + (levelHint ? `?level=${encodeURIComponent(levelHint)}` : '');
  let data = null;
  try {
    const res = await fetch(url);
    data = await res.json().catch(() => null);
    if (!res.ok && data && !data.error) data.error = `HTTP ${res.status}`;
  } catch (e) {
    data = { error: String((e && e.message) || e) };
  }
  // A newer model click/silent load already took over: discard this response
  // so a slower older fetch cannot replace the newer model in the viewport.
  if (token !== loadOgfModel._token) return false;
  if (ogfGroup) {
    ogfScene.remove(ogfGroup);
    window.disposeStudioObject3D?.(ogfGroup);
    ogfGroup = null;
    publishOgfViewportGlobals();
  }
  if (!data || !data.positions || data.positions.length === 0) {
    if (ogfGridHelper) ogfGridHelper.visible = false;
    const errDetail = data && data.error ? ` (${data.error})` : '';
    const idleTitle = opts && opts.silent
      ? 'No model selected'
      : 'Model not available in the mounted data';
    const idleMsg = opts && opts.silent
      ? 'Pick a model from the folder tree on the left when you are ready to preview.'
      : `<code>${escapeHtml(rel)}</code> could not be loaded from the mounted data${escapeHtml(errDetail)}. `
        + 'Pick a model from the list on the left.';
    renderOgfViewerIdleState(idleMsg, idleTitle);
    if (!opts || !opts.silent) {
      window.showStudioToast?.(`OGF could not be loaded: ${rel}`, true);
    }
    return false;
  }

  if (titleEl) titleEl.textContent = rel;
  const useTex = document.getElementById('chkOgfTex').checked;
  const useWire = document.getElementById('chkOgfWire').checked;
  ogfGroup = window.createThreeObjectFromOgfData(
    data, levelHint || window.currentLevel || "l01_escape", useTex, useWire);
  if (ogfGridHelper) ogfGridHelper.visible = true;

  // Center model in OGF viewer
  const box = new THREE.Box3().setFromObject(ogfGroup);
  const center = new THREE.Vector3();
  box.getCenter(center);
  ogfGroup.position.sub(center);
  ogfScene.add(ogfGroup);
  publishOgfViewportGlobals();

  const size = new THREE.Vector3();
  box.getSize(size);
  const r = Math.max(size.length() * 0.5, 0.4);
  const oc = document.getElementById('ogfCanvas');
  if (oc && oc.clientWidth > 0 && oc.clientHeight > 0) {
    ogfCamera.aspect = oc.clientWidth / oc.clientHeight;
    ogfCamera.updateProjectionMatrix();
    ogfRenderer.setSize(oc.clientWidth, oc.clientHeight, false);
  }
  ogfControls.target.set(0, 0, 0);
  ogfCamera.position.set(r * 1.3, r * 0.8, r * 1.9);
  ogfControls.update();
  if (ogfRenderer && ogfScene && ogfCamera) {
    ogfRenderer.render(ogfScene, ogfCamera);
    if (new URLSearchParams(window.location.search).get('qa_snap') === '1') {
      await new Promise(r => setTimeout(r, 450));
      if (oc && oc.clientWidth > 0 && oc.clientHeight > 0) {
        ogfCamera.aspect = oc.clientWidth / oc.clientHeight;
        ogfCamera.updateProjectionMatrix();
        ogfRenderer.setSize(oc.clientWidth, oc.clientHeight, false);
      }
      ogfControls.update();
      ogfRenderer.render(ogfScene, ogfCamera);
      let snapImg = document.getElementById('ogfQaSnapImg');
      if (!snapImg && oc) {
        snapImg = document.createElement('img');
        snapImg.id = 'ogfQaSnapImg';
        snapImg.style.cssText = 'position:absolute;inset:0;width:100%;height:100%;object-fit:fill;pointer-events:none;z-index:2;';
        oc.style.position = 'relative';
        oc.appendChild(snapImg);
      }
      if (snapImg) {
        snapImg.src = ogfRenderer.domElement.toDataURL('image/png');
        await new Promise(r => { snapImg.onload = r; setTimeout(r, 150); });
      }
    }
  }

  const insp = document.getElementById('ogfInspector');
  const texList = Array.isArray(data.textures) ? data.textures : [];
  const texHeader = ogfTextureHeader(data);
  insp.innerHTML = `
    <div class="stat-card">
      <div style="color:var(--text-muted);font-size:11px;">Vertices / Triangles / Submeshes</div>
      <div class="val">${data.vertex_count.toLocaleString('en-US')} Verts · ${data.face_count.toLocaleString('en-US')} Tris · ${(data.children||[]).length} Submeshes</div>
    </div>
    <div class="stat-card" style="max-height:210px;overflow-y:auto;">
      <div style="color:var(--text-muted);font-size:11px;margin-bottom:6px;">${escapeHtml(texHeader)}</div>
      ${texList.map(t => renderOgfTextureRow(t, levelHint)).join('') || '<div>—</div>'}
    </div>
    <div class="stat-card">
      <div style="color:var(--text-muted);font-size:11px;margin-bottom:6px;">Skeleton Bones (${data.bones.length})</div>
      <div style="max-height:240px;overflow-y:auto;">
        ${data.bones.map(b => `<div>• <strong>${escapeHtml(b.name)}</strong> <span style="color:var(--text-muted)">← ${escapeHtml(b.parent || 'root')}</span></div>`).join('') || '<div>Static Mesh</div>'}
      </div>
    </div>
    <div class="stat-card" style="margin-top:8px;">
      <button class="btn btn-primary" onclick="window.placeIn3DWorld?.()" style="width:100%;font-size:11px;padding:5px 8px;" title="Send this .ogf model into the 3D World placement viewport so you can place it in the level (Add / R mode)">Place in 3D World</button>
    </div>
  `;
}

function toggleOgfWireframe() {
  if (!ogfGroup) return;
  const wire = document.getElementById('chkOgfWire').checked;
  ogfGroup.traverse(m => {
    if (m.isMesh && m.material) m.material.wireframe = wire;
  });
}

// M3.3 Direct placement handoff: send the inspected .ogf model into the
// Tab 2 3D World placement viewport so it can be placed in the level.
// Reuses the existing place-palette mechanism: sets studioPlacePaletteSpec
// (read first by getActivePlacementSpec() in placement_3d_workspace.js),
// enters Place (R) mode and toasts, then switches to the map tab.
// `rel` defaults to the currently inspected model so the inspector button
// can call it with no arguments; an explicit rel makes it testable headless.
function placeIn3DWorld(rel = currentOgfPath) {
  if (!rel) {
    if (typeof window.showStudioToast === 'function') {
      window.showStudioToast('No .ogf model loaded to place into the 3D World.', true);
    }
    return;
  }
  const base = String(rel).split('/').pop().replace(/\.ogf$/i, '');
  const section = base.replace(/[^a-zA-Z0-9_]/g, '_') || 'item';
  if (typeof window.placePalettePick === 'function') {
    window.placePalettePick(section, rel, 'item');
  }
  if (typeof window.switchTab === 'function') {
    window.switchTab('map');
  }
}
export function createStub() { return {}; }
export { ogfTextureUrl, renderOgfTextureRow, ogfTextureMissing, ogfTextureHeader };
if (typeof window !== "undefined") {
  publishOgfViewportGlobals();
  window.initOgf3D = initOgf3D;
  window.renderGroupedPathList = renderGroupedPathList;
  window.searchOgfList = searchOgfList;
  window.reloadCurrentOgf = reloadCurrentOgf;
  window.loadOgfModel = loadOgfModel;
  window.renderOgfViewerIdleState = renderOgfViewerIdleState;
  window.toggleOgfWireframe = toggleOgfWireframe;
  window.placeIn3DWorld = placeIn3DWorld;
}

