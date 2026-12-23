/* Node logic tests for frontend/modules/store.js (M2.3 slice 1).
 *
 * The store is a plain ES module with no DOM/fetch/localStorage, so its
 * project/selection/undo-redo/notification logic is executed for real under
 * Node, not string-matched. Run directly: `node tests/m23_store_node_test.js`
 * Exits non-zero on any failed assertion. */
"use strict";
const assert = require("assert");
const { createStudioStore } = require("../frontend/modules/store.js");

let passed = 0;
let failed = 0;
function check(name, fn) {
  try {
    fn();
    passed += 1;
    console.log(`ok - ${name}`);
  } catch (err) {
    failed += 1;
    console.error(`FAIL - ${name}: ${err && err.stack ? err.stack : String(err)}`);
  }
}

// Factory: each check gets a fresh, deterministic store (default clock = 1000000).
function mkStore(opts = {}) {
  return createStudioStore(Object.assign({ now: () => 1000000 }, opts));
}

// ---------------- project state ----------------

check("default project state", () => {
  const s = mkStore();
  assert.deepStrictEqual(s.getProject(), { id: "default", generation: null, loadedAt: null, dirty: false });
  assert.deepStrictEqual(s.getState().project, { id: "default", generation: null, loadedAt: null, dirty: false });
});

check("initialProjectId option", () => {
  const s = createStudioStore({ initialProjectId: "my_mod", now: () => 1 });
  assert.deepStrictEqual(s.getProject(), { id: "my_mod", generation: null, loadedAt: null, dirty: false });
});

check("setProject switches project, resets dirty/loadedAt, returns previous", () => {
  const s = mkStore();
  s.setDirty(true);
  s.markProjectLoaded();
  const prev = s.setProject("my_mod", { generation: 42 });
  assert.strictEqual(prev, "default");
  assert.deepStrictEqual(s.getProject(), { id: "my_mod", generation: 42, loadedAt: null, dirty: false });
});

check("setProject without generation keeps previous generation", () => {
  const s = mkStore();
  s.setProject("a", { generation: 7 });
  s.setProject("b");
  assert.strictEqual(s.getProject().generation, 7);
  assert.strictEqual(s.getProject().id, "b");
});

check("setProject with generation null clears generation", () => {
  const s = mkStore();
  s.setProject("a", { generation: 7 });
  s.setProject("b", { generation: null });
  assert.strictEqual(s.getProject().generation, null);
});

check("setDirty toggles dirty and emits project", () => {
  const s = mkStore();
  const events = [];
  s.subscribe((topic) => events.push(topic));
  s.setDirty(true);
  assert.strictEqual(s.getProject().dirty, true);
  s.setDirty(false);
  assert.strictEqual(s.getProject().dirty, false);
  assert.deepStrictEqual(events, ["project", "project"]);
});

check("markProjectLoaded sets loadedAt from now", () => {
  const s = mkStore();
  s.markProjectLoaded();
  assert.strictEqual(s.getProject().loadedAt, 1000000);
});

check("setProjectGeneration updates and clears generation", () => {
  const s = mkStore();
  s.setProjectGeneration(11);
  assert.strictEqual(s.getProject().generation, 11);
  s.setProjectGeneration(null);
  assert.strictEqual(s.getProject().generation, null);
});

check("project switch drops selection and history but keeps gizmo mode", () => {
  const s = mkStore();
  s.select(["x"], { mode: "scale" });
  s.push({ label: "h", undo: () => {}, redo: () => {} });
  s.syncMapSpawn({ level: "l01", spawns: [{ id: 1 }], selectedIndex: 0 });
  s.setProject("switched");
  assert.deepStrictEqual(s.getSelection(), { activeId: null, ids: [], mode: "scale", kind: null });
  assert.strictEqual(s.canUndo(), false);
  assert.strictEqual(s.canRedo(), false);
  assert.strictEqual(s.getProject().id, "switched");
  assert.strictEqual(s.getMapSpawn().level, null);
  assert.deepStrictEqual(s.getMapSpawn().spawns, []);
});

// ---------------- selection ----------------

check("default selection", () => {
  const s = mkStore();
  assert.deepStrictEqual(s.getSelection(), { activeId: null, ids: [], mode: "translate", kind: null });
});

