/** frontend/modules/map_viewport_state.js  (M2.3: map_viewport.js split)
 * Shared mutable state + pure spawn/marker/list/save/undo/inspector helpers
 * for the World (map) tab. Owns the single source of truth for spawn
 * selection, the spawn list rendering, markers, undo/redo snapshots and
 * the inspector. Other modules mutate state through the exported setters;
 * browser/3D access goes through injected window globals so the module loads
 * headless under Node and is wired live by map_viewport.js.
 */
"use strict";

import {
  spawnCategory,
  isMarkerCategoryVisible,
  installMarkerCategoryGlobals,
} from "./map_viewport_spawn_categories.js";
import { createStudioStaticLevelVisual } from "./static_level_visual.js";
import { disposeStudioObject3D } from "./map_texture_cache.js";
import { fetchOgfCached, createThreeObjectFromOgfData } from "./map_viewport_ogf.js";

// ---------------------------------------------------------------------------
// Mutable World-tab state (single source of truth)
// ---------------------------------------------------------------------------
let overviewData = null;
let allLevels = [];
let _currentLevel = "l01_escape";
let currentSpawns = [];
let currentPatrols = [];
let selectedSpawnIndex = -1;
let levelLoadToken = 0;
let levelLoading = false;
let loadedLevelName = null;
let levelBoundsCenter = null;
let multiSelectedSpawnIndices = new Set();
const RAD2DEG = 180 / Math.PI;
const DEG2RAD = Math.PI / 180;

// Three.js scene objects are created in map_viewport.js (initMap3D) and
// exposed on window; this module reads them live at call time.
let cformMeshes = [null, null, null, null, null, null]; // 6 category layers
let cformTriMats = [null, null, null, null, null, null];
let cformTriSectors = [null, null, null, null, null, null];
let spawnGroup = null;
let spawnOgfGroup = null;
let patrolGroup = null;
let editorMode = 'translate'; // 'translate' | 'rotate' | 'place'
let pointerDownPos = { x: 0, y: 0 };
let spawnOgfLoadedCount = 0;
let autoSaveTimer = null;

// Static level visual selection (read-only static geometry inspector).
let staticVisual = null;

// Spawn list rendering state
const SPAWN_LIST_RENDER_CAP = 350;
const SPAWN_GROUP_RENDER_CAP = 100;
const spawnListState = { category: 'all', expanded: new Set(), shown: {} };

// Quick place palette presets
const QUICK_SPAWN_PRESETS = {
  stalker: { section_name: 'sim_default_stalker_0', visual: 'actors/stalker_neutral/stalker_neutral_1.ogf' },
  bandit: { section_name: 'sim_default_bandit_0', visual: 'actors/stalker_bandit/stalker_bandit_1.ogf' },
  boar: { section_name: 'boar_normal', visual: 'monsters/boar/boar.ogf' },
  medkit: { section_name: 'medkit', visual: 'dynamics/devices/dev_medkit/dev_medkit.ogf' },
  box: { section_name: 'box_wood_01', visual: 'dynamics/box/box_wood_01.ogf' },
  smart_terrain: { section_name: 'smart_terrain', visual: '' },
  anomaly: { section_name: 'zone_mine_gravitational_weak', visual: '' }
};

// Shared marker geometry/material cache
const _markerShared = { geom: null, mats: new Map() };

