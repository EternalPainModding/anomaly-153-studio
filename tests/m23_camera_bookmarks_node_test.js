/* Node logic tests for frontend/modules/camera_bookmarks.js (M2.3 slice 13).
 *
 * Camera bookmarks is a plain ES module: all browser access goes through
 * injected getters/callbacks, so load/save/delete/apply/dropdown behaviour
 * runs for real under Node with a fake window + storage, not string-matched.
 *   `node tests/m23_camera_bookmarks_node_test.js`
 * Exits non-zero on any failed assertion.
 */
"use strict";
const assert = require("assert");

class FakeVector3 {
  constructor(x = 0, y = 0, z = 0) { this.x = x; this.y = y; this.z = z; }
  set(x, y, z) { this.x = x; this.y = y; this.z = z; return this; }
}

function makeStorage(initial = {}) {
  const store = { ...initial };
  return {
    getItem(k) { return k in store ? String(store[k]) : null; },
    setItem(k, v) { store[k] = String(v); },
  };
}

function makeThrowingStorage() {
  return {
    getItem() { throw new Error("storage blocked"); },
    setItem() { throw new Error("storage blocked"); },
  };
}

const toasts = [];

let camera = { position: new FakeVector3() };
let ctrl = { target: new FakeVector3(), update() { ctrl.updated = true; } };
ctrl.updated = false;

function reset() {
  toasts.length = 0;
  camera = { position: new FakeVector3() };
  ctrl = { target: new FakeVector3(), update() { ctrl.updated = true; } };
  ctrl.updated = false;
}

function toastCapture(msg, isWarn) {
  toasts.push([msg, isWarn]);
}

global.window = {
  addEventListener() {},
  removeEventListener() {},
  THREE: { Vector3: FakeVector3 },
};
global.document = {
  getElementById() { return null; },
};
global.window.document = global.document;

const { createStudioCameraBookmarks } = require("../frontend/modules/camera_bookmarks.js");

let passed = 0;
let failed = 0;
let _chain = Promise.resolve();
function check(name, fn) {
  _chain = _chain.then(async () => {
    try {
      await fn();
      passed += 1;
      console.log(`ok - ${name}`);
    } catch (err) {
      failed += 1;
      console.error(`FAIL - ${name}: ${err && err.stack ? err.stack : String(err)}`);
    }
  });
}

check("factory exposes full camera-bookmark API + window registration", () => {
  reset();
  const cb = createStudioCameraBookmarks({
    storage: makeStorage(),
    getCamera: () => camera,
    getControls: () => ctrl,
    toast: toastCapture,
  });
  for (const m of ["load", "getBookmarks", "save", "deleteSelected", "deleteByIndex", "applySelected", "applyByIndex", "refreshDropdown", "dispose"]) {
    assert.strictEqual(typeof cb[m], "function", m);
  }
  assert.strictEqual(typeof global.window.createStudioCameraBookmarks, "function");
});

check("load with null storage returns [] and never throws", () => {
  reset();
  const cb = createStudioCameraBookmarks({
    storage: null,
    getCamera: () => camera,
    getControls: () => ctrl,
  });
  assert.deepStrictEqual(cb.load(), []);
  assert.deepStrictEqual(cb.getBookmarks(), []);
});

check("load on corrupt JSON returns [] and never throws", () => {
  reset();
  const st = makeStorage({ "anomaly_cam_bookmarks_v1": "{not json" });
  const cb = createStudioCameraBookmarks({
    storage: st,
    getCamera: () => camera,
    getControls: () => ctrl,
  });
  assert.deepStrictEqual(cb.load(), []);
});

check("load round-trips sanitized bookmarks from storage", () => {
  reset();
  const st = makeStorage({ "anomaly_cam_bookmarks_v1": JSON.stringify([{ name: "View 1", pos: [1, 2, 3], target: [4, 5, 6] }]) });
  const cb = createStudioCameraBookmarks({
    storage: st,
    getCamera: () => camera,
    getControls: () => ctrl,
  });
  cb.load();
  assert.deepStrictEqual(cb.getBookmarks(), [{ name: "View 1", pos: [1, 2, 3], target: [4, 5, 6] }]);
});

check("save with no camera/controls returns false and toasts warn", () => {
  reset();
  const cb = createStudioCameraBookmarks({
    storage: makeStorage(),
    getCamera: () => null,
    getControls: () => ctrl,
    toast: toastCapture,
  });
  assert.strictEqual(cb.save("My View"), false);
  assert.strictEqual(toasts.length, 1);
  assert.strictEqual(toasts[0][1], true);
  assert.ok(toasts[0][0].includes("not ready yet"));
});

