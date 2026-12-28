/** frontend/modules/map_viewport_render.js  (M2.3: map_viewport_state.js split)
 *
 * World-tab rendering + spawn selection behavior: spawn normalization,
 * marker geometry, spawn-list rendering/filtering, 3D marker/mesh
 * synchronization, and spawn selection (selectSpawn, marquee, placement
 * spec). Reads/mutates World-tab state through the exported getters/setters
 * in map_viewport_state_core.js; all DOM/Three.js access goes through
 * injected window globals.
 */
"use strict";

import {
  getCurrentSpawns, getSelectedSpawnIndex, setSelectedSpawnIndex,
  getCurrentLevel, getSpawnGroup, setSpawnGroup, getSpawnOgfGroup,
  getSpawnOgfLoadedCount, setSpawnOgfLoadedCount,
  getMultiSelectedSpawnIndices, setMultiSelectedSpawnIndices,
  getSpawnListState, getSpawnListCategory, getSpawnListExpanded,
  getSpawnListShown, getEditorMode, setEditorMode, getLevelLoadToken,
} from "./map_viewport_state_core.js";
import { spawnCategory, isMarkerCategoryVisible } from "./map_viewport_spawn_categories.js";
import { disposeStudioObject3D } from "./map_texture_cache.js";
import { fetchOgfCached, createThreeObjectFromOgfData } from "./map_viewport_ogf.js";

const SPAWN_LIST_RENDER_CAP = 350;
const SPAWN_GROUP_RENDER_CAP = 100;

let _markerShared = { geom: null, mats: new Map() };

export function normalizeSpawnObject(sp, fallbackIdx = 0) {
  if (!sp) return sp;
  const idx = sp.idx ?? sp.spawn_id ?? fallbackIdx;
  sp.idx = idx;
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
  const gvid = sp.game_vertex_id ?? sp.graph_id ?? null;
  sp.game_vertex_id = sp.graph_id = (gvid === null ? null : Number(gvid));
  const lvid = sp.level_vertex_id ?? sp.node_id ?? null;
  sp.level_vertex_id = sp.node_id = (lvid === null ? null : Number(lvid));
  if (sp.visual === undefined || sp.visual === null) sp.visual = '';
  return sp;
}

export function applyGridSnap(mode) {
  if (!window.transformControl) return;
  const deg15 = 15 * Math.PI / 180;
  const chk3d = document.getElementById('chkGridSnap3D');
  if (mode === '0.5') {
    window.transformControl.setTranslationSnap(0.5);
    window.transformControl.setRotationSnap(deg15);
    if (chk3d) chk3d.checked = true;
  } else if (mode === '1.0') {
    window.transformControl.setTranslationSnap(1.0);
    window.transformControl.setRotationSnap(deg15);
    if (chk3d) chk3d.checked = true;
  } else if (mode === '15deg') {
    window.transformControl.setTranslationSnap(null);
    window.transformControl.setRotationSnap(deg15);
    if (chk3d) chk3d.checked = false;
  } else {
    window.transformControl.setTranslationSnap(null);
    window.transformControl.setRotationSnap(null);
    if (chk3d) chk3d.checked = false;
  }
}