check("select sets ids/active/mode and returns selection", () => {
  const s = mkStore();
  const sel = s.select(["a", "b"], { active: "a", mode: "scale" });
  assert.deepStrictEqual(sel, { activeId: "a", ids: ["a", "b"], mode: "scale", kind: null });
  assert.deepStrictEqual(s.getSelection(), sel);
});

check("select without active defaults to last id", () => {
  const s = mkStore();
  assert.deepStrictEqual(s.select(["a", "b", "c"]), { activeId: "c", ids: ["a", "b", "c"], mode: "translate", kind: null });
});

check("select active not in list falls back to first id", () => {
  const s = mkStore();
  assert.deepStrictEqual(s.select(["a", "b"], { active: "missing" }), { activeId: "a", ids: ["a", "b"], mode: "translate", kind: null });
});

check("select empty list clears active", () => {
  const s = mkStore();
  s.select(["a"]);
  assert.deepStrictEqual(s.select([]), { activeId: null, ids: [], mode: "translate", kind: null });
});

check("selectOnly id", () => {
  const s = mkStore();
  assert.deepStrictEqual(s.selectOnly("solo"), { activeId: "solo", ids: ["solo"], mode: "translate", kind: null });
});

check("clearSelection", () => {
  const s = mkStore();
  s.select(["a", "b"]);
  assert.deepStrictEqual(s.clearSelection(), { activeId: null, ids: [], mode: "translate", kind: null });
});

check("setGizmoMode changes mode, no-ops on same mode, normalizes invalid", () => {
  const s = mkStore();
  assert.strictEqual(s.setGizmoMode("rotate"), "rotate");
  assert.strictEqual(s.getSelection().mode, "rotate");
  assert.strictEqual(s.setGizmoMode("rotate"), "rotate"); // same mode: no change
  assert.strictEqual(s.setGizmoMode("bogus"), "translate");
  assert.strictEqual(s.getSelection().mode, "translate");
});

check("selection mode persists across project switch", () => {
  const s = mkStore();
  s.select(["x"], { mode: "place" });
  s.setProject("switched");
  assert.strictEqual(s.getSelection().mode, "place");
});

// ---------------- selection: kind ----------------

check("select stores kind on the selection", () => {
  const s = mkStore();
  const sel = s.select(["a", "b"], { active: "a", mode: "scale", kind: "placed" });
  assert.deepStrictEqual(sel, { activeId: "a", ids: ["a", "b"], mode: "scale", kind: "placed" });
  assert.deepStrictEqual(s.getSelection(), { activeId: "a", ids: ["a", "b"], mode: "scale", kind: "placed" });
});

check("select defaults kind to null when omitted", () => {
  const s = mkStore();
  assert.deepStrictEqual(s.select(["a", "b"], { active: "a" }), { activeId: "a", ids: ["a", "b"], mode: "translate", kind: null });
});

check("select empty list clears kind", () => {
  const s = mkStore();
  s.select(["a"], { kind: "ltx" });
  assert.deepStrictEqual(s.select([]), { activeId: null, ids: [], mode: "translate", kind: null });
});

check("selectOnly preserves kind", () => {
  const s = mkStore();
  s.select(["a"], { kind: "asset" });
  assert.deepStrictEqual(s.selectOnly("b"), { activeId: "b", ids: ["b"], mode: "translate", kind: "asset" });
});

check("project switch resets kind", () => {
  const s = mkStore();
  s.select(["a"], { kind: "quest" });
  s.setProject("switched");
  assert.deepStrictEqual(s.getSelection(), { activeId: null, ids: [], mode: "translate", kind: null });
});

// ---------------- undo / redo ----------------

check("push records entry, canUndo true, canRedo false", () => {
  const s = mkStore();
  assert.strictEqual(s.push({ label: "place box", undo: () => {}, redo: () => {} }), `stamp-1000000`);
  assert.strictEqual(s.canUndo(), true);
  assert.strictEqual(s.canRedo(), false);
  assert.deepStrictEqual(s.getState().history, { undoCount: 1, redoCount: 0, undoLabel: "place box", redoLabel: null });
});

