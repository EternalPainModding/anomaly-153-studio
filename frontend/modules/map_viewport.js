/** frontend/modules/map_viewport.js  (M2.3: map_viewport.js thin shell)
 * Tab 1: 3D map, spawns, level load, gizmo.
 *
 * This file is now a thin live-delegation shell: all substantive logic lives
 * in focused modules under frontend/modules/ and this shell only constructs
 * the Three.js scene, the gizmo/static-visual instances, runs initMap3D /
 * initApp and wires the legacy window.* names to the module implementations.
 * No dead inline copies remain.
 */
"use strict";

import {
  installMapSpawnWindowAccessors, updateSpawnSaveButtonState,
  publishMapSpawnBridge, setOverviewData,
  buildStaticVisual, getStaticVisual,
  getCformMeshes, getCformTriMats, getCformTriSectors,
  getSpawnGroup, getSpawnOgfGroup, getPatrolGroup,
  getCurrentLevel, getCurrentSpawns, getCurrentPatrols,
  getSelectedSpawnIndex, getLevelLoadToken, getLevelLoading,
  getLoadedLevelName, getLevelBoundsCenter,
  getAutoSaveTimer, setAutoSaveTimer,
  getSpawnOgfLoadedCount,
  setAllLevels, getAllLevels,
  normalizeSpawnObject, applyGridSnap,
  isInvisibleLogicSpawn, getSpawnMarkerBaseColor, spawnMarkerMaterial,
  loadedSpawnOgfIndexSet, updateSpawnMarkerHighlight, rebuildSpawnMarkers,
  spawnItemElement, renderSpawnList, filterSpawns,
  syncSpawn3DAndMarkerPositions, selectSpawn,
  openSelectedSpawnInOgfViewer, updateUndoRedoButtons,
  applySpawnSnapshot, pushUndoSnapshot, refreshSpawn3DOgfSceneAfterHistory,
  undoSpawnEdit, redoSpawnEdit, triggerAutoSaveSpawns,
  updateSelectedSpawnField, duplicateSelectedSpawn, clearInspector,
  deleteSelectedSpawn, saveCurrentSpawns, escapeHtml, updateUniversalPickCard,
  spawnSingle3DOgfInMap, loadSpawn3DModelsBatch, onToggleSpawnModels,
  snapSelectedSpawnToGround, syncPlacedSelectionToStore,
  applyPlacedOutlinerPointerSelect, placedObjectsForOutliner, renderPlacedList,
} from "./map_viewport_state.js";
import {
  loadLevel3D, cancelLevelLoad, describeLevelPartialLoad,
} from "./map_viewport_level.js";
import {
  fetchOgfCached, createThreeObjectFromOgfData,
} from "./map_viewport_ogf.js";
import { disposeStudioObject3D, getThreeTexture, loadedOgfPromiseCache } from "./map_texture_cache.js";
import {
  studioPlainTexturesActive, applyPlainToMaterial, applyGizmoSpace, toggleMapLayers,
} from "./map_viewport_view.js";
import { resetCamera, focusStudioSelection } from "./map_viewport_camera.js";
import {
  clearStudioHover, onMapPointerMove, onMapPointerUp, toggleStudioMenu,
} from "./map_viewport_interaction.js";
import {
  switchTab, renderAddonsPanel, onAddonFilterChange, renderLevelList,
  filterLevels, placePalettePick, togglePlacePalette, toggleStudioRuler,
  refreshCameraBookmarksMenu, saveCameraBookmark,
} from "./map_viewport_ui.js";
import { createStudioGizmoTransform } from "./gizmo_transform.js";

// ---------------------------------------------------------------------------
// Legacy window aliases — live bindings to the module implementations.
// ---------------------------------------------------------------------------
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
window.spawnItemElement = spawnItemElement;
window.renderSpawnList = renderSpawnList;
window.filterSpawns = filterSpawns;
window.syncSpawn3DAndMarkerPositions = syncSpawn3DAndMarkerPositions;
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
window.clearInspector = clearInspector;
window.deleteSelectedSpawn = deleteSelectedSpawn;
window.saveCurrentSpawns = saveCurrentSpawns;
window.updateSpawnSaveButtonState = updateSpawnSaveButtonState;
window.installMapSpawnWindowAccessors = installMapSpawnWindowAccessors;