check("save persists a bookmark with camera pos + target", () => {
  reset();
  camera.position.set(10, 20, 30);
  ctrl.target.set(40, 50, 60);
  const st = makeStorage();
  const cb = createStudioCameraBookmarks({
    storage: st,
    getCamera: () => camera,
    getControls: () => ctrl,
    toast: toastCapture,
  });
  assert.strictEqual(cb.save("My View"), true);
  const loaded = cb.getBookmarks();
  assert.strictEqual(loaded.length, 1);
  assert.deepStrictEqual(loaded[0].name, "My View");
  assert.deepStrictEqual(loaded[0].pos, [10, 20, 30]);
  assert.deepStrictEqual(loaded[0].target, [40, 50, 60]);
  assert.strictEqual(st.getItem("anomaly_cam_bookmarks_v1"), JSON.stringify([{ name: "My View", pos: [10, 20, 30], target: [40, 50, 60] }]));
  assert.strictEqual(toasts.length, 1);
  assert.ok(toasts[0][0].includes("saved (1 total"));
  assert.strictEqual(toasts[0][1], false);
});

check("save rejects empty name", () => {
  reset();
  camera.position.set(0, 0, 0);
  ctrl.target.set(0, 0, 0);
  const st = makeStorage();
  const cb = createStudioCameraBookmarks({
    storage: st,
    getCamera: () => camera,
    getControls: () => ctrl,
    toast: toastCapture,
  });
  assert.strictEqual(cb.save(""), false);
  assert.strictEqual(cb.getBookmarks().length, 0);
  assert.strictEqual(st.getItem("anomaly_cam_bookmarks_v1"), null);
  assert.strictEqual(toasts.length, 1);
  assert.ok(toasts[0][0].includes("empty"));
  assert.strictEqual(toasts[0][1], true);
});

check("save rejects duplicate name (case-insensitive)", () => {
  reset();
  camera.position.set(0, 0, 0);
  ctrl.target.set(0, 0, 0);
  const st = makeStorage();
  const cb = createStudioCameraBookmarks({
    storage: st,
    getCamera: () => camera,
    getControls: () => ctrl,
    toast: toastCapture,
  });
  assert.strictEqual(cb.save("View 1"), true);
  toasts.length = 0;
  assert.strictEqual(cb.save("VIEW 1"), false);
  assert.strictEqual(cb.getBookmarks().length, 1);
  assert.strictEqual(toasts.length, 1);
  assert.ok(toasts[0][0].includes("already exists"));
  assert.strictEqual(toasts[0][1], true);
});

check("save on throwing storage returns false and never throws", () => {
  reset();
  camera.position.set(0, 0, 0);
  ctrl.target.set(0, 0, 0);
  const cb = createStudioCameraBookmarks({
    storage: makeThrowingStorage(),
    getCamera: () => camera,
    getControls: () => ctrl,
    toast: toastCapture,
  });
  assert.strictEqual(cb.save("x"), false);
  assert.strictEqual(toasts.length, 1);
  assert.ok(toasts[0][0].includes("session only"));
  assert.strictEqual(toasts[0][1], true);
});

check("deleteSelected with no selection returns false and toasts warn", () => {
  reset();
  const st = makeStorage({ "anomaly_cam_bookmarks_v1": JSON.stringify([{ name: "A", pos: [0, 0, 0], target: [0, 0, 0] }]) });
  const select = { value: "", innerHTML: "" };
  const deleteBtn = { disabled: false };
  const cb = createStudioCameraBookmarks({
    storage: st,
    getCamera: () => camera,
    getControls: () => ctrl,
    getElements: () => ({ select, deleteBtn }),
    toast: toastCapture,
  });
  assert.strictEqual(cb.deleteSelected(), false);
  assert.strictEqual(toasts.length, 1);
  assert.strictEqual(toasts[0][1], true);
  assert.ok(toasts[0][0].includes("select one"));
  assert.strictEqual(cb.getBookmarks().length, 1);
});

check("deleteSelected removes the selected bookmark and persists", () => {
  reset();
  const st = makeStorage({ "anomaly_cam_bookmarks_v1": JSON.stringify([{ name: "A", pos: [0, 0, 0], target: [0, 0, 0] }, { name: "B", pos: [1, 1, 1], target: [2, 2, 2] }]) });
  const select = { value: "1", innerHTML: "" };
  const deleteBtn = { disabled: false };
  const cb = createStudioCameraBookmarks({
    storage: st,
    getCamera: () => camera,
    getControls: () => ctrl,
    getElements: () => ({ select, deleteBtn }),
    toast: toastCapture,
  });
  assert.strictEqual(cb.deleteSelected(), true);
  const loaded = cb.getBookmarks();
  assert.strictEqual(loaded.length, 1);
  assert.deepStrictEqual(loaded[0].name, "A");
  assert.strictEqual(st.getItem("anomaly_cam_bookmarks_v1"), JSON.stringify([{ name: "A", pos: [0, 0, 0], target: [0, 0, 0] }]));
  assert.strictEqual(toasts.length, 1);
  assert.ok(toasts[0][0].includes("deleted (1 left)"));
  assert.strictEqual(toasts[0][1], false);
});