// ---------------------------------------------------------------------------
// State getters / setters (other modules mutate via setters)
// ---------------------------------------------------------------------------
export function getOverviewData() { return overviewData; }
export function setOverviewData(v) { overviewData = v; }
export function getAllLevels() { return allLevels; }
export function setAllLevels(v) { allLevels = v; }
export function getCurrentLevel() { return _currentLevel; }
export function setCurrentLevel(v) { _currentLevel = v; }
export function getCurrentSpawns() { return currentSpawns; }
export function setCurrentSpawns(v) { currentSpawns = v; }
export function getCurrentPatrols() { return currentPatrols; }
export function setCurrentPatrols(v) { currentPatrols = v; }
export function getSelectedSpawnIndex() { return selectedSpawnIndex; }
export function setSelectedSpawnIndex(v) { selectedSpawnIndex = v; }
export function getLevelLoadToken() { return levelLoadToken; }
export function incLevelLoadToken() { return ++levelLoadToken; }
export function getLevelLoading() { return levelLoading; }
export function setLevelLoading(v) { levelLoading = v; }
export function getLoadedLevelName() { return loadedLevelName; }
export function setLoadedLevelName(v) { loadedLevelName = v; }
export function getLevelBoundsCenter() { return levelBoundsCenter; }
export function setLevelBoundsCenter(v) { levelBoundsCenter = v; }
export function getMultiSelectedSpawnIndices() { return multiSelectedSpawnIndices; }
export function setMultiSelectedSpawnIndices(v) { multiSelectedSpawnIndices = v; }
export function getSpawnGroup() { return spawnGroup; }
export function setSpawnGroup(v) { spawnGroup = v; }
export function getSpawnOgfGroup() { return spawnOgfGroup; }
export function setSpawnOgfGroup(v) { spawnOgfGroup = v; }
export function getPatrolGroup() { return patrolGroup; }
export function setPatrolGroup(v) { patrolGroup = v; }
export function getEditorMode() { return editorMode; }
export function setEditorMode(v) { editorMode = v; }
export function getPointerDownPos() { return pointerDownPos; }
export function setPointerDownPos(v) { pointerDownPos = v; }
export function getSpawnOgfLoadedCount() { return spawnOgfLoadedCount; }
export function incSpawnOgfLoadedCount() { return ++spawnOgfLoadedCount; }
export function setSpawnOgfLoadedCount(v) { spawnOgfLoadedCount = v; }
export function getAutoSaveTimer() { return autoSaveTimer; }
export function setAutoSaveTimer(v) { autoSaveTimer = v; }
export function getStaticVisual() { return staticVisual; }
export function setStaticVisual(v) { staticVisual = v; }
export function getSpawnListState() { return spawnListState; }
export function getSpawnListCategory() { return spawnListState.category; }
export function setSpawnListCategory(v) { spawnListState.category = v; }
export function getSpawnListExpanded() { return spawnListState.expanded; }
export function getSpawnListShown() { return spawnListState.shown; }
export function getRAD2DEG() { return RAD2DEG; }
export function getDEG2RAD() { return DEG2RAD; }
export function getQuickSpawnPresets() { return QUICK_SPAWN_PRESETS; }
export function getCformMeshes() { return cformMeshes; }
export function setCformMeshes(i, v) { cformMeshes[i] = v; }
export function getCformTriMats() { return cformTriMats; }
export function getCformTriSectors() { return cformTriSectors; }

// ---------------------------------------------------------------------------
// Store accessors (map <-> shared studioStore bridge)
// ---------------------------------------------------------------------------
function syncMapSpawnStoreFromLocals() {
  if (typeof window === "undefined") return;
  window.studioStore?.syncMapSpawn?.({
    level: _currentLevel,
    spawns: currentSpawns,
    selectedIndex: selectedSpawnIndex,
    spawnGroup,
    spawnOgfGroup,
  });
}

export function publishMapSpawnBridge() {
  if (typeof window === "undefined") return;
  syncMapSpawnStoreFromLocals();
}

export function installMapSpawnWindowAccessors() {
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

export function updateSpawnSaveButtonState() {
  const btn = document.getElementById('btnSaveSpawns');
  if (!btn) return;
  const blocked = levelLoading || loadedLevelName !== _currentLevel;
  btn.disabled = blocked;
  btn.title = blocked ? 'Save blocked until the current level finished loading' : 'Save spawns for the loaded level';
}

// ---------------------------------------------------------------------------
// Static level visual instance (delegates to static_level_visual.js)
// ---------------------------------------------------------------------------
export function buildStaticVisual() {
  staticVisual = createStudioStaticLevelVisual({
    getGeomGroups: () => window._currentLevelGeomGroups,
    getTransformControl: () => window.transformControl,
    getMapScene: () => window.mapScene,
    disposeObject3D: disposeStudioObject3D,
    getSelectedStudioObjectId: () => window.selectedStudioObjectId,
    setSelectedStudioObjectId: (v) => {
      window.selectedStudioObjectId = v;
    },
    setSelectedStudioObjectIds: (v) => {
      window.selectedStudioObjectIds = v;
    },
    renderPlacedList: window.renderPlacedList,
    renderPlaced3DObjectsOnMap: window.renderPlaced3DObjectsOnMap,
    setSelectedSpawnIndex: (v) => {
      selectedSpawnIndex = v;
    },
    setInspectorField: (id, value) => {
      const el = document.getElementById(id);
      if (el) el.value = value;
    },
    getSaveSpawnStatusEl: () => document.getElementById("saveSpawnStatus"),
    getSelectionRingMesh: () => window.selectionRingMesh,
    updateUniversalPickCard,
    getEl: (id) => document.getElementById(id),
    THREE,
  });
  window.studioStaticLevelVisual = staticVisual;
  return staticVisual;
}

// ---------------------------------------------------------------------------
// Escape helper
// ---------------------------------------------------------------------------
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
  document.getElementById('pickTypeBadge').textContent = typeLabel;
  document.getElementById('pickCoordBadge').textContent = coordsText;
  document.getElementById('pickTitle').textContent = title;
  document.getElementById('pickSubtitle').textContent = subtitle;
  document.getElementById('pickDeepBody').textContent =
    typeof deepObj === 'string' ? deepObj : JSON.stringify(deepObj, null, 2);
}

