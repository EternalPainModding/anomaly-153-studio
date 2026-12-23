/**
 * frontend/modules/store.js  (M2.3 slice 1 of the frontend strangler split)
 *
 * One shared frontend store for Project State, Selection, Undo/Redo and
 * Notifications. Plain ES module: no DOM, no fetch, no localStorage —
 * runs headless under Node. In the browser it is exposed as
 * `window.createStudioStore` (and nothing is created automatically), so
 * later slices wire the tabs to a single source of state; bootstrap
 * instantiates `window.studioStore` once (see studio_bootstrap.js).
 *
 *   const store = createStudioStore({ undoLimit: 200, now: Date.now });
 *   store.setProject("my_mod");
 *   store.select([objId], { active: objId, mode: "translate" });
 *   store.notify({ level: "info", message: "Spawn placed." });
 *   store.subscribe((topic, payload) => { ... });
 *
 * Every public mutation emits (topic, payload) to subscribers:
 *   "project", "selection", "notification"
 *   (``getState().history`` mirrors ``window.studioHistory`` in the browser.)
 */

"use strict";

const DEFAULT_MAX_NOTIFICATIONS = 256;
const VALID_MODES = new Set(["translate", "rotate", "scale", "place"]);

function isFunction(value) {
  return typeof value === "function";
}

/**
 * Create a store. Options:
 *   initialProjectId  starting project id (default "default")
 *   maxNotifications  max retained notifications; oldest are dropped (default 256)
 *   now               clock, default Date.now (inject a deterministic one for tests)
 */
