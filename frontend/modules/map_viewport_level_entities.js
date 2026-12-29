/** frontend/modules/map_viewport_level_entities.js
 * World-tab entity build + load finalization: AI NavMesh points, spawn/patrol
 * groups, partial-load notes, the stats meta line, camera/bounds reset and the
 * post-load selection/refresh/grass wiring.
 */
"use strict";

import {
  getCurrentSpawns, setCurrentSpawns, getCurrentPatrols, setCurrentPatrols,
  setSpawnOgfGroup, setPatrolGroup, setLevelBoundsCenter, setSelectedSpawnIndex,
  setLoadedLevelName, updateSpawnSaveButtonState, clearInspector, updateUndoRedoButtons,
} from "./map_viewport_state.js";
import {
  rebuildSpawnMarkers, normalizeSpawnObject, renderSpawnList, loadSpawn3DModelsBatch,
} from "./map_viewport_state.js";
import { computePropsTriangleCount, formatTriangleThousands } from "./level_viewport_stats.js";
import { toggleMapLayers } from "./map_viewport_view.js";

export function buildLevelEntities({ aiData, spData }) {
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
}

export function finalizeLevelLoad({
  levelName,
  loadToken,
  geomState,
  aiState,
  aiData,
  spData,
  meshes,
  geomEarly,
  catCounts,
  totalTriangles,
  bounds,
  tracker,
  isCurrent,
  describePartialLoad,
}) {
  const transitionCount = Array.isArray(spData.level_changers) ? spData.level_changers.length : 0;
  const spawnSourceNote = (spData.spawns_source === 'parsed_spawn_files'
    ? ' (parsed all.spawn/level.spawn, read-only)' : '')
    + (spData.warning ? ` (${spData.warning})` : '');
  const patrolNote = getCurrentPatrols().length > 400
    ? ` · Patrols shown 400/${getCurrentPatrols().length}` : '';
  const _partial = describePartialLoad(geomState, aiState, aiData);
  const _partialNote = _partial.notes.length
    ? ` · ${_partial.notes.join(' · ')}` : '';
  if (_partial.toast && isCurrent()) {
    window.showStudioToast?.(_partial.toast, true);
  }
  const propsTris = computePropsTriangleCount({
    meshes,
    groupsMeta: geomEarly && geomEarly.groupsMeta,
    catCounts,
  });
  const finalMeta =
    `${formatTriangleThousands(totalTriangles)} Tris (Terrain ${formatTriangleThousands(catCounts[0])}, Props ${formatTriangleThousands(propsTris)}, Bushes ${formatTriangleThousands(catCounts[4])} hidden) · ${(aiData.total_nodes || 0).toLocaleString('en-US')} AI · ${getCurrentSpawns().length} Spawns${transitionCount ? ` · ${transitionCount} Transitions` : ''}${patrolNote}${spawnSourceNote}${_partialNote}`;
  tracker.setFinalMeta(finalMeta);

  const cx = (bounds.minX + bounds.maxX) * 0.5;
  const cy = (bounds.minY + bounds.maxY) * 0.5;
  const cz = (bounds.minZ + bounds.maxZ) * 0.5;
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
  if (!isCurrent()) return;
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