// Keep the shared array objects reachable on window for legacy consumers.
window.cformMeshes = getCformMeshes();
window.cformTriMats = getCformTriMats();
window.cformTriSectors = getCformTriSectors();

// Place palette spec (legacy name, set by the ui module at call time).
window.studioPlacePaletteSpec = null;

// Three.js Map Scene (created by initMap3D)
let mapScene, mapCamera, mapRenderer, mapControls, transformControl, raycaster;

// Gizmo / transform / normal-alignment helpers live in gizmo_transform.js;
// this viewport builds one configured instance and delegates live to it.
const gizmo = createStudioGizmoTransform({
  THREE,
  getTransformControl: () => transformControl,
  getEditorMode: () => window.editorMode,
  setEditorMode: (m) => { window.editorMode = m; },
  getSelectedSpawnIndex: () => getSelectedSpawnIndex(),
  selectSpawn,
  getSelectedStudioObjectId: () => window.selectedStudioObjectId,
  getStudioPlacementGroup3D: () => window.studioPlacementGroup3D,
  onGizmoModeChanged: (mode) => {
    if (typeof window.onStudioGizmoModeChanged === 'function') {
      window.onStudioGizmoModeChanged(mode);
    }
  },
  getElementById: (id) => document.getElementById(id),
  getCformMeshes: () => getCformMeshes(),
  fetchFn: fetch,
  RAD2DEG: 180 / Math.PI,
});
window.gizmo = gizmo;

// Wire the gizmo helpers live on window (legacy names used by other scripts).
window.applySdkAxisLock = gizmo.applySdkAxisLock;
window.alignSpawnRotationToNormal = gizmo.alignSpawnRotationToNormal;
window.setGizmoMode = (mode) => {
  if (typeof gizmo?.setGizmoMode === 'function') gizmo.setGizmoMode(mode);
};
window.raycastGroundAt = gizmo.raycastGroundAt;
window.alignThreeObjectToNormal = gizmo.alignThreeObjectToNormal;
window.fetchAiNodeSnap = gizmo.fetchAiNodeSnap;

// Static level visual selection (read-only static geometry inspector) lives in
// static_level_visual.js (via map_viewport_state.js buildStaticVisual); this
// viewport builds one configured instance and delegates live to it.
const staticVisual = buildStaticVisual();
window.studioStaticLevelVisual = staticVisual;

// ---------------------------------------------------------------------------
// Shell-only helpers (not extracted into a focused module).
// ---------------------------------------------------------------------------
function syncMapSpawnStoreFromLocals() {
  if (typeof window === "undefined") return;
  window.studioStore?.syncMapSpawn?.({
    level: getCurrentLevel(),
    spawns: getCurrentSpawns(),
    selectedIndex: getSelectedSpawnIndex(),
    spawnGroup: getSpawnGroup(),
    spawnOgfGroup: getSpawnOgfGroup(),
  });
}

function publishMapSpawnBridgeLocal() {
  if (typeof window === "undefined") return;
  syncMapSpawnStoreFromLocals();
}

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

window.getMarqueeSpawnPositions = function () {
  return getCurrentSpawns().map((sp, index) => ({
    index, x: sp.position[0], y: sp.position[1], z: sp.position[2]
  }));
};

window.applyMarqueeSpawnSelection = function (indices) {
  const valid = (indices || []).filter(i => i >= 0 && i < getCurrentSpawns().length);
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
  const sp = getCurrentSpawns()[getSelectedSpawnIndex()];
  if (!sp) return null;
  return {
    section: sp.section_name || sp.section,
    mesh: sp.visual || '',
    category: 'spawn_clone'
  };
};