// ---------------------------------------------------------------------------
// Spawn normalization / marker helpers
// ---------------------------------------------------------------------------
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
  if (spawnOgfGroup) spawnOgfGroup.children.forEach(c => set.add(c.userData.spawnIndex));
  return set;
}

export function updateSpawnMarkerHighlight() {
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

export function rebuildSpawnMarkers() {
  if (window.transformControl) window.transformControl.detach();
  if (spawnGroup) { window.mapScene.remove(spawnGroup); disposeStudioObject3D(spawnGroup); }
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
  window.mapScene.add(spawnGroup);
}

export function spawnItemElement(sp) {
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

export function filterSpawns() {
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

export function syncSpawn3DAndMarkerPositions(index) {
  const sp = currentSpawns[index];
  if (!sp) return;
  normalizeSpawnObject(sp, index);
  if (spawnGroup) {
    spawnGroup.children.forEach(m => {
      if (m.userData.spawnIndex === index && m !== window.transformControl?.object) {
        m.position.set(sp.position[0], sp.position[1] + 1.2, sp.position[2]);
      }
    });
  }
  if (spawnOgfGroup) {
    spawnOgfGroup.children.forEach(c => {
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

// ---------------------------------------------------------------------------
// Spawn selection
// ---------------------------------------------------------------------------
export function selectSpawn(index, flyTo = true, keepMultiSelection = false) {
  if (index < 0 || index >= currentSpawns.length) return;
  if (!keepMultiSelection) multiSelectedSpawnIndices = new Set([index]);
  staticVisual.clearSelectedStaticVisual();
  window.selectedStudioObjectId = null;
  window.selectedStudioObjectIds = [];
  window.renderPlacedList?.();
  selectedSpawnIndex = index;
  const spawnId = `spawn:${_currentLevel}:${index}`;
  window.studioStore?.select([spawnId], { active: spawnId, mode: "translate", kind: 'spawn' });
  staticVisual.applyInspectorTransformFieldsReadOnly(false);
  const editFields = document.getElementById('inspectorEditFields');
  const emptyState = document.getElementById('inspectorEmptyState');
  if (editFields) editFields.style.display = '';
  if (emptyState) emptyState.style.display = 'none';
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
  if (window.selectionRingMesh) {
    window.selectionRingMesh.position.set(sp.position[0], sp.position[1] + 0.15, sp.position[2]);
    window.selectionRingMesh.visible = true;
  }
  spawnSingle3DOgfInMap(sp, index);
  updateSpawnMarkerHighlight();
  document.querySelectorAll('#spawnList .list-item').forEach(el => {
    const idx = Number(el.dataset.spawnIndex);
    const isSel = idx === index || multiSelectedSpawnIndices.has(idx);
    el.classList.toggle('selected', isSel);
    if (idx === index) el.scrollIntoView({ block: 'nearest' });
  });
  if (window.transformControl && window.editorMode !== 'place') {
    const ogfObj = spawnOgfGroup?.children.find(c => c.userData.spawnIndex === index);
    const markerObj = spawnGroup?.children.find(c => c.userData.spawnIndex === index);
    const targetObj = ogfObj || markerObj;
    if (targetObj) {
      window.transformControl.attach(targetObj);
      window.transformControl.setMode(editorMode === 'rotate' ? 'rotate' : (editorMode === 'scale' ? 'scale' : 'translate'));
    }
  }
  if (flyTo) {
    window.mapControls.target.set(sp.position[0], sp.position[1], sp.position[2]);
    window.mapCamera.position.set(sp.position[0] + 14, sp.position[1] + 12, sp.position[2] + 14);
    window.mapControls.update();
  }
}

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

export function openSelectedSpawnInOgfViewer() {
  const vis = document.getElementById('inspVisual').value;
  if (!vis) return;
  if (typeof window.studioStore?.select === 'function') {
    window.studioStore.select([vis], { active: vis, mode: 'translate', kind: 'asset' });
  }
  window.switchTab?.('ogf');
  window.loadOgfModel?.(vis, _currentLevel);
}

// ---------------------------------------------------------------------------
// Spawn 3D OGF loading (delegates to map_viewport_ogf.js for cache/build)
// ---------------------------------------------------------------------------
export async function spawnSingle3DOgfInMap(sp, index, loadToken = levelLoadToken) {
  if (!sp || !sp.visual || !spawnOgfGroup) return;
  if (spawnOgfGroup.children.some(c => c.userData.spawnIndex === index)) return;
  const groupAtStart = spawnOgfGroup;
  const levelAtStart = _currentLevel;
  const data = await fetchOgfCached(sp.visual, levelAtStart);
  if (levelLoadToken !== loadToken || spawnOgfGroup !== groupAtStart) return;
  if (!data || data.error) {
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
  window.toggleMapLayers?.();
  if (!obj.userData.invisibleVisual && spawnGroup && spawnGroup.children[index]) {
    spawnGroup.children[index].visible = false;
  }
  if (index === selectedSpawnIndex && window.transformControl && window.editorMode !== 'place') {
    if (window._transformDragging) {
      window._pendingGizmoReattach = obj;
    } else {
      window.transformControl.attach(obj);
    }
  }
}

export async function loadSpawn3DModelsBatch(batchSize = 25, loadToken = levelLoadToken) {
  if (!spawnOgfGroup || levelLoadToken !== loadToken) return;
  let loaded = 0;
  while (spawnOgfLoadedCount < currentSpawns.length && loaded < batchSize) {
    if (levelLoadToken !== loadToken) return;
    const idx = spawnOgfLoadedCount++;
    const sp = currentSpawns[idx];
    if (sp && sp.visual) {
      loaded++;
      await spawnSingle3DOgfInMap(sp, idx, loadToken);
    }
  }
  const isQa = new URLSearchParams(window.location.search).get('qa') === '1';
  if (!isQa && spawnOgfLoadedCount < currentSpawns.length && document.getElementById('chkSpawnModels')?.checked) {
    setTimeout(() => loadSpawn3DModelsBatch(25, loadToken), 1200);
  }
}

export function onToggleSpawnModels() {
  window.toggleMapLayers?.();
  if (document.getElementById('chkSpawnModels').checked && spawnOgfLoadedCount === 0) {
    loadSpawn3DModelsBatch(35);
  }
}

// ---------------------------------------------------------------------------
// Undo / redo snapshots
// ---------------------------------------------------------------------------
export function updateUndoRedoButtons() {
  window.syncStudioHistoryButtons?.();
}

export function applySpawnSnapshot(snap) {
  currentSpawns = JSON.parse(snap).map((sp, i) => normalizeSpawnObject(sp, i));
  if (window.transformControl) window.transformControl.detach();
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

export function pushUndoSnapshot(label = 'Spawn edit') {
  if (!window.studioHistory) return;
  if (window.selectedStudioObjectId) return;
  if (staticVisual.getSelectedStaticVisual()?.proxyGroup) return;
  window.studioHistory.recordSnapshot({
    kind: 'spawn',
    label,
    before: JSON.stringify(currentSpawns),
    capture: () => JSON.stringify(currentSpawns),
    restore: applySpawnSnapshot,
  });
}

export function refreshSpawn3DOgfSceneAfterHistory() {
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

export function undoSpawnEdit() {
  return window.triggerStudioUndo?.();
}

export function redoSpawnEdit() {
  return window.triggerStudioRedo?.();
}

// ---------------------------------------------------------------------------
// Autosave
// ---------------------------------------------------------------------------
export function triggerAutoSaveSpawns() {
  if (!document.getElementById('chkAutoSave')?.checked) return;
  if (levelLoading || loadedLevelName !== _currentLevel) return;
  const boundLevel = _currentLevel;
  const boundSnapshot = JSON.stringify(currentSpawns);
  if (autoSaveTimer) clearTimeout(autoSaveTimer);
  document.getElementById('saveSpawnStatus').textContent = '⏳ Live Auto-Save...';
  autoSaveTimer = setTimeout(() => {
    saveCurrentSpawns(true, boundLevel, boundSnapshot);
  }, 450);
}

// ---------------------------------------------------------------------------
// Inspector field updates / duplicate / delete / save
// ---------------------------------------------------------------------------
export function updateSelectedSpawnField() {
  if (window.selectedStudioObjectId && typeof window.updateStudioObjectFromInspector === 'function') {
    window.updateStudioObjectFromInspector();
    return;
  }
  if (staticVisual.getSelectedStaticVisual()?.proxyGroup) return;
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
  sp.rotation = sp.angle = [
    (parseFloat(document.getElementById('inspRotX').value) || 0) * DEG2RAD,
    (parseFloat(document.getElementById('inspRotY').value) || 0) * DEG2RAD,
    (parseFloat(document.getElementById('inspRotZ').value) || 0) * DEG2RAD
  ];
  normalizeSpawnObject(sp, selectedSpawnIndex);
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
  if (window.selectionRingMesh && window.selectionRingMesh.visible) {
    window.selectionRingMesh.position.set(sp.position[0], sp.position[1] + 0.15, sp.position[2]);
  }
  filterSpawns();
  triggerAutoSaveSpawns();
}

export function duplicateSelectedSpawn() {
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

export function clearInspector() {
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
  const editFields = el('inspectorEditFields');
  const emptyState = el('inspectorEmptyState');
  if (editFields) editFields.style.display = 'none';
  if (emptyState) emptyState.style.display = '';
  if (window.selectionRingMesh) window.selectionRingMesh.visible = false;
  if (window.transformControl) window.transformControl.detach();
}

export function deleteSelectedSpawn() {
  if (window.selectedStudioObjectId && typeof window.deleteSelectedStudio3DObject === 'function') {
    window.deleteSelectedStudio3DObject();
    clearInspector();
    return;
  }
  if (selectedSpawnIndex < 0 || !currentSpawns[selectedSpawnIndex]) return;
  pushUndoSnapshot('Delete spawn');
  const delIdx = selectedSpawnIndex;
  if (window.transformControl) window.transformControl.detach();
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

export async function saveCurrentSpawns(isAuto = false, boundLevel = null, boundSnapshot = null) {
  const statusEl = document.getElementById('saveSpawnStatus');
  const levelToSave = boundLevel || _currentLevel;
  if (!boundLevel && (levelLoading || loadedLevelName !== _currentLevel)) {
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
    if (statusEl && levelToSave === _currentLevel) {
      statusEl.style.color = '';
      statusEl.textContent = `${cnt} Spawns saved for ${levelToSave}!`;
      setTimeout(() => statusEl.textContent = '', 4000);
    }
    return true;
  } catch (err) {
    if (statusEl && levelToSave === _currentLevel) {
      statusEl.style.color = '#d29a86';
      statusEl.textContent = `Spawn save failed: ${err.message || err}`;
    }
    return false;
  }
}

// ---------------------------------------------------------------------------
// Placed-object outliner + snap-to-ground helpers (shared state)
// ---------------------------------------------------------------------------

export function placedObjectsForOutliner() {
  return Array.isArray(window.placedStudioObjects) ? window.placedStudioObjects.slice() : [];
}

export function syncPlacedSelectionToStore(id) {
  if (typeof window.studioStore?.select !== 'function') return;
  const placedId = id ? `placed:${id}` : null;
  if (placedId) {
    window.studioStore.select([placedId], {
      active: placedId,
      mode: getEditorMode() === 'place' ? 'translate' : (getEditorMode() || 'translate'),
      kind: 'placed',
    });
  } else {
    window.studioStore?.clearSelection?.();
  }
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

export function snapSelectedSpawnToGround() {
  if (selectedSpawnIndex < 0 || !currentSpawns[selectedSpawnIndex]) return;
  const sp = currentSpawns[selectedSpawnIndex];
  if (typeof window.gizmo !== 'object' || !window.gizmo || typeof window.gizmo.raycastGroundAt !== 'function') return;
  const hit = window.gizmo.raycastGroundAt(sp.position[0], sp.position[1], sp.position[2]);
  if (!hit) return;
  const halfH = 1.2;
  sp.position[1] = Number((hit.point.y + halfH).toFixed(3));
  normalizeSpawnObject(sp, selectedSpawnIndex);
  syncSpawn3DAndMarkerPositions(selectedSpawnIndex);
  updateSpawnMarkerHighlight();
  triggerAutoSaveSpawns();
}

// ---------------------------------------------------------------------------
// Placed-object list rendering (outliner / inspector panel)
// ---------------------------------------------------------------------------

export function renderPlacedList() {
  const container = document.getElementById('placedList');
  if (!container) return;
  container.innerHTML = '';
  const objects = Array.isArray(window.placedStudioObjects) ? window.placedStudioObjects : [];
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

const CAT_NAMES = [
  'Terrain & Roads (CFORM)',
  'Buildings, Walls, Roofs & Props (CFORM)',
  'Water Surface (CFORM)',
  'Baum-Geometrie (CFORM)',
  'Busch-Kollisionskapsel (CFORM)',
  'Unsichtbare Level-Grenze / Fake-Wall (CFORM)'
];
export { CAT_NAMES };
