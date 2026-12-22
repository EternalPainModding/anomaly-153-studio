/* Node logic tests for frontend/modules/i18n.js (M2.3 slice 2).
 *
 * The module is a plain ES module with no DOM/fetch/localStorage, so its
 * dictionary + translation logic is executed for real under Node, not
 * string-matched. Run directly: `node tests/m23_i18n_node_test.js`
 * Exits non-zero on any failed assertion. */
"use strict";
const assert = require("assert");
const { createI18n, I18N, I18N_V010 } = require("../frontend/modules/i18n.js");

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

check("I18N exposes en and ru branches", () => {
  assert.ok(I18N && I18N.en && I18N.ru);
  assert.strictEqual(I18N.en.app_title, "S.T.A.L.K.E.R. ANOMALY 1.5.3 STUDIO");
  assert.strictEqual(I18N.ru.app_title, "S.T.A.L.K.E.R. ANOMALY 1.5.3 STUDIO");
});

check("every ru key exists in en with a non-empty translation", () => {
  const en = I18N.en;
  const ru = I18N.ru;
  let missing = 0;
  let empty = 0;
  for (const key of Object.keys(ru)) {
    if (!(key in en)) missing += 1;
    else if (!String(en[key] || "").trim()) empty += 1;
  }
  assert.strictEqual(missing, 0, `${missing} ru keys missing from en`);
  assert.strictEqual(empty, 0, `${empty} en translations empty`);
});

check("every data-i18n key used in index.html exists in both branches", () => {
  // Spot-check the keys the shell references directly.
  for (const k of ["tab_map", "tab_ogf", "tab_ltx", "tab_pack",
                     "levels_header", "spawns_header", "search_level",
                     "search_spawn", "btn_save", "btn_build_db",
                     "packer_title", "addons_title", "ltx_overrides_header",
                     "ogf_models_header", "inspector_header"]) {
    assert.strictEqual(typeof I18N.en[k], "string", `en.${k} missing`);
    assert.strictEqual(typeof I18N.ru[k], "string", `ru.${k} missing`);
  }
});

// ---------------- I18N_V010 (studio_v010_alpha dictionary now shared) ----------------

check("I18N_V010 exposes en and ru branches moved from studio_v010_alpha.js", () => {
  assert.ok(I18N_V010 && I18N_V010.en && I18N_V010.ru);
  assert.strictEqual(I18N_V010.en.tab_quests, "1. Story, Dialog & Quest Builder");
  assert.strictEqual(I18N_V010.ru.tab_quests, "1. Квесты, Сюжет и Диалоги");
  assert.strictEqual(I18N_V010.en.btn_export_db0, "Export .db0");
  assert.strictEqual(I18N_V010.ru.btn_export_db0, "Экспорт .db0");
  assert.strictEqual(I18N_V010.en.console_title, "Studio Console & Diagnostic Log (Direct .db0 VFS)");
  assert.strictEqual(I18N_V010.ru.place_bar_title, "3D Размещение Объектов (CFORM + ИИ-Нода):");
});

check("every ru key of I18N_V010 exists in en with a non-empty translation", () => {
  const en = I18N_V010.en;
  const ru = I18N_V010.ru;
  let missing = 0;
  let empty = 0;
  for (const key of Object.keys(ru)) {
    if (!(key in en)) missing += 1;
    else if (!String(en[key] || "").trim()) empty += 1;
  }
  assert.strictEqual(missing, 0, `${missing} ru keys missing from en`);
  assert.strictEqual(empty, 0, `${empty} en translations empty`);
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

check("setLanguage('ru') switches translations, 'en' switches back", () => {
  const i18n = createI18n();
  assert.strictEqual(i18n.setLanguage("ru"), "ru");
  assert.strictEqual(i18n.currentLang(), "ru");
  assert.strictEqual(i18n.translate("tab_map"), "1. 3D Карта и Спавны");
  assert.strictEqual(i18n.translate("btn_save"), "Сохранить");
  assert.strictEqual(i18n.setLanguage("en"), "en");
  assert.strictEqual(i18n.translate("tab_map"), "1. 3D Map & Spawn Editor");
});

check("setLanguage normalizes invalid codes to English", () => {
  const i18n = createI18n();
  assert.strictEqual(i18n.setLanguage("de"), "en");
  assert.strictEqual(i18n.setLanguage(""), "en");
  assert.strictEqual(i18n.setLanguage(null), "en");
  assert.strictEqual(i18n.setLanguage(42), "en");
  assert.strictEqual(i18n.currentLang(), "en");
});

check("setLanguage is idempotent and keeps state", () => {
  const i18n = createI18n(I18N, "ru");
  assert.strictEqual(i18n.currentLang(), "ru");
  assert.strictEqual(i18n.setLanguage("ru"), "ru");
  assert.strictEqual(i18n.translate("app_title"), "S.T.A.L.K.E.R. ANOMALY 1.5.3 STUDIO");
});

check("dictFor returns the raw per-language dictionary", () => {
  const i18n = createI18n();
  assert.strictEqual(i18n.dictFor("ru").app_title, I18N.ru.app_title);
  assert.strictEqual(i18n.dictFor("bogus").app_title, I18N.en.app_title);
  // dictFor returns copies-safe references to the same dict content
  assert.strictEqual(i18n.dictFor("en"), I18N.en);
});

check("languages returns EN first", () => {
  const i18n = createI18n();
  assert.deepStrictEqual(i18n.languages(), ["en", "ru"]);
});

check("instances are independent", () => {
  const a = createI18n(I18N, "ru");
  const b = createI18n(I18N);
  assert.strictEqual(a.currentLang(), "ru");
  assert.strictEqual(b.currentLang(), "en");
  a.setLanguage("en");
  assert.strictEqual(a.currentLang(), "en");
  assert.strictEqual(b.currentLang(), "en");
  b.setLanguage("ru");
  assert.strictEqual(a.currentLang(), "en"); // a untouched
  assert.strictEqual(b.currentLang(), "ru");
  assert.strictEqual(a.translate("tab_map"), "1. 3D Map & Spawn Editor");
  assert.strictEqual(b.translate("tab_map"), "1. 3D Карта и Спавны");
});

check("custom dict works without ru branch (falls back to en)", () => {
  const i18n = createI18n({ en: { custom_key: "Custom Value" } }, "en");
  assert.strictEqual(i18n.translate("custom_key"), "Custom Value");
  assert.strictEqual(i18n.dictFor("ru").custom_key, "Custom Value");
  assert.strictEqual(i18n.dictFor("bogus").custom_key, "Custom Value");
});

if (failed === 0) {
  console.log(`I18N_NODE_TESTS_PASS ${passed}`);
} else {
  console.error(`I18N_NODE_TESTS_FAILED ${failed}/${passed + failed}`);
  process.exit(1);
}