check("undo reverts and redo reapplies with correct callbacks (round-trip)", () => {
  const s = mkStore();
  const log = [];
  s.push({ label: "place box", undo: () => log.push("revert"), redo: () => log.push("re-apply") });
  assert.deepStrictEqual(s.undo(), { ok: true, label: "place box" });
  assert.deepStrictEqual(log, ["revert"]);
  assert.strictEqual(s.canUndo(), false);
  assert.strictEqual(s.canRedo(), true);
  assert.deepStrictEqual(s.redo(), { ok: true, label: "place box" });
  assert.deepStrictEqual(log, ["revert", "re-apply"]);
  assert.strictEqual(s.canUndo(), true);
  assert.strictEqual(s.canRedo(), false);
});

check("undo/redo on empty stacks report empty", () => {
  const s = mkStore();
  assert.deepStrictEqual(s.undo(), { ok: false, reason: "empty" });
  assert.deepStrictEqual(s.redo(), { ok: false, reason: "empty" });
  assert.strictEqual(s.canUndo(), false);
  assert.strictEqual(s.canRedo(), false);
});

check("new edit after undo clears the redo stack", () => {
  const s = mkStore();
  s.push({ label: "one", undo: () => {}, redo: () => {} });
  s.push({ label: "two", undo: () => {}, redo: () => {} });
  assert.deepStrictEqual(s.undo(), { ok: true, label: "two" });
  assert.strictEqual(s.canRedo(), true);
  s.push({ label: "three", undo: () => {}, redo: () => {} });
  assert.strictEqual(s.canRedo(), false);
  assert.strictEqual(s.getState().history.undoLabel, "three");
});

check("undo limit trims oldest entries", () => {
  const s = mkStore({ undoLimit: 2 });
  s.push({ label: "e1", undo: () => {}, redo: () => {} });
  s.push({ label: "e2", undo: () => {}, redo: () => {} });
  s.push({ label: "e3", undo: () => {}, redo: () => {} });
  assert.strictEqual(s.getState().history.undoCount, 2);
  assert.deepStrictEqual(s.getState().history.undoLabel, "e3");
});

check("re-entrant undo while busy is rejected (busy)", () => {
  const s = mkStore();
  const inner = [];
  s.push({ label: "a", undo: () => {}, redo: () => {} });
  s.push({ label: "b", undo: () => { inner.push(s.undo()); }, redo: () => {} });
  assert.deepStrictEqual(s.undo(), { ok: true, label: "b" });
  assert.deepStrictEqual(inner, [{ ok: false, reason: "busy" }]);
  assert.strictEqual(s.canUndo(), true);
  assert.deepStrictEqual(s.undo(), { ok: true, label: "a" });
  assert.deepStrictEqual(s.undo(), { ok: false, reason: "empty" });
});

check("throwing undo keeps the entry and reports error", () => {
  const s = mkStore();
  s.push({ label: "boom", undo: () => { throw new Error("kaboom"); }, redo: () => {} });
  const r = s.undo();
  assert.deepStrictEqual([r.ok, r.reason], [false, "error"]);
  assert.match(String(r.message), /kaboom/);
  assert.strictEqual(s.canUndo(), true); // entry kept on the stack
  const r2 = s.undo();
  assert.deepStrictEqual([r2.ok, r2.reason], [false, "error"]);
  assert.strictEqual(s.canRedo(), false);
});

check("push validates entry, label, undo and redo", () => {
  const s = mkStore();
  assert.throws(() => s.push(null), /entry must be an object/);
  assert.throws(() => s.push({}), /entry.label required/);
  assert.throws(() => s.push({ label: "" }), /entry.label required/);
  assert.throws(() => s.push({ label: "x", undo: "nope" }), /entry.undo must be a function/);
  assert.throws(() => s.push({ label: "x", redo: 42 }), /entry.redo must be a function/);
  assert.strictEqual(s.canUndo(), false); // nothing recorded after failed pushes
});

check("push returns custom id and stamps timestamp", () => {
  const s = mkStore();
  assert.match(s.push({ label: "h1", undo: () => {}, redo: () => {} }), /^stamp-1000000$/);
  assert.strictEqual(s.push({ id: "custom-1", label: "h2", undo: () => {}, redo: () => {} }), "custom-1");
});