export function isInvisibleLogicSpawn(sp) {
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

export function getSpawnMarkerBaseColor(sp) {
  const sec = sp.section_name || sp.section || '';
  if (sec.includes('smart_terrain') || sec.includes('Smart')) return 0x8ab8b8;
  if (sec.includes('zone_') || sec.includes('anom')) return 0xc47a68;
  if (sec.includes('space_restrictor') || sec.includes('level_changer')) return 0x174b50;
  if (sp.visual) return 0xd6a055;
  return 0xa9b287;
}

export function spawnMarkerMaterial(color, selected) {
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

export function loadedSpawnOgfIndexSet() {
  const set = new Set();
  if (getSpawnOgfGroup()) getSpawnOgfGroup().children.forEach(c => set.add(c.userData.spawnIndex));
  return set;
}

export function updateSpawnMarkerHighlight() {
  if (!getSpawnGroup()) return;
  const showLogic = Boolean(document.getElementById('chkLogicZones')?.checked);
  const loadedOgf = loadedSpawnOgfIndexSet();
  getSpawnGroup().children.forEach(mesh => {
    const idx = mesh.userData.spawnIndex;
    const sp = getCurrentSpawns()[idx];
    if (!sp) return;
    const hasLoadedOgf = loadedOgf.has(idx);
    const isLogic = isInvisibleLogicSpawn(sp);
    mesh.visible = ((idx === getSelectedSpawnIndex() && !hasLoadedOgf) || (!hasLoadedOgf && (!isLogic || showLogic))) && isMarkerCategoryVisible(sp);
    const inMulti = idx === getSelectedSpawnIndex() || getMultiSelectedSpawnIndices().has(idx);
    mesh.material = spawnMarkerMaterial(getSpawnMarkerBaseColor(sp), inMulti);
  });
}

export function rebuildSpawnMarkers() {
  if (window.transformControl) window.transformControl.detach();
  if (getSpawnGroup()) { window.mapScene.remove(getSpawnGroup()); disposeStudioObject3D(getSpawnGroup()); }
  const spawnGroup = new THREE.Group();
  setSpawnGroup(spawnGroup);
  if (!_markerShared.geom) {
    _markerShared.geom = new THREE.OctahedronGeometry(0.45, 1);
    _markerShared.geom.userData.shared = true;
  }
  const showLogic = Boolean(document.getElementById('chkLogicZones')?.checked);
  const loadedOgf = loadedSpawnOgfIndexSet();
  getCurrentSpawns().forEach((sp, i) => {
    normalizeSpawnObject(sp, i);
    const mesh = new THREE.Mesh(
      _markerShared.geom,
      spawnMarkerMaterial(getSpawnMarkerBaseColor(sp), i === getSelectedSpawnIndex())
    );
    mesh.position.set(sp.position[0], sp.position[1] + 1.2, sp.position[2]);
    const isLogic = isInvisibleLogicSpawn(sp);
    mesh.userData = { spawnIndex: i, isMarkerSphere: true, isLogicZone: isLogic };
    const hasLoadedOgf = loadedOgf.has(i);
    mesh.visible = ((i === getSelectedSpawnIndex() && !hasLoadedOgf) || (!hasLoadedOgf && (!isLogic || showLogic))) && isMarkerCategoryVisible(sp);
    spawnGroup.add(mesh);
  });
  window.mapScene.add(spawnGroup);
}

export function spawnItemElement(sp) {
  const realIndex = getCurrentSpawns().indexOf(sp);
  normalizeSpawnObject(sp, realIndex >= 0 ? realIndex : 0);
  const div = document.createElement('div');
  div.className = 'list-item spawn-item' + ((realIndex === getSelectedSpawnIndex() || getMultiSelectedSpawnIndices().has(realIndex)) ? ' selected' : '');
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

export function escapeHtml(value) {
  if (value === null || value === undefined) return '';
  return String(value)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

export function updateUniversalPickCard(typeLabel, coordsText, title, subtitle, deepObj) {
  const pickCard = document.getElementById('universalPickCard');
  if (pickCard) pickCard.style.display = '';
  const emptyState = document.getElementById('inspectorEmptyState');
  if (emptyState) emptyState.style.display = 'none';
  document.getElementById('pickTypeBadge').textContent = typeLabel;
  document.getElementById('pickCoordBadge').textContent = coordsText;
  document.getElementById('pickTitle').textContent = title;
  document.getElementById('pickSubtitle').textContent = subtitle;
  document.getElementById('pickDeepBody').textContent =
    typeof deepObj === 'string' ? deepObj : JSON.stringify(deepObj, null, 2);
}

export function renderSpawnList(spawns) {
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
    chip.className = 'spawn-chip' + (getSpawnListState().category === key ? ' active' : '');
    chip.textContent = `${label} ${count}`;
    chip.onclick = () => {
      getSpawnListState().category = key;
      if (key !== 'all') getSpawnListState().expanded.add(key);
      renderSpawnList(spawns);
    };
    chips.appendChild(chip);
  });
  container.appendChild(chips);
  ordered.forEach((group) => {
    if (getSpawnListState().category !== 'all' && getSpawnListState().category !== group.key) return;
    const expanded = searching || getSpawnListState().category === group.key
      || getSpawnListState().expanded.has(group.key);
    const head = document.createElement('button');
    head.type = 'button';
    head.className = 'spawn-group-head';
    head.setAttribute('aria-expanded', expanded ? 'true' : 'false');
    head.innerHTML = `<span class="spawn-group-caret">${expanded ? '▾' : '▸'}</span>`
      + `<span class="spawn-group-label">${escapeHtml(group.label)}</span>`
      + `<span class="spawn-group-count">${group.items.length}</span>`;
    head.onclick = () => {
      if (getSpawnListState().expanded.has(group.key)) getSpawnListState().expanded.delete(group.key);
      else getSpawnListState().expanded.add(group.key);
      if (getSpawnListState().category === group.key) getSpawnListState().category = 'all';
      renderSpawnList(spawns);
    };
    container.appendChild(head);
    if (!expanded) return;
    const shown = getSpawnListState().shown[group.key] || SPAWN_GROUP_RENDER_CAP;
    group.items.slice(0, shown).forEach(sp => container.appendChild(spawnItemElement(sp)));
    if (group.items.length > shown) {
      const more = document.createElement('button');
      more.type = 'button';
      more.className = 'spawn-show-more';
      more.textContent = `Show more (${shown} of ${group.items.length})`;
      more.onclick = () => {
        getSpawnListState().shown[group.key] = shown + SPAWN_GROUP_RENDER_CAP;
        renderSpawnList(spawns);
      };
      container.appendChild(more);
    }
  });
}

export function filterSpawns() {
  const tokens = document.getElementById('spawnSearch').value
    .toLowerCase().split(/\s+/).filter(Boolean);
  const filtered = getCurrentSpawns().filter(s => {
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

export function syncSpawn3DAndMarkerPositions(index) {
  const sp = getCurrentSpawns()[index];
  if (!sp) return;
  normalizeSpawnObject(sp, index);
  if (getSpawnGroup()) {
    getSpawnGroup().children.forEach(m => {
      if (m.userData.spawnIndex === index && m !== window.transformControl?.object) {
        m.position.set(sp.position[0], sp.position[1] + 1.2, sp.position[2]);
      }
    });
  }
  if (getSpawnOgfGroup()) {
    getSpawnOgfGroup().children.forEach(c => {
      if (c.userData.spawnIndex === index && c !== window.transformControl?.object) {
        c.position.set(sp.position[0], sp.position[1], sp.position[2]);
        c.rotation.set(sp.rotation[0], sp.rotation[1], sp.rotation[2], 'YXZ');
      }
    });
  }
  if (window.transformControl) {
    window.transformControl.updateMatrixWorld();
  }
  if (window.selectionRingMesh && window.selectionRingMesh.visible) {
    window.selectionRingMesh.position.set(sp.position[0], sp.position[1] + 0.15, sp.position[2]);
  }
}

export function selectSpawn(index, flyTo = true, keepMultiSelection = false) {
  if (index < 0 || index >= getCurrentSpawns().length) return;
  if (!keepMultiSelection) setMultiSelectedSpawnIndices(new Set([index]));
  const staticVisual = window.studioStaticLevelVisual;
  if (staticVisual && typeof staticVisual.clearSelectedStaticVisual === 'function') {
    staticVisual.clearSelectedStaticVisual();
  }
  window.selectedStudioObjectId = null;
  window.selectedStudioObjectIds = [];
  if (typeof window.renderPlacedList === 'function') window.renderPlacedList();
  setSelectedSpawnIndex(index);
  const spawnId = `spawn:${getCurrentLevel()}:${index}`;
  if (typeof window.studioStore?.select === 'function') {
    window.studioStore.select([spawnId], { active: spawnId, mode: "translate", kind: 'spawn' });
  }
  const staticVisual2 = window.studioStaticLevelVisual;
  if (staticVisual2 && typeof staticVisual2.applyInspectorTransformFieldsReadOnly === 'function') {
    staticVisual2.applyInspectorTransformFieldsReadOnly(false);
  }
  const editFields = document.getElementById('inspectorEditFields');
  const emptyState = document.getElementById('inspectorEmptyState');
  const pickCard = document.getElementById('universalPickCard');
  if (editFields) editFields.style.display = '';
  if (emptyState) emptyState.style.display = 'none';
  if (pickCard) pickCard.style.display = '';
  if (typeof window.refreshPlacedQuestBinding === 'function') {
    window.refreshPlacedQuestBinding();
  }
  const sp = normalizeSpawnObject(getCurrentSpawns()[index], index);
  const elName = document.getElementById('inspName');
  const elSection = document.getElementById('inspSection');
  const elVisual = document.getElementById('inspVisual');
  const elPosX = document.getElementById('inspPosX');
  const elPosY = document.getElementById('inspPosY');
  const elPosZ = document.getElementById('inspPosZ');
  const elRotX = document.getElementById('inspRotX');
  const elRotY = document.getElementById('inspRotY');
  const elRotZ = document.getElementById('inspRotZ');
  const elGvid = document.getElementById('inspGvid');
  const elLvid = document.getElementById('inspLvid');
  if (elName) elName.value = sp.entity_name || sp.name || '';
  if (elSection) elSection.value = sp.section_name || sp.section || '';
  if (elVisual) elVisual.value = sp.visual || '';
  if (elPosX) elPosX.value = sp.position[0];
  if (elPosY) elPosY.value = sp.position[1];
  if (elPosZ) elPosZ.value = sp.position[2];
  if (elRotX) elRotX.value = Number((sp.rotation[0] * (180 / Math.PI)).toFixed(1));
  if (elRotY) elRotY.value = Number((sp.rotation[1] * (180 / Math.PI)).toFixed(1));
  if (elRotZ) elRotZ.value = Number((sp.rotation[2] * (180 / Math.PI)).toFixed(1));
  if (elGvid) elGvid.value = sp.game_vertex_id ?? sp.graph_id ?? '—';
  if (elLvid) elLvid.value = sp.level_vertex_id ?? sp.node_id ?? '—';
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
  if (window.selectionRingMesh) {
    window.selectionRingMesh.position.set(sp.position[0], sp.position[1] + 0.15, sp.position[2]);
    window.selectionRingMesh.visible = true;
  }
  spawnSingle3DOgfInMap(sp, index);
  updateSpawnMarkerHighlight();
  document.querySelectorAll('#spawnList .list-item').forEach(el => {
    const idx = Number(el.dataset.spawnIndex);
    const isSel = idx === index || getMultiSelectedSpawnIndices().has(idx);
    el.classList.toggle('selected', isSel);
    if (idx === index) el.scrollIntoView({ block: 'nearest' });
  });
  if (window.transformControl && getEditorMode() !== 'place') {
    const ogfObj = getSpawnOgfGroup()?.children.find(c => c.userData.spawnIndex === index);
    const markerObj = getSpawnGroup()?.children.find(c => c.userData.spawnIndex === index);
    const targetObj = ogfObj || markerObj;
    if (targetObj) {
      window.transformControl.attach(targetObj);
      window.transformControl.setMode(getEditorMode() === 'rotate' ? 'rotate' : (getEditorMode() === 'scale' ? 'scale' : 'translate'));
    }
  }
  if (flyTo) {
    if (window.mapControls) window.mapControls.target.set(sp.position[0], sp.position[1], sp.position[2]);
    if (window.mapCamera) window.mapCamera.position.set(sp.position[0] + 14, sp.position[1] + 12, sp.position[2] + 14);
    if (window.mapControls) window.mapControls.update();
  }
}

window.getMarqueeSpawnPositions = function () {
  return getCurrentSpawns().map((sp, index) => ({
    index, x: sp.position[0], y: sp.position[1], z: sp.position[2]
  }));
};

window.applyMarqueeSpawnSelection = function (indices) {
  const valid = (indices || []).filter(i => i >= 0 && i < getCurrentSpawns().length);
  setMultiSelectedSpawnIndices(new Set(valid));
  if (valid.length > 0) {
    selectSpawn(valid[0], false, true);
  } else {
    document.querySelectorAll('#spawnList .list-item').forEach(el => el.classList.remove('selected'));
    updateSpawnMarkerHighlight();
    if (typeof window.studioStore?.clearSelection === 'function') window.studioStore.clearSelection();
    if (typeof window.clearInspector === 'function') window.clearInspector();
  }
  if (typeof window.showStudioToast === 'function') {
    window.showStudioToast(
      valid.length > 0 ? `${valid.length} spawn(s) selected (marquee)` : 'Marquee: no spawns in selection',
      valid.length === 0
    );
  }
  return valid.length;
};

window.getSelectedSpawnPlacementSpec = function () {
  if (window.selectedStudioObjectId && Array.isArray(window.placedStudioObjects)) {
    const o = window.placedStudioObjects.find(x => x.id === window.selectedStudioObjectId);
    if (o) return { section: o.section, mesh: o.mesh, category: o.category || 'item' };
  }
  const sp = getCurrentSpawns()[getSelectedSpawnIndex()];
  if (!sp) return null;
  return {
    section: sp.section_name || sp.section,
    mesh: sp.visual || '',
    category: 'spawn_clone'
  };
};

export function openSelectedSpawnInOgfViewer() {
  const vis = document.getElementById('inspVisual');
  if (!vis || !vis.value) return;
  if (typeof window.studioStore?.select === 'function') {
    window.studioStore.select([vis.value], { active: vis.value, mode: 'translate', kind: 'asset' });
  }
  if (typeof window.switchTab === 'function') window.switchTab('ogf');
  if (typeof window.loadOgfModel === 'function') window.loadOgfModel(vis.value, getCurrentLevel());
}

export async function spawnSingle3DOgfInMap(sp, index, loadToken = getLevelLoadToken()) {
  if (!sp || !sp.visual || !getSpawnOgfGroup()) return;
  if (getSpawnOgfGroup().children.some(c => c.userData.spawnIndex === index)) return;
  const groupAtStart = getSpawnOgfGroup();
  const levelAtStart = getCurrentLevel();
  const data = await fetchOgfCached(sp.visual, levelAtStart);
  if (getLevelLoadToken() !== loadToken || getSpawnOgfGroup() !== groupAtStart) return;
  if (!data || data.error) {
    if (window._spawnModelFailToastLevel !== levelAtStart) {
      window._spawnModelFailToastLevel = levelAtStart;
      if (typeof window.showStudioToast === 'function') {
        window.showStudioToast(
          `Some spawn 3D models could not be loaded on ${levelAtStart} `
          + '(not in the mounted data?) -- their markers remain; '
          + 'reload the level to retry.', true);
      }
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
  getSpawnOgfGroup().add(obj);
  if (typeof window.toggleMapLayers === 'function') window.toggleMapLayers();
  if (!obj.userData.invisibleVisual && getSpawnGroup() && getSpawnGroup().children[index]) {
    getSpawnGroup().children[index].visible = false;
  }
  if (index === getSelectedSpawnIndex() && window.transformControl && getEditorMode() !== 'place') {
    if (window._transformDragging) {
      window._pendingGizmoReattach = obj;
    } else {
      window.transformControl.attach(obj);
    }
  }
}

export async function loadSpawn3DModelsBatch(batchSize = 25, loadToken = getLevelLoadToken()) {
  if (!getSpawnOgfGroup() || getLevelLoadToken() !== loadToken) return;
  let loaded = 0;
  while (getSpawnOgfLoadedCount() < getCurrentSpawns().length && loaded < batchSize) {
    if (getLevelLoadToken() !== loadToken) return;
    const idx = getSpawnOgfLoadedCount();
    setSpawnOgfLoadedCount(getSpawnOgfLoadedCount() + 1);
    const sp = getCurrentSpawns()[idx];
    if (sp && sp.visual) {
      loaded++;
      await spawnSingle3DOgfInMap(sp, idx, loadToken);
    }
  }
  const isQa = new URLSearchParams(window.location.search).get('qa') === '1';
  if (!isQa && getSpawnOgfLoadedCount() < getCurrentSpawns().length && document.getElementById('chkSpawnModels')?.checked) {
    setTimeout(() => loadSpawn3DModelsBatch(25, loadToken), 1200);
  }
}

export function onToggleSpawnModels() {
  if (typeof window.toggleMapLayers === 'function') window.toggleMapLayers();
  if (document.getElementById('chkSpawnModels').checked && getSpawnOgfLoadedCount() === 0) {
    loadSpawn3DModelsBatch(35);
  }
}

// ---------------------------------------------------------------------------
// Placed-object list rendering (outliner / inspector panel)
// ---------------------------------------------------------------------------

export function placedObjectsForOutliner() {
  return Array.isArray(window.placedStudioObjects) ? window.placedStudioObjects.slice() : [];
}

export function applyPlacedOutlinerPointerSelect(studioObjectId, e) {
  const isMulti = Boolean(e && (e.shiftKey || e.ctrlKey || e.metaKey));
  if (!isMulti) {
    if (typeof window.selectStudioPlaced3DObject === 'function') {
      window.selectStudioPlaced3DObject(studioObjectId, false);
    }
    return;
  }
  const current = new Set(Array.isArray(window.selectedStudioObjectIds) ? window.selectedStudioObjectIds : []);
  if (window.selectedStudioObjectId) current.add(window.selectedStudioObjectId);
  if (current.has(studioObjectId)) current.delete(studioObjectId);
  else current.add(studioObjectId);
  const ids = [...current].filter((id) => (window.placedStudioObjects || []).some((o) => o.id === id));
  window.selectedStudioObjectIds = ids;
  window.selectedStudioObjectId = ids.length ? ids[ids.length - 1] : null;
  if (typeof window.syncPlacedSelectionToStore === 'function') {
    window.syncPlacedSelectionToStore(window.selectedStudioObjectId || null);
  }
  window.renderPlacedList?.();
}

export function renderPlacedList() {
  const container = document.getElementById('placedList');
  const objects = Array.isArray(window.placedStudioObjects) ? window.placedStudioObjects : [];
  // Keep the World-tab count badge in sync with the actual placed objects.
  // It used to be a static "0" in index.html and was never updated.
  const badge = document.getElementById('placedCountBadge');
  if (badge) badge.textContent = String(objects.length);
  if (!container) return;
  container.innerHTML = '';
  const selected = window.selectedStudioObjectId;
  if (!objects.length) {
    const empty = document.createElement('div');
    empty.className = 'list-item';
    empty.style.cursor = 'default';
    empty.innerHTML = '<div><strong>No placed objects</strong>'
      + '<div class="sub">Place objects from the World toolbar or load a level with placed objects.</div></div>';
    container.appendChild(empty);
    return;
  }
  objects.forEach((o) => {
    const div = document.createElement('div');
    div.className = 'list-item placed-item' + (o.id === selected ? ' selected' : '');
    div.dataset.placedId = String(o.id);
    const name = o.name || o.id;
    const section = o.section || '';
    const mesh = o.mesh || '';
    div.title = [name, section, mesh].filter(Boolean).join(' · ');
    div.innerHTML = `<div class="placed-main"><strong class="placed-name">${escapeHtml(name)}</strong></div>`
      + `<div class="sub placed-meta">${escapeHtml(section)}${mesh ? ' · ' + escapeHtml(mesh) : ''}</div>`;
    div.onclick = () => {
      if (typeof window.selectStudioPlaced3DObject === 'function') {
        window.selectStudioPlaced3DObject(o.id, false);
      }
    };
    container.appendChild(div);
  });
}

// Expose spawn helpers on window: index.html inline handlers and other
// classic scripts call window.openSelectedSpawnInOgfViewer /
// window.loadSpawn3DModelsBatch, but this ES module only exported them.
if (typeof window !== "undefined") {
  window.openSelectedSpawnInOgfViewer = openSelectedSpawnInOgfViewer;
  window.loadSpawn3DModelsBatch = loadSpawn3DModelsBatch;
  // placement_crud/level code call window.renderPlacedList?.() to refresh the
  // placed-object list and count badge after mutations; it was exported but
  // never exposed, so those calls were no-ops and the badge stayed "0".
  window.renderPlacedList = renderPlacedList;
}