// ---------------------------------------------------------------------------
// initMap3D — Three.js scene setup + input wiring (unchanged behaviour)
// ---------------------------------------------------------------------------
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
  mapRenderer.outputEncoding = THREE.sRGBEncoding;
  mapRenderer.toneMapping = THREE.ACESFilmicToneMapping;
  mapRenderer.toneMappingExposure = 1.25;
  mapRenderer.setSize(initMw, initMh, false);
  mapRenderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  mapRenderer.domElement.style.cssText = 'width:100%;height:100%;display:block;';
  container.appendChild(mapRenderer.domElement);

  window.mapRenderer = mapRenderer;
  window.currentLevel = getCurrentLevel();
  window.editorMode = 'translate';
  mapControls = new THREE.OrbitControls(mapCamera, mapRenderer.domElement);
  window.mapControls = mapControls;
  mapControls.enableDamping = true;
  mapControls.dampingFactor = 0.08;
  mapControls.minDistance = 0.4;
  mapControls.maxDistance = 2500;
  mapControls.zoomSpeed = 0.9;
  mapControls.screenSpacePanning = true;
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
  const mouse = new THREE.Vector2();

  window.transformControl = transformControl = new THREE.TransformControls(mapCamera, mapRenderer.domElement);
  transformControl.setSize(1.15);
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
      window.pushUndoSnapshot?.(`Transform (${transformControl.getMode()})`);
    } else {
      window.triggerAutoSaveSpawns?.();
    }
    if (!event.value && window._pendingGizmoReattach && transformControl && window.editorMode !== 'place') {
      const pending = window._pendingGizmoReattach;
      window._pendingGizmoReattach = null;
      transformControl.attach(pending);
    }
  });
  transformControl.addEventListener('change', () => {
    if (!window._transformDragging) return;
    const isHorizDrag = transformControl.getMode() === 'translate' && ['X', 'Z', 'XZ'].includes(transformControl.axis || '');
    const autoGround = Boolean(document.getElementById('chkCformSnap3D')?.checked || document.getElementById('chkSdkNormalAlign')?.checked || document.getElementById('chkSdkVertexSnap')?.checked);
    if (isHorizDrag && autoGround && transformControl.object && typeof gizmo.raycastGroundAt === 'function') {
      const o = transformControl.object;
      const halfH = o.userData?.isMarkerSphere ? 1.2 : 0;
      const hit = gizmo.raycastGroundAt(o.position.x, o.position.y - halfH, o.position.z);
      if (hit) {
        o.position.y = Number((hit.point.y + halfH).toFixed(3));
        const skipNormalForPlaced = Boolean(o.userData?.studioObjectId);
        if (document.getElementById('chkSdkNormalAlign')?.checked && hit.face && !skipNormalForPlaced) {
          gizmo.alignThreeObjectToNormal(o, hit.face.normal, o.rotation.y);
        }
      }
    }
    if (transformControl.object && transformControl.object.userData?.studioObjectId) {
      if (typeof window.syncStudioObjectGizmoLive === 'function') {
        window.syncStudioObjectGizmoLive(transformControl.object);
      }
      return;
    }
    if (transformControl.object && getSelectedSpawnIndex() >= 0 && getCurrentSpawns()[getSelectedSpawnIndex()]) {
      const obj = transformControl.object;
      const sp = getCurrentSpawns()[getSelectedSpawnIndex()];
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
      document.getElementById('inspRotX').value = Number((sp.rotation[0] * (180 / Math.PI)).toFixed(1));
      document.getElementById('inspRotY').value = Number((sp.rotation[1] * (180 / Math.PI)).toFixed(1));
      document.getElementById('inspRotZ').value = Number((sp.rotation[2] * (180 / Math.PI)).toFixed(1));
      window.syncSpawn3DAndMarkerPositions?.(getSelectedSpawnIndex());
    }
  });
  mapScene.add(transformControl);
  applyGridSnap(document.getElementById('gridSnapSelect')?.value || '0.5');

  const hlGeom = new THREE.BufferGeometry();
  hlGeom.setAttribute('position', new THREE.BufferAttribute(new Float32Array(9), 3));
  const hlMat = new THREE.MeshBasicMaterial({ color: 0xc58a3a, side: THREE.DoubleSide, depthTest: false, transparent: true, opacity: 0.75 });
  const highlightTriMesh = new THREE.Mesh(hlGeom, hlMat);
  highlightTriMesh.visible = false;
  highlightTriMesh.renderOrder = 999;
  mapScene.add(highlightTriMesh);
  window.highlightTriMesh = highlightTriMesh;

  const ringGeom = new THREE.RingGeometry(1.4, 1.85, 32);
  ringGeom.rotateX(-Math.PI / 2);
  const ringMat = new THREE.MeshBasicMaterial({ color: 0xa9b287, side: THREE.DoubleSide, depthTest: false, transparent: true, opacity: 0.9 });
  const selectionRingMesh = new THREE.Mesh(ringGeom, ringMat);
  selectionRingMesh.visible = false;
  selectionRingMesh.renderOrder = 998;
  mapScene.add(selectionRingMesh);
  window.selectionRingMesh = selectionRingMesh;

  const hoverGeom = new THREE.RingGeometry(0.85, 1.1, 32);
  hoverGeom.rotateX(-Math.PI / 2);
  const hoverMat = new THREE.MeshBasicMaterial({ color: 0xd6a055, side: THREE.DoubleSide, depthTest: false, transparent: true, opacity: 0.95 });
  const hoverRingMesh = new THREE.Mesh(hoverGeom, hoverMat);
  hoverRingMesh.visible = false;
  hoverRingMesh.renderOrder = 997;
  mapScene.add(hoverRingMesh);
  window.hoverRingMesh = hoverRingMesh;
  window.studioHover = null;

  mapRenderer.domElement.addEventListener('pointerdown', (e) => {
    window.pointerDownPos = { x: e.clientX, y: e.clientY };
  });
  mapRenderer.domElement.addEventListener('pointerup', onMapPointerUp);
  mapRenderer.domElement.addEventListener('pointermove', onMapPointerMove);
  mapRenderer.domElement.addEventListener('pointerleave', () => clearStudioHover());

  const flyKeys = {};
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

  window.addEventListener('keydown', (e) => {
    const ae = document.activeElement;
    const isEditableTarget = Boolean(ae && (['INPUT', 'TEXTAREA', 'SELECT'].includes(ae.tagName) || ae.isContentEditable));
    if (isEditableTarget) return;
    const mapTabActive = Boolean(document.getElementById('tab-map')?.classList.contains('active'));

    if (e.ctrlKey || e.metaKey) {
      const k = e.key.toLowerCase();
      if (k === 'z' || k === 'y') {
        e.preventDefault();
        const redo = k === 'y' || e.shiftKey;
        if (redo && typeof window.triggerStudioRedo === 'function') {
          window.triggerStudioRedo();
        } else if (!redo && typeof window.triggerStudioUndo === 'function') {
          window.triggerStudioUndo();
        }
        return;
      }
      if (!mapTabActive) return;
      if (k === 'd') { e.preventDefault(); window.duplicateSelectedSpawn?.(); return; }
      if (k === 'c') {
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
      if (k === 's') { e.preventDefault(); window.saveCurrentSpawns?.(); return; }
      return;
    }

    if (!mapTabActive) return;

    if (e.key === 'Delete' || e.key === 'Backspace') {
      e.preventDefault();
      window.deleteSelectedSpawn?.();
      return;
    }
    if (['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'PageUp', 'PageDown'].includes(e.code)) {
      e.preventDefault();
      flyKeys[e.code] = true;
      return;
    }
    if (e.key === 'Shift') flyKeys[e.code] = true;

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

    if (window.editorMode === 'place' && (keyLower === 'q' || keyLower === 'e')) {
      if (typeof window.rotateStudioGhost === 'function') {
        window.rotateStudioGhost(keyLower === 'q' ? -15 : 15);
      } else {
        window.studioGhostRotY = (((window.studioGhostRotY || 0) + (keyLower === 'q' ? -15 : 15)) % 360 + 360) % 360;
      }
      return;
    }

    if (keyLower === 'w' || e.key === '1') gizmo.setGizmoMode('translate');
    else if (keyLower === 'e' || e.key === '2') gizmo.setGizmoMode('rotate');
    else if (keyLower === 's' || e.key === '4') gizmo.setGizmoMode('scale');
    else if (keyLower === 'r' || e.key === '3') gizmo.setGizmoMode('place');
    else if (keyLower === 'g') window.snapSelectedSpawnToGround?.();
    else if (keyLower === 'n') {
      const cn = document.getElementById('chkSdkNormalAlign');
      if (cn) { cn.checked = !cn.checked; window.snapSelectedSpawnToGround?.(); }
    }
    else if (keyLower === 'f') {
      window.focusStudioSelection?.();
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
      if (window.editorMode === 'place') gizmo.setGizmoMode('translate');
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
  let _fpsFrames = 0, _fpsWindowStart = performance.now();
  window.__editorFps = null;
  function animate(now) {
    requestAnimationFrame(animate);
    const dt = Math.min(0.05, Math.max(0.001, ((now || performance.now()) - lastEditorAnimTime) / 1000));
    lastEditorAnimTime = now || performance.now();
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
        const curOrbitDist = mapCamera.position.distanceTo(mapControls.target);
        const pivotDist = Math.min(35.0, Math.max(12.0, curOrbitDist));
        mapControls.target.copy(mapCamera.position).addScaledVector(flyForward, pivotDist);
      }
    }
    if (!isPieActive && mapControls && mapControls.enabled) {
      mapControls.update();
    }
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

// ---------------------------------------------------------------------------
// initApp — app bootstrap (unchanged behaviour)
// ---------------------------------------------------------------------------
async function initApp() {
  setLanguage(currentLang);
  initMap3D();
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
    if (meta) meta.textContent = overviewError
      ? `Level overview failed to load (${overviewError}). Nothing is shown; reload to retry -- do not change paths for this.`
      : 'No levels found in the mounted data. Set the Anomaly / addon path in Settings, then pick a level on the left.';
    const badge = document.getElementById('currentLevelBadge');
    if (badge) badge.textContent = 'no level';
  }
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
        if (sp.get('demo_click_bldg') === '1' && getCformMeshes()[1] && typeof staticVisual.selectStaticLevelVisualFromHit === 'function') {
          try {
            if (camPreset === 'rookie') {
              mapControls.target.set(-195.5, -18.5, -135.0);
              mapCamera.position.set(-182.0, -9.5, -114.0);
              mapControls.update();
            }
            raycaster.setFromCamera(new THREE.Vector2(-0.15, 0.1), mapCamera);
            const bh = raycaster.intersectObject(getCformMeshes()[1], false);
            if (bh.length > 0) staticVisual.selectStaticLevelVisualFromHit(bh[0]);
          } catch (eBldg) { console.error(eBldg); }
          await new Promise(r => setTimeout(r, 250));
        }
        const mcSnap = document.getElementById('mapCanvas');
        if (mcSnap && mcSnap.clientWidth > 0 && mcSnap.clientHeight > 0) {
          mapCamera.aspect = mcSnap.clientWidth / mcSnap.clientHeight;
          mapCamera.updateProjectionMatrix();
          mapRenderer.setSize(mcSnap.clientWidth, mcEarly.clientHeight, false);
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

// ---------------------------------------------------------------------------
// Legacy window wiring (entry points other modules/index.html call)
// ---------------------------------------------------------------------------
window.cancelLevelLoad = cancelLevelLoad;
window.loadLevel3D = loadLevel3D;
window.describeLevelPartialLoad = describeLevelPartialLoad;
window.initApp = initApp;
window.initMap3D = initMap3D;
window.renderAddonsPanel = renderAddonsPanel;
window.onAddonFilterChange = onAddonFilterChange;
window.renderLevelList = renderLevelList;
window.filterLevels = filterLevels;
window.switchTab = switchTab;
window.toggleStudioMenu = toggleStudioMenu;
window.focusStudioSelection = focusStudioSelection;
window.resetCamera = resetCamera;
window.clearStudioHover = clearStudioHover;
window.onMapPointerMove = onMapPointerMove;
window.onMapPointerUp = onMapPointerUp;
window.applyPlainToMaterial = applyPlainToMaterial;
window.applyGizmoSpace = applyGizmoSpace;
window.toggleMapLayers = toggleMapLayers;
window.placePalettePick = placePalettePick;
window.togglePlacePalette = togglePlacePalette;
window.toggleStudioRuler = toggleStudioRuler;
window.refreshCameraBookmarksMenu = refreshCameraBookmarksMenu;
window.saveCameraBookmark = saveCameraBookmark;

// World-tab selection / placed-object outliner + snap-to-ground live delegates.
window.snapSelectedSpawnToGround = snapSelectedSpawnToGround;
window.syncPlacedSelectionToStore = syncPlacedSelectionToStore;
window.applyPlacedOutlinerPointerSelect = applyPlacedOutlinerPointerSelect;
window.placedObjectsForOutliner = placedObjectsForOutliner;
window.renderPlacedList = renderPlacedList;

// Camera bookmarks / ruler / escape helpers wired live (legacy names).
window.cameraBookmarksInstance = cameraBookmarksInstance;
window.escapeHtmlText = escapeHtmlText;

// setGizmoMode is referenced by index.html mode buttons and other classic
// scripts; delegate live to the gizmo module (never a bare local binding).
window.setGizmoMode = (mode) => {
  if (typeof gizmo?.setGizmoMode === 'function') gizmo.setGizmoMode(mode);
};

export function createStub() { return {}; }
if (typeof window !== "undefined") {
  window.studioStaticLevelVisual = staticVisual;
}
