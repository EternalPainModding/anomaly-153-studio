/* Node logic tests for frontend/modules/input_validation.js (M2.3 slice 3).
 *
 * Pure input sanitizers/validators extracted from frontend/studio_pro_tabs.js,
 * executed for real under Node — not string-matched. Run directly:
 * `node tests/m23_input_validation_node_test.js`
 * Exits non-zero on any failed assertion. */
"use strict";
const assert = require("assert");
const {
  cameraBookmarkSanitizeList,
  cameraBookmarkValidateName,
  cameraBookmarkLoad,
  cameraBookmarkSave,
  modArchiveSanitizeName,
  modArchiveSanitizeVersion,
  modArchiveValidateInput,
} = require("../frontend/modules/input_validation.js");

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

// ---------------- cameraBookmarkSanitizeList ----------------

check("non-array input returns empty list", () => {
  assert.deepStrictEqual(cameraBookmarkSanitizeList(null), []);
  assert.deepStrictEqual(cameraBookmarkSanitizeList("nope"), []);
  assert.deepStrictEqual(cameraBookmarkSanitizeList(42), []);
});

check("valid bookmark entries pass through with copied vectors", () => {
  const pos = [1, 2, 3];
  const target = [4, 5, 6];
  const out = cameraBookmarkSanitizeList([{ name: "View 1", pos, target }]);
  assert.deepStrictEqual(out, [{ name: "View 1", pos: [1, 2, 3], target: [4, 5, 6] }]);
  // input vectors are not aliased
  pos[0] = 999;
  assert.deepStrictEqual(out[0].pos, [1, 2, 3]);
});

check("entries with missing/empty/duplicate names are dropped", () => {
  const out = cameraBookmarkSanitizeList([
    { name: "  ", pos: [0, 0, 0], target: [0, 0, 0] },   // empty after trim
    { pos: [0, 0, 0], target: [0, 0, 0] },                // no name
    { name: "dup", pos: [0, 0, 0], target: [0, 0, 0] },   // first occurrence kept
    { name: "DUP", pos: [1, 1, 1], target: [1, 1, 1] },   // duplicate (case-insensitive) dropped
    { name: "ok", pos: [0, 0, 0], target: [0, 0, 0] },
  ]);
  assert.deepStrictEqual(out, [
    { name: "dup", pos: [0, 0, 0], target: [0, 0, 0] },
    { name: "ok", pos: [0, 0, 0], target: [0, 0, 0] },
  ]);
});

check("entries with non-finite or wrong-size vectors are dropped", () => {
  const out = cameraBookmarkSanitizeList([
    { name: "a", pos: [0, 0, NaN], target: [0, 0, 0] },
    { name: "b", pos: [0, 0], target: [0, 0, 0] },       // size 2
    { name: "c", pos: [0, 0, 0], target: [Infinity, 0, 0] },
    { name: "d", pos: [0, 0, 0], target: [0, 0, 0] },
  ]);
  assert.deepStrictEqual(out, [{ name: "d", pos: [0, 0, 0], target: [0, 0, 0] }]);
});

check("name whitespace is collapsed and length capped at 80", () => {
  const out = cameraBookmarkSanitizeList([
    { name: "a  b   c", pos: [0, 0, 0], target: [0, 0, 0] },
    { name: "x".repeat(81), pos: [0, 0, 0], target: [0, 0, 0] },
    { name: "y".repeat(80), pos: [0, 0, 0], target: [0, 0, 0] },
  ]);
  assert.deepStrictEqual(out.map((b) => b.name), ["a b c", "y".repeat(80)]);
});

check("result is capped at 100 entries", () => {
  const many = Array.from({ length: 150 }, (_, i) => ({
    name: `View ${i}`, pos: [i, 0, 0], target: [0, 0, 0],
  }));
  assert.strictEqual(cameraBookmarkSanitizeList(many).length, 100);
});

// ---------------- cameraBookmarkValidateName ----------------

check("empty or whitespace-only name is rejected", () => {
  for (const raw of ["", "   "]) {
    const res = cameraBookmarkValidateName(raw);
    assert.strictEqual(res.ok, false);
    assert.match(res.error, /empty/);
  }
});

check("name longer than 80 chars is rejected", () => {
  const res = cameraBookmarkValidateName("x".repeat(81));
  assert.strictEqual(res.ok, false);
  assert.match(res.error, /81 characters \(max 80\)/);
});

check("duplicate names (case-insensitive) are rejected", () => {
  const res = cameraBookmarkValidateName("View 1", ["view 1", "Other"]);
  assert.strictEqual(res.ok, false);
  assert.match(res.error, /already exists/);
});

check("at cap of 100 existing bookmarks is rejected", () => {
  const res = cameraBookmarkValidateName("new one", Array.from({ length: 100 }, (_, i) => `b${i}`));
  assert.strictEqual(res.ok, false);
  assert.match(res.error, /Already 100/);
});

check("valid name passes through collapsed", () => {
  const res = cameraBookmarkValidateName("  My View   ", []);
  assert.deepStrictEqual(res, { ok: true, name: "My View" });
});

// ---------------- cameraBookmarkLoad / cameraBookmarkSave ----------------

function makeStorage(initial) {
  const map = new Map(initial ? Object.entries(initial) : []);
  return {
    getItem(k) { return map.has(k) ? map.get(k) : null; },
    setItem(k, v) { map.set(k, String(v)); },
  };
}

check("cameraBookmarkLoad with null/undefined storage returns []", () => {
  assert.deepStrictEqual(cameraBookmarkLoad(null), []);
  assert.deepStrictEqual(cameraBookmarkLoad(undefined), []);
});

