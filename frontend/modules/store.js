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
 *   store.push({ label: "Move spawn", undo: () => {...}, redo: () => {...} });
 *   store.undo(); store.redo();
 *   store.notify({ level: "info", message: "Spawn placed." });
 *   store.subscribe((topic, payload) => { ... });
 *
 * Every public mutation emits (topic, payload) to subscribers:
 *   "project", "selection", "history", "notification"
 */

"use strict";

const DEFAULT_UNDO_LIMIT = 200;
const DEFAULT_MAX_NOTIFICATIONS = 256;
const VALID_MODES = new Set(["translate", "rotate", "scale", "place"]);

function isFunction(value) {
  return typeof value === "function";
}

/**
 * Create a store. Options:
 *   initialProjectId  starting project id (default "default")
 *   undoLimit         max undo steps; oldest entries are trimmed (default 200)
 *   maxNotifications  max retained notifications; oldest are dropped (default 256)
 *   now               clock, default Date.now (inject a deterministic one for tests)
 */
export function createStudioStore(opts = {}) {
  const now = isFunction(opts.now) ? opts.now : () => Date.now();
  const undoLimit = Math.max(1, Math.floor(Number(opts.undoLimit || DEFAULT_UNDO_LIMIT)));
  const maxNotifications = Math.max(1, Math.floor(Number(opts.maxNotifications || DEFAULT_MAX_NOTIFICATIONS)));
  const initialProjectId = opts.initialProjectId == null ? "default" : String(opts.initialProjectId);

  let project = {
    id: initialProjectId,
    generation: null,
    loadedAt: null,
    dirty: false,
  };
  let selection = { activeId: null, ids: [], mode: "translate", kind: null };
  let undoStack = [];
  let redoStack = [];
  let notifications = [];
  let notificationSeq = 0;
  let historyBusy = false;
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
    // A project switch drops selection, history, and map spawn mirror.
    selection = { activeId: null, ids: [], mode: selection.mode, kind: null };
    undoStack = [];
    redoStack = [];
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

  // ---------------- undo / redo ----------------

  function cloneEntry(entry) {
    return { id: entry.id, label: entry.label, timestamp: entry.timestamp };
  }

  function push(entry) {
    if (!entry || typeof entry !== "object") {
      throw new Error("store.push: entry must be an object");
    }
    if (typeof entry.label !== "string" || !entry.label) {
      throw new Error("store.push: entry.label required");
    }
    if (entry.undo !== undefined && !isFunction(entry.undo)) {
      throw new Error("store.push: entry.undo must be a function");
    }
    if (entry.redo !== undefined && !isFunction(entry.redo)) {
      throw new Error("store.push: entry.redo must be a function");
    }
    const stamp = now();
    const record = {
      id: String(entry.id || `stamp-${stamp}`),
      label: String(entry.label),
      timestamp: stamp,
      undo: entry.undo || null,
      redo: entry.redo || null,
    };
    undoStack.push(record);
    redoStack = [];
    if (undoStack.length > undoLimit) undoStack.shift();
    emit("history", { action: "push", entry: cloneEntry(record), undoCount: undoStack.length, redoCount: 0 });
    return record.id;
  }

  function runUndoable(stack, otherStack, kind) {
    if (stack.length === 0) return { ok: false, reason: "empty" };
    if (historyBusy) return { ok: false, reason: "busy" };
    const record = stack.pop();
    historyBusy = true;
    let result;
    try {
      const fn = kind === "undo" ? record.undo : record.redo;
      if (isFunction(fn)) fn();
      result = { ok: true, label: record.label };
      // The inverse entry can undo or redo this step, so callbacks are preserved.
      otherStack.push({
        id: record.id, label: record.label, timestamp: record.timestamp,
        undo: record.undo, redo: record.redo,
      });
    } catch (err) {
      // A throwing callback keeps the entry on its stack; nothing is lost.
      stack.push(record);
      result = { ok: false, reason: "error", message: String((err && err.message) || err) };
    } finally {
      historyBusy = false;
    }
    emit("history", {
      action: kind, entry: cloneEntry(record), ok: result.ok,
      undoCount: undoStack.length, redoCount: redoStack.length,
    });
    return result;
  }

  function undo() {
    return runUndoable(undoStack, redoStack, "undo");
  }

  function redo() {
    return runUndoable(redoStack, undoStack, "redo");
  }

  function canUndo() {
    return undoStack.length > 0;
  }

  function canRedo() {
    return redoStack.length > 0;
  }

  function clearHistory() {
    undoStack = [];
    redoStack = [];
    historyBusy = false;
    emit("history", { action: "clear", undoCount: 0, redoCount: 0 });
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
      history: {
        undoCount: undoStack.length,
        redoCount: redoStack.length,
        undoLabel: undoStack.length ? undoStack[undoStack.length - 1].label : null,
        redoLabel: redoStack.length ? redoStack[redoStack.length - 1].label : null,
      },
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
    push,
    undo,
    redo,
    canUndo,
    canRedo,
    clearHistory,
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