check("applySelected moves camera + controls to the selected bookmark", () => {
  reset();
  const st = makeStorage({ "anomaly_cam_bookmarks_v1": JSON.stringify([{ name: "A", pos: [10, 20, 30], target: [40, 50, 60] }]) });
  const select = { value: "0", innerHTML: "" };
  const deleteBtn = { disabled: false };
  const cb = createStudioCameraBookmarks({
    storage: st,
    getCamera: () => camera,
    getControls: () => ctrl,
    getElements: () => ({ select, deleteBtn }),
    toast: toastCapture,
  });
  assert.strictEqual(cb.applySelected(), true);
  assert.strictEqual(camera.position.x, 10);
  assert.strictEqual(camera.position.y, 20);
  assert.strictEqual(camera.position.z, 30);
  assert.strictEqual(ctrl.target.x, 40);
  assert.strictEqual(ctrl.target.y, 50);
  assert.strictEqual(ctrl.target.z, 60);
  assert.strictEqual(ctrl.updated, true);
});

check("applySelected with no selection returns false", () => {
  reset();
  const select = { value: "", innerHTML: "" };
  const deleteBtn = { disabled: false };
  const cb = createStudioCameraBookmarks({
    storage: makeStorage(),
    getCamera: () => camera,
    getControls: () => ctrl,
    getElements: () => ({ select, deleteBtn }),
    toast: toastCapture,
  });
  assert.strictEqual(cb.applySelected(), false);
});

check("refreshDropdown builds option list and escapeHtml-escaped names", () => {
  reset();
  const select = { innerHTML: "", value: "" };
  const deleteBtn = { disabled: false };
  const cb = createStudioCameraBookmarks({
    storage: makeStorage(),
    getCamera: () => camera,
    getControls: () => ctrl,
    getElements: () => ({ select, deleteBtn }),
    toast: toastCapture,
  });
  cb.refreshDropdown();
  assert.ok(select.innerHTML.includes("Camera bookmarks (0)..."));
  assert.strictEqual(deleteBtn.disabled, true);

  const st2 = makeStorage({ "anomaly_cam_bookmarks_v1": JSON.stringify([{ name: "A <b>bold</b>", pos: [0, 0, 0], target: [0, 0, 0] }]) });
  const select2 = { innerHTML: "", value: "0" };
  const deleteBtn2 = { disabled: true };
  const cb2 = createStudioCameraBookmarks({
    storage: st2,
    getCamera: () => camera,
    getControls: () => ctrl,
    getElements: () => ({ select: select2, deleteBtn: deleteBtn2 }),
    toast: toastCapture,
  });
  cb2.refreshDropdown();
  assert.ok(select2.innerHTML.includes("Camera bookmarks (1)..."));
  assert.ok(select2.innerHTML.includes('<option value="0">A &lt;b&gt;bold&lt;/b&gt;</option>'));
  assert.strictEqual(deleteBtn2.disabled, false);
});

check("getBookmarks returns a copy (mutation-safe)", () => {
  reset();
  camera.position.set(5, 5, 5);
  ctrl.target.set(6, 6, 6);
  const st = makeStorage();
  const cb = createStudioCameraBookmarks({
    storage: st,
    getCamera: () => camera,
    getControls: () => ctrl,
    toast: toastCapture,
  });
  cb.save("Copy Me");
  const out = cb.getBookmarks();
  out.push({ name: "intruder", pos: [9, 9, 9], target: [9, 9, 9] });
  assert.strictEqual(cb.getBookmarks().length, 1);
});

check("dispose does not throw", () => {
  reset();
  const cb = createStudioCameraBookmarks({
    storage: makeStorage(),
    getCamera: () => camera,
    getControls: () => ctrl,
    toast: toastCapture,
  });
  assert.doesNotThrow(() => cb.dispose());
});

check("applyByIndex out of range returns false", () => {
  reset();
  const st = makeStorage({ "anomaly_cam_bookmarks_v1": JSON.stringify([{ name: "A", pos: [1, 2, 3], target: [4, 5, 6] }]) });
  const cb = createStudioCameraBookmarks({
    storage: st,
    getCamera: () => camera,
    getControls: () => ctrl,
    toast: toastCapture,
  });
  assert.strictEqual(cb.applyByIndex(5), false);
  assert.strictEqual(camera.position.x, 0);
  assert.strictEqual(ctrl.updated, false);
});

