/** frontend/modules/map_viewport_store.js  (M2.3: map_viewport_state.js split)
 *
 * World-tab shared-store bridge: publishes map spawn state to the shared
 * studioStore, installs the currentSpawns/selectedSpawnIndex/spawnGroup /
 * spawnOgfGroup window accessors, and updates the spawn-save button state.
 * Reads/mutates World-tab state through map_viewport_state_core.js.
 */
"use strict";

import {
  getCurrentLevel, getCurrentSpawns, getSelectedSpawnIndex,
  getSpawnGroup, getSpawnOgfGroup,
  getLevelLoading, getLoadedLevelName, getEditorMode, getCformMeshes,
  setCurrentSpawns, setSelectedSpawnIndex, setSpawnGroup, setSpawnOgfGroup,
} from "./map_viewport_state_core.js";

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

let _lastBridgeKey = "";

export function publishMapSpawnBridge() {
  if (typeof window === "undefined") return;
  const key = [
    getCurrentLevel(),
    getSelectedSpawnIndex(),
    getCurrentSpawns()?.length ?? 0,
  ].join("|");
  if (key === _lastBridgeKey) return;
  _lastBridgeKey = key;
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
  defineRW("currentSpawns", () => getCurrentSpawns(), (v) => setCurrentSpawns(Array.isArray(v) ? v : []));
  defineRW("selectedSpawnIndex", () => getSelectedSpawnIndex(), (v) => {
    let n = Number(v);
    if (!Number.isFinite(n)) n = -1;
    setSelectedSpawnIndex(Math.trunc(n));
  });
  defineRW("spawnGroup", () => getSpawnGroup(), (v) => setSpawnGroup(v ?? null));
  defineRW("spawnOgfGroup", () => getSpawnOgfGroup(), (v) => setSpawnOgfGroup(v ?? null));

  // Read-only accessors used by waitForLevelLoaded (browser E2E) to prove a
  // level actually loaded with real geometry, rather than an empty grid or a
  // page that never began a level load. These are getters only: the level-load
  // path owns the state via map_viewport_state_core.js.
  Object.defineProperty(window, "__loadedLevelName", {
    configurable: true,
    enumerable: true,
    get: () => getLoadedLevelName(),
  });
  Object.defineProperty(window, "__cformMeshCount", {
    configurable: true,
    enumerable: true,
    get: () => getCformMeshes().filter((m) => Boolean(m)).length,
  });

  window.getSelectedSpawnIndex = () => getSelectedSpawnIndex();
  window.getCurrentSpawns = () => getCurrentSpawns();
}

export function updateSpawnSaveButtonState() {
  const btn = document.getElementById('btnSaveSpawns');
  if (!btn) return;
  const blocked = getLevelLoading() || getLoadedLevelName() !== getCurrentLevel();
  btn.disabled = blocked;
  btn.title = blocked ? 'Save blocked until the current level finished loading' : 'Save spawns for the loaded level';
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
