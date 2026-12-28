/** frontend/modules/map_viewport_inspector.js  (M2.3: map_viewport_state.js split)
 *
 * World-tab inspector + spawn edit behavior: field updates, duplicate,
 * delete, save, undo/redo snapshots and live auto-save. Reads/mutates
 * World-tab state through map_viewport_state_core.js and delegates list
 * redraw / selection / normalization to map_viewport_render.js. All
 * DOM/fetch/Three.js disposal access goes through injected window globals
 * or focused modules.
 */
"use strict";

import {
  getCurrentSpawns, getSelectedSpawnIndex, setSelectedSpawnIndex,
  getCurrentLevel, getSpawnGroup, getSpawnOgfGroup,
  getAutoSaveTimer, setAutoSaveTimer,
  getLevelLoading, getLoadedLevelName,
} from "./map_viewport_state_core.js";
import { disposeStudioObject3D } from "./map_texture_cache.js";
import {
  normalizeSpawnObject, syncSpawn3DAndMarkerPositions,
  filterSpawns, rebuildSpawnMarkers, selectSpawn,
  updateSpawnMarkerHighlight,
} from "./map_viewport_render.js";

export function updateUndoRedoButtons() {
  if (typeof window.syncStudioHistoryButtons === 'function') window.syncStudioHistoryButtons();
}

export function applySpawnSnapshot(snap) {
  setCurrentSpawns(JSON.parse(snap).map((sp, i) => normalizeSpawnObject(sp, i)));
  if (window.transformControl) window.transformControl.detach();
  const badge = document.getElementById('spawnCountBadge');
  if (badge) badge.textContent = getCurrentSpawns().length;
  rebuildSpawnMarkers();
  refreshSpawn3DOgfSceneAfterHistory();
  filterSpawns();
  if (getCurrentSpawns().length > 0) {
    const idx = Math.min(Math.max(0, getSelectedSpawnIndex()), getCurrentSpawns().length - 1);
    setSelectedSpawnIndex(idx);
    syncSpawn3DAndMarkerPositions(idx);
    selectSpawn(idx, false);
  } else {
    setSelectedSpawnIndex(-1);
  }
  triggerAutoSaveSpawns();
}

export function pushUndoSnapshot(label = 'Spawn edit') {
  if (!window.studioHistory) return;
  if (window.selectedStudioObjectId) return;
  const staticVisual = window.studioStaticLevelVisual;
  if (staticVisual && staticVisual.getSelectedStaticVisual?.().proxyGroup) return;
  window.studioHistory.recordSnapshot({
    kind: 'spawn',
    label,
    before: JSON.stringify(getCurrentSpawns()),
    capture: () => JSON.stringify(getCurrentSpawns()),
    restore: applySpawnSnapshot,
  });
}

export function refreshSpawn3DOgfSceneAfterHistory() {
  if (!getSpawnOgfGroup()) return;
  const toRemove = [];
  getSpawnOgfGroup().children.forEach(c => {
    const idx = c.userData.spawnIndex;
    const sp = getCurrentSpawns()[idx];
    if (!sp || sp.visual !== c.userData.visual) {
      toRemove.push(c);
    } else {
      c.position.set(sp.position[0], sp.position[1], sp.position[2]);
      c.rotation.set(sp.rotation[0], sp.rotation[1], sp.rotation[2], 'YXZ');
    }
  });
  toRemove.forEach(c => { getSpawnOgfGroup().remove(c); disposeStudioObject3D(c); });
}

export function undoSpawnEdit() {
  return typeof window.triggerStudioUndo === 'function' ? window.triggerStudioUndo() : undefined;
}

export function redoSpawnEdit() {
  return typeof window.triggerStudioRedo === 'function' ? window.triggerStudioRedo() : undefined;
}

export function triggerAutoSaveSpawns() {
  if (!document.getElementById('chkAutoSave')?.checked) return;
  if (window.levelLoading || window.loadedLevelName !== getCurrentLevel()) return;
  const boundLevel = getCurrentLevel();
  const boundSnapshot = JSON.stringify(getCurrentSpawns());
  if (getAutoSaveTimer()) clearTimeout(getAutoSaveTimer());
  const status = document.getElementById('saveSpawnStatus');
  if (status) status.textContent = '⏳ Live Auto-Save...';
  setAutoSaveTimer(setTimeout(() => {
    saveCurrentSpawns(true, boundLevel, boundSnapshot);
  }, 450));
}