check("cameraBookmarkSave with null storage returns false", () => {
  assert.strictEqual(cameraBookmarkSave(null, [{ name: "a", pos: [0, 0, 0], target: [0, 0, 0] }]), false);
});

check("cameraBookmarkLoad reads, sanitizes and copies vectors from storage", () => {
  const storage = makeStorage({
    "anomaly_cam_bookmarks_v1": JSON.stringify([
      { name: "View 1", pos: [1, 2, 3], target: [4, 5, 6] },
      { name: "  ", pos: [0, 0, 0], target: [0, 0, 0] },          // dropped (empty name)
      { name: "View 2", pos: [0, 0, NaN], target: [0, 0, 0] },    // dropped (non-finite)
    ]),
  });
  const out = cameraBookmarkLoad(storage);
  assert.deepStrictEqual(out, [{ name: "View 1", pos: [1, 2, 3], target: [4, 5, 6] }]);
});

check("cameraBookmarkLoad on corrupt JSON returns [] and never throws", () => {
  const storage = makeStorage({ "anomaly_cam_bookmarks_v1": "{not json" });
  assert.deepStrictEqual(cameraBookmarkLoad(storage), []);
});

check("cameraBookmarkLoad on missing key returns []", () => {
  assert.deepStrictEqual(cameraBookmarkLoad(makeStorage()), []);
});

check("cameraBookmarkSave then cameraBookmarkLoad round-trips exactly", () => {
  const bookmarks = [
    { name: "View A", pos: [10, 20, 30], target: [40, 50, 60] },
    { name: "View B", pos: [7, 8, 9], target: [1, 2, 3] },
  ];
  const storage = makeStorage();
  assert.strictEqual(cameraBookmarkSave(storage, bookmarks), true);
  const loaded = cameraBookmarkLoad(storage);
  assert.deepStrictEqual(loaded, bookmarks);
  // stored payload is the sanitized JSON
  assert.strictEqual(storage.getItem("anomaly_cam_bookmarks_v1"),
    JSON.stringify(bookmarks));
});

check("cameraBookmarkSave on a throwing storage returns false and never throws", () => {
  const storage = {
    getItem() { return null; },
    setItem() { throw new Error("QuotaExceededError"); },
  };
  assert.strictEqual(cameraBookmarkSave(storage, [{ name: "a", pos: [0, 0, 0], target: [0, 0, 0] }]), false);
});

// ---------------- modArchiveSanitizeName ----------------

check("modArchiveSanitizeName keeps alnum/underscore/hyphen", () => {
  assert.strictEqual(modArchiveSanitizeName("My Mod v1!"), "My_Mod_v1");
  assert.strictEqual(modArchiveSanitizeName("__lead__trail__"), "lead__trail");
  assert.strictEqual(modArchiveSanitizeName("ok_name-1"), "ok_name-1");
  assert.strictEqual(modArchiveSanitizeName(""), "");
  assert.strictEqual(modArchiveSanitizeName(null), "");
});

// ---------------- modArchiveSanitizeVersion ----------------

check("modArchiveSanitizeVersion fallback and path stripping", () => {
  assert.strictEqual(modArchiveSanitizeVersion(null), "1.0.0");
  assert.strictEqual(modArchiveSanitizeVersion(""), "1.0.0");
  assert.strictEqual(modArchiveSanitizeVersion("../../../etc/passwd"), "passwd");
  assert.strictEqual(modArchiveSanitizeVersion("1.0.0"), "1.0.0");
  assert.strictEqual(modArchiveSanitizeVersion("v1.2-beta_3"), "v1.2-beta_3");
});

check("version longer than 128 chars is truncated", () => {
  const res = modArchiveSanitizeVersion("x".repeat(200));
  assert.strictEqual(res.length, 128);
});

// ---------------- modArchiveValidateInput ----------------

check("empty name is rejected", () => {
  const res = modArchiveValidateInput("", "1.0.0", "EternalPain");
  assert.strictEqual(res.ok, false);
  assert.match(res.error, /empty/);
});

check("name over 128 chars is rejected", () => {
  const res = modArchiveValidateInput("x".repeat(129), "1.0.0", "EternalPain");
  assert.strictEqual(res.ok, false);
  assert.match(res.error, /129 characters \(backend max 128\)/);
});

check("author over 4096 chars is rejected", () => {
  const res = modArchiveValidateInput("Mod", "1.0.0", "x".repeat(5000));
  assert.strictEqual(res.ok, false);
  assert.match(res.error, /5000 characters \(backend max 4096\)/);
});

check("valid input returns exact export shape", () => {
  const res = modArchiveValidateInput("My Mod", "1.0.0", "EternalPain");
  assert.strictEqual(res.ok, true);
  assert.strictEqual(res.modName, "My Mod");
  assert.strictEqual(res.safeName, "My_Mod");
  assert.strictEqual(res.version, "1.0.0");
  assert.strictEqual(res.author, "EternalPain");
  assert.strictEqual(res.zipFilename, "My_Mod_v1.0.0.zip");
  assert.strictEqual(res.sanitized, true);
  assert.strictEqual(res.authorDefaulted, false);
});

check("empty author defaults without failing", () => {
  const res = modArchiveValidateInput("Mod", null, "");
  assert.strictEqual(res.ok, true);
  assert.strictEqual(res.author, "");
  assert.strictEqual(res.authorDefaulted, true);
  assert.strictEqual(res.zipFilename, "Mod_v1.0.0.zip");
});

if (failed === 0) {
  console.log(`INPUT_VALIDATION_NODE_TESTS_PASS ${passed}`);
} else {
  console.error(`INPUT_VALIDATION_NODE_TESTS_FAILED ${failed}/${passed + failed}`);
  process.exit(1);
}