export function createStudioStore(opts = {}) {
  const now = isFunction(opts.now) ? opts.now : () => Date.now();
  const maxNotifications = Math.max(1, Math.floor(Number(opts.maxNotifications || DEFAULT_MAX_NOTIFICATIONS)));
  const initialProjectId = opts.initialProjectId == null ? "default" : String(opts.initialProjectId);

  let project = {
    id: initialProjectId,
    generation: null,
    loadedAt: null,
    dirty: false,
  };
  let selection = { activeId: null, ids: [], mode: "translate", kind: null };
  let notifications = [];
  let notificationSeq = 0;
  const listeners = new Set();
  let mapSpawnMirror = {
    level: null,
    spawns: [],
    selectedIndex: -1,
    spawnGroup: null,
    spawnOgfGroup: null,
  };

  function emit(topic, payload) {
    const snapshot = [...listeners];
    for (let i = 0; i < snapshot.length; i++) {
      try {
        snapshot[i](topic, payload);
      } catch (err) {
        if (typeof console !== "undefined") {
          console.error("studio store listener threw:", String((err && err.message) || err));
        }
      }
    }
  }

  // ---------------- project state ----------------

  function getProject() {
    return {
      id: project.id,
      generation: project.generation,
      loadedAt: project.loadedAt,
      dirty: project.dirty,
    };
  }

  function setProject(id, options = {}) {
    const previous = project.id;
    project = {
      id: String(id),
      generation: options.generation === undefined ? project.generation : options.generation,
      loadedAt: null,
      dirty: false,
    };
    // A project switch drops selection and map spawn mirror (undo: studioHistory).
    selection = { activeId: null, ids: [], mode: selection.mode, kind: null };
    mapSpawnMirror = {
      level: null,
      spawns: [],
      selectedIndex: -1,
      spawnGroup: null,
      spawnOgfGroup: null,
    };
    emit("project", { project: getProject(), previous });
    emit("mapSpawn", { mapSpawn: getMapSpawn() });
    return previous;
  }

  function setProjectGeneration(generation) {
    project.generation = generation == null ? null : Number(generation);
    emit("project", { project: getProject() });
  }

  function setDirty(dirty) {
    project.dirty = Boolean(dirty);
    emit("project", { project: getProject() });
  }

  function markProjectLoaded() {
    project.loadedAt = now();
    emit("project", { project: getProject() });
  }

  // ---------------- selection ----------------

  function getSelection() {
    return { activeId: selection.activeId, ids: [...selection.ids], mode: selection.mode, kind: selection.kind };
  }

  function normalizeMode(mode) {
    return mode && VALID_MODES.has(String(mode)) ? String(mode) : "translate";
  }

  function select(ids, options = {}) {
    const list = Array.isArray(ids) ? ids.slice() : ids == null ? [] : [String(ids)];
    let active = options.active;
    if (active == null) active = list.length > 0 ? list[list.length - 1] : null;
    else if (!list.includes(active)) active = list.length > 0 ? list[0] : null;
    selection = {
      activeId: active,
      ids: list,
      mode: normalizeMode(options.mode),
      kind: options.kind == null ? null : String(options.kind),
    };
    emit("selection", { selection: getSelection() });
    return getSelection();
  }

  function selectOnly(id) {
    return select(id == null ? [] : [String(id)], {
      active: id,
      mode: selection.mode,
      kind: selection.kind,
    });
  }

  function clearSelection() {
    return select([]);
  }

  function setGizmoMode(mode) {
    const next = normalizeMode(mode);
    if (next === selection.mode) return selection.mode;
    selection.mode = next;
    emit("selection", { selection: getSelection() });
    return next;
  }

  function getHistorySnapshot() {
    if (typeof globalThis !== "undefined" &&
        globalThis.studioHistory &&
        typeof globalThis.studioHistory.state === "function") {
      const st = globalThis.studioHistory.state();
      return {
        undoCount: st.undoCount,
        redoCount: st.redoCount,
        undoLabel: st.undoLabel,
        redoLabel: st.redoLabel,
      };
    }
    return { undoCount: 0, redoCount: 0, undoLabel: null, redoLabel: null };
  }

  // ---------------- notifications ----------------

  function notify(options) {
    if (!options || typeof options !== "object") {
      throw new Error("store.notify: options required");
    }
    const level = options.level == null ? "info" : String(options.level);
    const message = options.message == null ? "" : String(options.message);
    if (!message) {
      throw new Error("store.notify: options.message required");
    }
    const id = `note-${++notificationSeq}-${now()}`;
    const entry = {
      id,
      level,
      message,
      persistent: Boolean(options.persistent),
      ttl: options.ttl == null ? null : Number(options.ttl),
      timestamp: now(),
    };
    notifications.unshift(entry);
    while (notifications.length > maxNotifications) notifications.pop();
    emit("notification", { action: "add", entry, notifications: getNotifications() });
    return id;
  }

  function dismiss(id) {
    if (id == null) return false;
    const index = notifications.findIndex((n) => n.id === String(id));
    if (index < 0) return false;
    notifications.splice(index, 1);
    emit("notification", { action: "dismiss", id, notifications: getNotifications() });
    return true;
  }

  function clearNotifications() {
    const count = notifications.length;
    notifications = [];
    if (count > 0) emit("notification", { action: "clear", notifications: [] });
    return count;
  }

  function getNotifications() {
    return notifications.map((n) => ({ ...n }));
  }

  // ---------------- map spawn mirror (live UI, read via syncMapSpawn) ----------------

  function getMapSpawn() {
    return {
      level: mapSpawnMirror.level,
      spawns: mapSpawnMirror.spawns.slice(),
      selectedIndex: mapSpawnMirror.selectedIndex,
      spawnGroup: mapSpawnMirror.spawnGroup,
      spawnOgfGroup: mapSpawnMirror.spawnOgfGroup,
    };
  }

  function syncMapSpawn(snapshot) {
    if (!snapshot || typeof snapshot !== "object") return getMapSpawn();
    mapSpawnMirror = {
      level: snapshot.level !== undefined ? snapshot.level : mapSpawnMirror.level,
      spawns: Array.isArray(snapshot.spawns)
        ? snapshot.spawns.slice()
        : mapSpawnMirror.spawns,
      selectedIndex: snapshot.selectedIndex !== undefined
        ? Number(snapshot.selectedIndex)
        : mapSpawnMirror.selectedIndex,
      spawnGroup: snapshot.spawnGroup !== undefined
        ? snapshot.spawnGroup
        : mapSpawnMirror.spawnGroup,
      spawnOgfGroup: snapshot.spawnOgfGroup !== undefined
        ? snapshot.spawnOgfGroup
        : mapSpawnMirror.spawnOgfGroup,
    };
    emit("mapSpawn", { mapSpawn: getMapSpawn() });
    return getMapSpawn();
  }

  // ---------------- subscriptions ----------------

  function subscribe(listener) {
    if (!isFunction(listener)) {
      throw new Error("store.subscribe: listener required");
    }
    listeners.add(listener);
    return function unsubscribeOne() {
      listeners.delete(listener);
    };
  }

  function unsubscribe(listener) {
    return listeners.delete(listener);
  }

  function getState() {
    return {
      project: getProject(),
      mapSpawn: getMapSpawn(),
      selection: getSelection(),
      history: getHistorySnapshot(),
      notifications: getNotifications(),
    };
  }

  return {
    getState,
    getMapSpawn,
    syncMapSpawn,
    getProject,
    setProject,
    setProjectGeneration,
    setDirty,
    markProjectLoaded,
    getSelection,
    select,
    selectOnly,
    clearSelection,
    setGizmoMode,
    notify,
    dismiss,
    clearNotifications,
    getNotifications,
    subscribe,
    unsubscribe,
  };
}

if (typeof window !== "undefined" && !window.createStudioStore) {
  window.createStudioStore = createStudioStore;
}