check("history counts and labels in getState after undo/redo", () => {
  const s = mkStore();
  s.push({ label: "first", undo: () => {}, redo: () => {} });
  s.push({ label: "second", undo: () => {}, redo: () => {} });
  assert.deepStrictEqual(s.getState().history, { undoCount: 2, redoCount: 0, undoLabel: "second", redoLabel: null });
  s.undo();
  assert.deepStrictEqual(s.getState().history, { undoCount: 1, redoCount: 1, undoLabel: "first", redoLabel: "second" });
  s.redo();
  assert.deepStrictEqual(s.getState().history, { undoCount: 2, redoCount: 0, undoLabel: "second", redoLabel: null });
});

check("clearHistory empties both stacks and emits clear", () => {
  const s = mkStore();
  const events = [];
  s.subscribe((topic, payload) => events.push([topic, payload.action]));
  s.push({ label: "x", undo: () => {}, redo: () => {} });
  s.clearHistory();
  assert.strictEqual(s.canUndo(), false);
  assert.strictEqual(s.canRedo(), false);
  assert.deepStrictEqual(events, [["history", "push"], ["history", "clear"]]);
});

// ---------------- notifications ----------------

check("notify adds entry newest-first and returns id", () => {
  const s = mkStore();
  const id = s.notify({ level: "warn", message: "Spawn placed." });
  assert.match(id, /^note-\d+-\d+$/);
  const notes = s.getNotifications();
  assert.strictEqual(notes.length, 1);
  assert.deepStrictEqual(notes[0], {
    id, level: "warn", message: "Spawn placed.", persistent: false, ttl: null, timestamp: 1000000,
  });
});

check("notify defaults level to info", () => {
  const s = mkStore();
  s.notify({ message: "hi" });
  assert.strictEqual(s.getNotifications()[0].level, "info");
});

check("notify requires options and a non-empty message", () => {
  const s = mkStore();
  assert.throws(() => s.notify(null), /options required/);
  assert.throws(() => s.notify({}), /options.message required/);
  assert.throws(() => s.notify({ message: "" }), /options.message required/);
  assert.throws(() => s.notify({ message: null }), /options.message required/);
  assert.throws(() => s.notify({ message: undefined }), /options.message required/);
});

check("notify persistent and ttl options", () => {
  let t = 5000;
  const s = createStudioStore({ now: () => t });
  const id = s.notify({ level: "error", message: "boom", persistent: true, ttl: 5000 });
  const n = s.getNotifications()[0];
  assert.strictEqual(n.id, `note-1-${t}`);
  assert.strictEqual(n.persistent, true);
  assert.strictEqual(n.ttl, 5000);
  assert.strictEqual(n.timestamp, t);
  assert.strictEqual(n.level, "error");
});

check("dismiss removes by id and returns true/false", () => {
  const s = mkStore();
  const id = s.notify({ message: "dismiss me" });
  assert.strictEqual(s.dismiss(id), true);
  assert.strictEqual(s.getNotifications().length, 0);
  assert.strictEqual(s.dismiss(id), false); // already gone
  assert.strictEqual(s.dismiss(null), false);
  assert.strictEqual(s.dismiss(undefined), false);
});

check("clearNotifications returns count and emits only when non-empty", () => {
  const s = mkStore();
  const events = [];
  s.subscribe((topic, payload) => events.push([topic, payload.action]));
  s.notify({ message: "a" });
  s.notify({ message: "b" });
  assert.strictEqual(s.clearNotifications(), 2);
  assert.strictEqual(s.getNotifications().length, 0);
  assert.deepStrictEqual(events, [["notification", "add"], ["notification", "add"], ["notification", "clear"]]);
  assert.strictEqual(s.clearNotifications(), 0); // empty: no emit, returns 0
  assert.deepStrictEqual(events, [["notification", "add"], ["notification", "add"], ["notification", "clear"]]);
});

check("maxNotifications trims oldest, newest-first order", () => {
  const s = createStudioStore({ maxNotifications: 2, now: () => 1 });
  s.notify({ message: "oldest" });
  s.notify({ message: "mid" });
  s.notify({ message: "newest" });
  const notes = s.getNotifications();
  assert.strictEqual(notes.length, 2);
  assert.deepStrictEqual(notes.map((n) => n.message), ["newest", "mid"]);
});

check("notify timestamp advances with now", () => {
  let clock = 1000000;
  const s = createStudioStore({ now: () => clock });
  s.notify({ message: "first" });
  clock += 100;
  s.notify({ message: "second" });
  // getNotifications() is newest-first (unshift).
  assert.deepStrictEqual(s.getNotifications().map((n) => n.timestamp), [1000100, 1000000]);
});