export function updateSelectedSpawnField() {
  if (window.selectedStudioObjectId && typeof window.updateStudioObjectFromInspector === 'function') {
    window.updateStudioObjectFromInspector();
    return;
  }
  const staticVisual = window.studioStaticLevelVisual;
  if (staticVisual && staticVisual.getSelectedStaticVisual?.().proxyGroup) return;
  if (getSelectedSpawnIndex() < 0 || !getCurrentSpawns()[getSelectedSpawnIndex()]) return;
  const sp = getCurrentSpawns()[getSelectedSpawnIndex()];
  const ename = document.getElementById('inspName').value || `spawn_${sp.idx ?? getSelectedSpawnIndex()}`;
  const sname = document.getElementById('inspSection').value || 'stalker';
  sp.entity_name = sp.name = ename;
  sp.section_name = sp.section = sname;
  sp.position = [
    parseFloat(document.getElementById('inspPosX').value) || 0,
    parseFloat(document.getElementById('inspPosY').value) || 0,
    parseFloat(document.getElementById('inspPosZ').value) || 0
  ];
  sp.rotation = sp.angle = [
    (parseFloat(document.getElementById('inspRotX').value) || 0) * (Math.PI / 180),
    (parseFloat(document.getElementById('inspRotY').value) || 0) * (Math.PI / 180),
    (parseFloat(document.getElementById('inspRotZ').value) || 0) * (Math.PI / 180)
  ];
  normalizeSpawnObject(sp, getSelectedSpawnIndex());
  if (getSpawnGroup()) {
    getSpawnGroup().children.forEach(m => {
      if (m.userData.spawnIndex === getSelectedSpawnIndex()) {
        m.position.set(sp.position[0], sp.position[1] + 1.2, sp.position[2]);
      }
    });
  }
  if (getSpawnOgfGroup()) {
    getSpawnOgfGroup().children.forEach(c => {
      if (c.userData.spawnIndex === getSelectedSpawnIndex()) {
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
  if (getSelectedSpawnIndex() < 0 || !getCurrentSpawns()[getSelectedSpawnIndex()]) return;
  pushUndoSnapshot('Duplicate spawn');
  const orig = normalizeSpawnObject(getCurrentSpawns()[getSelectedSpawnIndex()], getSelectedSpawnIndex());
  const copy = JSON.parse(JSON.stringify(orig));
  copy.idx = copy.spawn_id = getCurrentSpawns().length;
  copy.entity_name = copy.name = (orig.entity_name || orig.name || 'spawn') + '_copy_' + copy.idx;
  copy.section_name = copy.section = orig.section_name || orig.section || 'stalker';
  copy.position = [orig.position[0] + 2.0, orig.position[1], orig.position[2] + 2.0];
  copy.rotation = copy.angle = [...(orig.rotation || orig.angle || [0, 0, 0])];
  normalizeSpawnObject(copy, copy.idx);
  getCurrentSpawns().push(copy);
  const badge = document.getElementById('spawnCountBadge');
  if (badge) badge.textContent = getCurrentSpawns().length;
  filterSpawns();
  selectSpawn(getCurrentSpawns().length - 1, true);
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
  const pickCard = el('universalPickCard');
  if (pickCard) pickCard.style.display = 'none';
  if (window.selectionRingMesh) window.selectionRingMesh.visible = false;
  if (window.transformControl) window.transformControl.detach();
}

export function deleteSelectedSpawn() {
  if (window.selectedStudioObjectId && typeof window.deleteSelectedStudio3DObject === 'function') {
    window.deleteSelectedStudio3DObject();
    clearInspector();
    return;
  }
  if (getSelectedSpawnIndex() < 0 || !getCurrentSpawns()[getSelectedSpawnIndex()]) return;
  pushUndoSnapshot('Delete spawn');
  const delIdx = getSelectedSpawnIndex();
  if (window.transformControl) window.transformControl.detach();
  if (getSpawnOgfGroup()) {
    const toRemove = getSpawnOgfGroup().children.filter(c => c.userData.spawnIndex === delIdx);
    toRemove.forEach(c => { getSpawnOgfGroup().remove(c); disposeStudioObject3D(c); });
    getSpawnOgfGroup().children.forEach(c => {
      if (c.userData.spawnIndex > delIdx) {
        c.userData.spawnIndex -= 1;
        const newIdx = c.userData.spawnIndex;
        c.traverse(m => { m.userData = { ...m.userData, spawnIndex: newIdx }; });
      }
    });
  }
  getCurrentSpawns().splice(delIdx, 1);
  getCurrentSpawns().forEach((sp, i) => {
    sp.idx = sp.spawn_id = i;
    normalizeSpawnObject(sp, i);
  });
  const badge = document.getElementById('spawnCountBadge');
  if (badge) badge.textContent = getCurrentSpawns().length;
  rebuildSpawnMarkers();
  filterSpawns();
  if (getCurrentSpawns().length > 0) {
    const nextIdx = Math.min(delIdx, getCurrentSpawns().length - 1);
    selectSpawn(nextIdx, false);
  } else {
    setSelectedSpawnIndex(-1);
    clearInspector();
  }
  triggerAutoSaveSpawns();
}

export async function saveCurrentSpawns(isAuto = false, boundLevel = null, boundSnapshot = null) {
  const statusEl = document.getElementById('saveSpawnStatus');
  const levelToSave = boundLevel || getCurrentLevel();
  // Use the module's own level state (the single source of truth). The old
  // guard read window.levelLoading/window.loadedLevelName, which are never
  // assigned, so it blocked every unbound save with "not fully loaded yet".
  const current = getCurrentLevel();
  const loading = getLevelLoading();
  const loaded = getLoadedLevelName();
  if (!boundLevel && (loading || !loaded || loaded !== current)) {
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
    getCurrentSpawns().forEach((sp, i) => normalizeSpawnObject(sp, i));
    spawnsToSave = JSON.parse(JSON.stringify(getCurrentSpawns()));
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
    if (statusEl && levelToSave === getCurrentLevel()) {
      statusEl.style.color = '';
      statusEl.textContent = `${cnt} Spawns saved for ${levelToSave}!`;
      setTimeout(() => { if (statusEl) statusEl.textContent = ''; }, 4000);
    }
    return true;
  } catch (err) {
    if (statusEl && levelToSave === getCurrentLevel()) {
      statusEl.style.color = '#d29a86';
      statusEl.textContent = `Spawn save failed: ${err.message || err}`;
    }
    return false;
  }
}

export function snapSelectedSpawnToGround() {
  if (getSelectedSpawnIndex() < 0 || !getCurrentSpawns()[getSelectedSpawnIndex()]) return;
  const sp = getCurrentSpawns()[getSelectedSpawnIndex()];
  if (typeof window.gizmo !== 'object' || !window.gizmo || typeof window.gizmo.raycastGroundAt !== 'function') return;
  const hit = window.gizmo.raycastGroundAt(sp.position[0], sp.position[1], sp.position[2]);
  if (!hit) return;
  const halfH = 1.2;
  sp.position[1] = Number((hit.point.y + halfH).toFixed(3));
  normalizeSpawnObject(sp, getSelectedSpawnIndex());
  syncSpawn3DAndMarkerPositions(getSelectedSpawnIndex());
  updateSpawnMarkerHighlight();
  triggerAutoSaveSpawns();
}

// Expose the spawn inspector operations on window: index.html inline handlers
// (onclick="deleteSelectedSpawn()", "duplicateSelectedSpawn()",
// "saveCurrentSpawns()") and other classic scripts call these globals, while
// this ES module only exported them. Keep the module exports and add the
// window aliases the existing call sites expect.
if (typeof window !== "undefined") {
  window.deleteSelectedSpawn = deleteSelectedSpawn;
  window.duplicateSelectedSpawn = duplicateSelectedSpawn;
  window.saveCurrentSpawns = saveCurrentSpawns;
}
