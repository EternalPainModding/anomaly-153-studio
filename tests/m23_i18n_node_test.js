/* Node logic tests for frontend/modules/i18n.js (M2.3 slice 2, EN-only).
 *
 * The module is a plain ES module with no DOM/fetch/localStorage, so its
 * dictionary + translation logic is executed for real under Node, not
 * string-matched. Run directly: `node tests/m23_i18n_node_test.js`
 * Exits non-zero on any failed assertion. */
"use strict";
const assert = require("assert");
const {
  createI18n, I18N, I18N_V010,
  coreNavTabNumbers, coreNavTabNumbersInvariant, mergedEnUiDictionary,
} = require("../frontend/modules/i18n.js");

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

// ---------------- dictionary ----------------

check("I18N exposes en branch only (EN-only UI)", () => {
  assert.ok(I18N && I18N.en);
  assert.strictEqual(I18N.en.app_title, "S.T.A.L.K.E.R. ANOMALY 1.5.3 STUDIO");
  assert.strictEqual(I18N.en.tab_map, "1. 3D Map & Spawn Editor");
  assert.strictEqual(I18N.en.btn_build_db, "Build .db0 Mod Archive Now");
  assert.ok(!I18N.ru, "I18N.ru must not exist in EN-only build");
});

check("every data-i18n key used in index.html exists in en", () => {
  for (const k of ["tab_map", "tab_ogf", "tab_ltx", "tab_pack",
                   "levels_header", "spawns_header", "search_level",
                   "search_spawn", "btn_save", "btn_build_db",
                   "packer_title", "addons_title", "ltx_overrides_header",
                   "ogf_models_header", "inspector_header"]) {
    assert.strictEqual(typeof I18N.en[k], "string", `en.${k} missing`);
  }
});

// ---------------- I18N_V010 (studio_v010_alpha dictionary now shared) ----------------

check("I18N_V010 exposes en branch only (EN-only UI)", () => {
  assert.ok(I18N_V010 && I18N_V010.en);
  assert.strictEqual(I18N_V010.en.tab_quests, "1. Story, Dialog & Quest Builder");
  assert.strictEqual(I18N_V010.en.tab_map, "2. World");
  assert.strictEqual(I18N_V010.en.btn_export_db0, "Export .db0");
  assert.strictEqual(I18N_V010.en.console_title, "Studio Console & Diagnostic Log (Direct .db0 VFS)");
  assert.strictEqual(I18N_V010.en.place_bar_title, "3D Object Placement (CFORM + AI Node):");
  assert.ok(!I18N_V010.ru, "I18N_V010.ru must not exist in EN-only build");
});

check("every v010 data-i18n key exists in en", () => {
  for (const k of ["tab_quests", "tab_map", "tab_ogf", "tab_ltx", "tab_pack", "tab_howto",
                   "tab_particles", "tab_sdk07",
                   "btn_project", "btn_settings", "btn_undo", "btn_redo",
                   "btn_spawn_check", "btn_export_db0", "console_title",
                   "console_all", "console_info", "console_warn", "console_error",
                   "console_spawn", "console_clear", "console_copy",
                   "autosave_ready", "autosave_saved", "autosave_error",
                   "autosave_off", "place_bar_title", "btn_place_obj",
                   "btn_move_obj", "btn_rot_obj", "btn_del_obj",
                   "lbl_snap_grid", "lbl_snap_cform"]) {
    assert.strictEqual(typeof I18N_V010.en[k], "string", `I18N_V010.en.${k} missing`);
  }
});

// ---------------- createI18n ----------------

check("defaults to English", () => {
  const i18n = createI18n();
  assert.strictEqual(i18n.currentLang(), "en");
  assert.strictEqual(i18n.translate("tab_map"), "1. 3D Map & Spawn Editor");
});

check("translate unknown key falls back to the key itself", () => {
  const i18n = createI18n();
  assert.strictEqual(i18n.translate("does_not_exist"), "does_not_exist");
});

check("setLanguage always returns English (EN-only)", () => {
  const i18n = createI18n();
  assert.strictEqual(i18n.setLanguage("ru"), "en");
  assert.strictEqual(i18n.setLanguage("de"), "en");
  assert.strictEqual(i18n.setLanguage(""), "en");
  assert.strictEqual(i18n.setLanguage(null), "en");
  assert.strictEqual(i18n.setLanguage(42), "en");
  assert.strictEqual(i18n.currentLang(), "en");
  assert.strictEqual(i18n.translate("tab_map"), "1. 3D Map & Spawn Editor");
});

check("setLanguage is idempotent", () => {
  const i18n = createI18n(I18N, "en");
  assert.strictEqual(i18n.currentLang(), "en");
  assert.strictEqual(i18n.setLanguage("en"), "en");
  assert.strictEqual(i18n.translate("app_title"), "S.T.A.L.K.E.R. ANOMALY 1.5.3 STUDIO");
});

check("dictFor returns the raw en dictionary", () => {
  const i18n = createI18n();
  assert.strictEqual(i18n.dictFor("en").app_title, I18N.en.app_title);
  assert.strictEqual(i18n.dictFor("bogus").app_title, I18N.en.app_title);
  assert.strictEqual(i18n.dictFor("en"), I18N.en);
});

check("languages returns EN only", () => {
  const i18n = createI18n();
  assert.deepStrictEqual(i18n.languages(), ["en"]);
});

check("instances are independent (all English)", () => {
  const a = createI18n(I18N, "en");
  const b = createI18n(I18N);
  assert.strictEqual(a.currentLang(), "en");
  assert.strictEqual(b.currentLang(), "en");
  assert.strictEqual(a.translate("tab_map"), "1. 3D Map & Spawn Editor");
  assert.strictEqual(b.translate("tab_map"), "1. 3D Map & Spawn Editor");
});

check("core nav tabs stay numbered 1..6 in I18N_V010", () => {
  assert.deepStrictEqual(coreNavTabNumbers(), [1, 2, 3, 4, 5, 6]);
  assert.strictEqual(coreNavTabNumbersInvariant(), true);
});

check("mergedEnUiDictionary prefers v010 tab_map label over legacy I18N", () => {
  const merged = mergedEnUiDictionary();
  assert.strictEqual(merged.tab_map, "2. World");
  assert.strictEqual(merged.tab_quests, "1. Story, Dialog & Quest Builder");
});

check("custom dict works without ru branch (falls back to en)", () => {
  const i18n = createI18n({ en: { custom_key: "Custom Value" } }, "en");
  assert.strictEqual(i18n.translate("custom_key"), "Custom Value");
  assert.strictEqual(i18n.dictFor("en").custom_key, "Custom Value");
  assert.strictEqual(i18n.dictFor("bogus").custom_key, "Custom Value");
});

if (failed === 0) {
  console.log(`I18N_NODE_TESTS_PASS ${passed}`);
} else {
  console.error(`I18N_NODE_TESTS_FAILED ${failed}/${passed + failed}`);
  process.exit(1);
}