// ---------------- subscribe / emit ----------------

check("subscribe calls listener with topic and payload on each mutation", () => {
  const s = mkStore();
  const events = [];
  s.subscribe((topic, payload) => events.push([topic, payload]));
  s.setProject("p1");
  s.select(["a"], { mode: "rotate" });
  s.push({ label: "h", undo: () => {}, redo: () => {} });
  s.notify({ message: "n" });
  assert.deepStrictEqual(events.map((e) => e[0]), ["project", "mapSpawn", "selection", "history", "notification"]);
  assert.strictEqual(events[0][1].project.id, "p1");
  assert.strictEqual(events[0][1].previous, "default");
  assert.strictEqual(events[2][1].selection.activeId, "a");
  assert.strictEqual(events[3][1].action, "push");
  assert.strictEqual(events[4][1].action, "add");
  assert.strictEqual(events[4][1].notifications.length, 1);
});

check("unsubscribe stops further events", () => {
  const s = mkStore();
  const events = [];
  const unsub = s.subscribe((topic) => events.push(topic));
  s.setProject("p1");
  unsub();
  s.setProject("p2");
  assert.deepStrictEqual(events, ["project", "mapSpawn"]);
});

check("subscribe requires a function", () => {
  const s = mkStore();
  assert.throws(() => s.subscribe("nope"), /listener required/);
});

check("a throwing listener does not prevent other listeners", () => {
  const s = mkStore();
  const events = [];
  s.subscribe(() => { throw new Error("boom listener"); });
  s.subscribe((topic) => events.push(topic));
  s.setProject("p1");
  assert.deepStrictEqual(events, ["project", "mapSpawn"]);
});

check("each store owns independent module-level state", () => {
  const a = mkStore();
  const b = mkStore();
  a.setProject("proj-a");
  a.notify({ message: "a-note" });
  assert.strictEqual(b.getProject().id, "default");
  assert.strictEqual(b.getNotifications().length, 0);
  assert.strictEqual(a.getProject().id, "proj-a");
  assert.strictEqual(a.getNotifications().length, 1);
});

check("syncMapSpawn mirrors live spawn selection", () => {
  const s = mkStore();
  const spawns = [{ name: "a" }];
  const out = s.syncMapSpawn({
    level: "l01_escape",
    spawns,
    selectedIndex: 2,
    spawnGroup: { tag: "g" },
    spawnOgfGroup: { tag: "ogf" },
  });
  assert.strictEqual(out.level, "l01_escape");
  assert.strictEqual(out.selectedIndex, 2);
  assert.strictEqual(out.spawns.length, 1);
  assert.strictEqual(out.spawnGroup.tag, "g");
  const events = [];
  s.subscribe((topic) => events.push(topic));
  s.syncMapSpawn({ selectedIndex: 0 });
  assert.deepStrictEqual(events, ["mapSpawn"]);
});

check("getState returns the full shape", () => {
  const s = mkStore();
  s.setProject("prj", { generation: 3 });
  s.select(["x", "y"], { active: "x", mode: "scale" });
  s.push({ label: "h1", undo: () => {}, redo: () => {} });
  s.notify({ level: "info", message: "n1" });
  s.syncMapSpawn({ level: "l01", spawns: [], selectedIndex: -1 });
  const st = s.getState();
  assert.deepStrictEqual(st.project, { id: "prj", generation: 3, loadedAt: null, dirty: false });
  assert.ok(st.mapSpawn);
  assert.deepStrictEqual(st.selection, { activeId: "x", ids: ["x", "y"], mode: "scale", kind: null });
  assert.deepStrictEqual(st.history, { undoCount: 1, redoCount: 0, undoLabel: "h1", redoLabel: null });
  assert.strictEqual(st.notifications.length, 1);
  assert.strictEqual(st.notifications[0].message, "n1");
  // getState returns copies, not live references
  st.notifications.push({ id: "fake" });
  assert.strictEqual(s.getNotifications().length, 1);
});

if (failed === 0) {
  console.log(`STORE_NODE_TESTS_PASS ${passed}`);
} else {
  console.error(`STORE_NODE_TESTS_FAILED ${failed}/${passed + failed}`);
  process.exit(1);
}