check("applyByIndex moves camera + controls to the bookmark at the given index", () => {
  reset();
  const st = makeStorage({ "anomaly_cam_bookmarks_v1": JSON.stringify([
    { name: "A", pos: [10, 20, 30], target: [40, 50, 60] },
    { name: "B", pos: [100, 200, 300], target: [400, 500, 600] },
  ]) });
  const cb = createStudioCameraBookmarks({
    storage: st,
    getCamera: () => camera,
    getControls: () => ctrl,
    toast: toastCapture,
  });
  assert.strictEqual(cb.applyByIndex(1), true);
  assert.strictEqual(camera.position.x, 100);
  assert.strictEqual(camera.position.y, 200);
  assert.strictEqual(camera.position.z, 300);
  assert.strictEqual(ctrl.target.x, 400);
  assert.strictEqual(ctrl.target.y, 500);
  assert.strictEqual(ctrl.target.z, 600);
  assert.strictEqual(ctrl.updated, true);
});

check("deleteByIndex out of range returns false and warns", () => {
  reset();
  const st = makeStorage({ "anomaly_cam_bookmarks_v1": JSON.stringify([{ name: "A", pos: [0, 0, 0], target: [0, 0, 0] }]) });
  const cb = createStudioCameraBookmarks({
    storage: st,
    getCamera: () => camera,
    getControls: () => ctrl,
    toast: toastCapture,
  });
  assert.strictEqual(cb.deleteByIndex(9), false);
  assert.strictEqual(toasts.length, 1);
  assert.ok(toasts[0][1]);
  assert.ok(toasts[0][0].includes("select one"));
  assert.strictEqual(cb.getBookmarks().length, 1);
});

check("load hydrates bookmarks from storage on first getBookmarks", () => {
  reset();
  const st = makeStorage({
    anomaly_cam_bookmarks_v1: JSON.stringify([
      { name: "Spawn view", pos: [10, 20, 30], target: [0, 5, 0] },
    ]),
  });
  const cb = createStudioCameraBookmarks({
    storage: st,
    getCamera: () => camera,
    getControls: () => ctrl,
    toast: toastCapture,
  });
  cb.load();
  assert.strictEqual(cb.getBookmarks().length, 1);
  assert.strictEqual(cb.getBookmarks()[0].name, "Spawn view");
});

check("applyByIndex jumps camera and control target to stored bookmark", () => {
  reset();
  const cb = createStudioCameraBookmarks({
    storage: makeStorage(),
    getCamera: () => camera,
    getControls: () => ctrl,
    toast: toastCapture,
  });
  camera.position.set(0, 0, 0);
  ctrl.target.set(0, 1, 0);
  assert.strictEqual(cb.save("Jump here"), true);
  camera.position.set(9, 9, 9);
  ctrl.target.set(8, 8, 8);
  assert.strictEqual(cb.applyByIndex(0), true);
  assert.strictEqual(camera.position.x, 0);
  assert.strictEqual(camera.position.y, 0);
  assert.strictEqual(camera.position.z, 0);
  assert.strictEqual(ctrl.target.y, 1);
});

check("deleteByIndex removes the row at the given index and persists", () => {
  reset();
  const st = makeStorage({ "anomaly_cam_bookmarks_v1": JSON.stringify([
    { name: "A", pos: [0, 0, 0], target: [0, 0, 0] },
    { name: "B", pos: [1, 1, 1], target: [2, 2, 2] },
  ]) });
  const cb = createStudioCameraBookmarks({
    storage: st,
    getCamera: () => camera,
    getControls: () => ctrl,
    toast: toastCapture,
  });
  assert.strictEqual(cb.deleteByIndex(0), true);
  const loaded = cb.getBookmarks();
  assert.strictEqual(loaded.length, 1);
  assert.deepStrictEqual(loaded[0].name, "B");
  assert.strictEqual(st.getItem("anomaly_cam_bookmarks_v1"), JSON.stringify([{ name: "B", pos: [1, 1, 1], target: [2, 2, 2] }]));
  assert.strictEqual(toasts.length, 1);
  assert.ok(toasts[0][0].includes("deleted (1 left)"));
  assert.strictEqual(toasts[0][1], false);
});

_chain.then(() => {
  console.log(`\n${passed} passed, ${failed} failed`);
  if (failed > 0) process.exit(1);
  console.log("CAMERA_BOOKMARKS_NODE_TESTS_PASS 22");
});
