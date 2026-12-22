/**
 * frontend/modules/i18n.js  (M2.3 slice 2 of the frontend strangler split)
 *
 * Shared multilingual dictionary + translation state. Plain ES module:
 * no DOM, no fetch, no localStorage — runs headless under Node. In the
 * browser it is exposed as `window.createStudioI18n` (factory) and
 * `window.studioI18n` (default EN instance), so frontend/index.html's
 * inline script delegates language switching to it instead of carrying
 * its own dictionary copy.
 *
 *   const i18n = createStudioI18n({ initialLang: "en" });
 *   i18n.setLanguage("ru");
 *   i18n.translate("tab_map");   // "1. 3D Map & Spawn Editor"
 *   i18n.currentLang();          // "ru"
 *   i18n.languages();            // ["en", "ru"]
 *   i18n.dictFor("ru");          // raw dictionary for DOM rendering
 *
 * Keys match the `data-i18n` / `data-i18n-placeholder` attributes in
 * frontend/index.html. EN is always present; RU is the experimental
 * second language, opt-in via the header lang switcher.
 */

"use strict";

const DEFAULT_LANG = "en";
const VALID_LANGS = new Set(["en", "ru"]);

// Multilingual UI dictionary. UI strings stay in English by default;
// the RU branch is the experimental translation kept verbatim from the
// former inline block in frontend/index.html (M2.3 slice 2 moved it
// here, no strings changed).
export const I18N = {
  en: {
    app_title: "S.T.A.L.K.E.R. ANOMALY 1.5.3 STUDIO",
    app_badge: "Open-Source Map Editor & RE Toolkit",
    tab_map: "1. 3D Map & Spawn Editor",
    tab_ogf: "2. 3D OGF Model Viewer",
    tab_ltx: "3. LTX Config Editor",
    tab_pack: "4. Addons & DB0 Packer",
    levels_header: "Levels",
    spawns_header: "Level Spawns",
    search_level: "Search level (e.g. pripyat, zaton)...",
    search_spawn: "Filter spawn / section / .ogf...",
    layers_label: "Layers:",
    lbl_terrain: "Terrain",
    lbl_buildings: "Buildings & Props",
    lbl_water: "Water",
    lbl_trees: "Trees (CFORM)",
    lbl_bushes: "Bushes (Collision)",
    lbl_borders: "Fake Walls",
    lbl_ai: "AI nodes, view only (Z)",
    lbl_spawns: "Spawns",
    lbl_spawn_ogf: "3D Spawn OGFs",
    lbl_patrols: "Patrols",
    lbl_wireframe: "Wireframe",
    btn_reset_cam: "Reset Camera",
    btn_load_more_ogf: "Load +40 3D Assets",
    inspector_header: "Level & Spawn Inspector",
    btn_save: "Save",
    active_level_lbl: "Active Level",
    fld_entity_name: "Selected Spawn (Entity Name)",
    fld_section_name: "LTX Section Name",
    fld_visual_ogf: "3D Visual (.ogf Mesh)",
    fld_pos: "Position (X, Y, Z)",
    fld_rot: "Rotation (X, Y, Z in degrees)",
    btn_dup_spawn: "+ Duplicate Spawn Here",
    btn_del_spawn: "Delete / Del",
    btn_mode_move: "Move",
    btn_mode_rotate: "Rotate",
    btn_mode_place: "Click-Spawn",
    btn_snap_ground: "Snap to Ground (G)",
    preset_inspector: "Preset: Inspector (right)",
    preset_clone: "Clone Selected",
    preset_stalker: "Stalker (sim_default_stalker_0)",
    preset_bandit: "‍Bandit (sim_default_bandit_0)",
    preset_boar: "Mutant: Boar (boar_normal)",
    preset_medkit: "Item: Medkit (medkit)",
    preset_box: "Physics Crate (box_wood_01)",
    preset_smart: "Smart Terrain (smart_terrain)",
    preset_anomaly: "Anomaly Zone (zone_mine_gravitational_weak)",
    snap_off: "Snap: Off",
    snap_05: "Snap: 0.5m / 15°",
    snap_10: "Snap: 1.0m / 15°",
    snap_15deg: "Snap: 15°",
    ogf_models_header: "OGF 3D Models",
    search_ogf: "Search model (e.g. ak74, stalker, boar)...",
    lbl_real_dds: "Real .DDS Textures",
    ogf_meta_header: "OGF Mesh, UV & Bone Details",
    ltx_files_header: "LTX Configs",
    search_ltx: "Search config (e.g. w_ak74, m_stalker)...",
    btn_save_ltx: "Save LTX File",
    ltx_overrides_header: "Project Overrides",
    addons_title: "Mounted .db0 VFS & Game Profile Status",
    addons_desc: "All additional games/mods remain strictly separated from base S.T.A.L.K.E.R. Anomaly 1.5.3 inside addons/<id>/ and can be toggled or combined on demand.",
    packer_title: "Direct .db0 Mod Archive Builder & TOC Verifier",
    packer_desc: "Compiles your edited quests, dialogs, string tables (EN/RU), and placed 3D objects directly into a verified S.T.A.L.K.E.R. Anomaly 1.5.3 .db0 archive.",
    packer_src_lbl: "Source folder in tools/_unpacked/",
    packer_out_lbl: "Output filename in mods/",
    btn_build_db: "Build .db0 Mod Archive Now"
  },
  ru: {
    app_title: "S.T.A.L.K.E.R. ANOMALY 1.5.3 STUDIO",
    app_badge: "Открытый 3D-редактор карт и RE-инструментарий",
    tab_map: "1. 3D Карта и Спавны",
    tab_ogf: "2. 3D Просмотр OGF",
    tab_ltx: "3. Редактор LTX",
    tab_pack: "4. Аддоны и Сборщик DB0",
    levels_header: "Локации",
    spawns_header: "Спавны на локации",
    search_level: "Поиск локации (напр. pripyat, zaton)...",
    search_spawn: "Фильтр спавна / секции / .ogf...",
    layers_label: "Слои:",
    lbl_terrain: "Террейн",
    lbl_buildings: "Здания и объекты",
    lbl_water: "Вода",
    lbl_trees: "Деревья (CFORM)",
    lbl_bushes: "Кусты (коллизия)",
    lbl_borders: "Фейк-стены",
    lbl_ai: "ИИ-сетка (AI)",
    lbl_spawns: "Спавны",
    lbl_spawn_ogf: "3D OGF спавнов",
    lbl_patrols: "Патрули",
    lbl_wireframe: "Сетка",
    btn_reset_cam: "Сброс камеры",
    btn_load_more_ogf: "+40 3D-моделей",
    inspector_header: "Инспектор локации и спавна",
    btn_save: "Сохранить",
    active_level_lbl: "Активная локация",
    fld_entity_name: "Выбранный спавн (Имя объекта)",
    fld_section_name: "Секция LTX",
    fld_visual_ogf: "3D Модель (.ogf)",
    fld_pos: "Позиция (X, Y, Z)",
    fld_rot: "Вращение (X, Y, Z в рад)",
    btn_dup_spawn: "+ Дублировать спавн здесь",
    btn_del_spawn: "Удалить / Del",
    btn_mode_move: "Двигать",
    btn_mode_rotate: "Вращать",
    btn_mode_place: "Клик-спавн",
    btn_snap_ground: "На землю (G)",
    preset_inspector: "Пресет: инспектор (справа)",
    preset_clone: "Клонировать выбранный",
    preset_stalker: "Сталкер (sim_default_stalker_0)",
    preset_bandit: "‍Бандит (sim_default_bandit_0)",
    preset_boar: "Мутант: Кабан (boar_normal)",
    preset_medkit: "Предмет: Аптечка (medkit)",
    preset_box: "Физический ящик (box_wood_01)",
    preset_smart: "Смарт-террейн (smart_terrain)",
    preset_anomaly: "Аномалия (zone_mine_gravitational_weak)",
    snap_off: "Привязка: Выкл",
    snap_05: "Привязка: 0.5м / 15°",
    snap_10: "Привязка: 1.0м / 15°",
    snap_15deg: "Привязка: 15°",
    ogf_models_header: "3D-модели OGF",
    search_ogf: "Поиск модели (напр. ak74, stalker, boar)...",
    lbl_real_dds: "Реальные .DDS текстуры",
    ogf_meta_header: "Детали меша, UV и костей OGF",
    ltx_files_header: "Конфиги LTX",
    search_ltx: "Поиск конфига (напр. w_ak74, m_stalker)...",
    btn_save_ltx: "Сохранить файл LTX",
    ltx_overrides_header: "Переопределения проекта",
    addons_title: "Модульный менеджер аддонов (Строго раздельно)",
    addons_desc: "Все дополнительные моды хранятся строго отдельно от базовой S.T.A.L.K.E.R. Anomaly 1.5.3 в папке addons/<id>/ и могут подключаться по выбору.",
    packer_title: "Сборщик архивов .db0 в один клик",
    packer_desc: "Упаковывает изменённые файлы в архив XDB0 (LZHUFF) или DB02 (ZSTD) в папку mods/.",
    packer_src_lbl: "Исходная папка в tools/_unpacked/",
    packer_out_lbl: "Имя выходного файла в mods/",
    btn_build_db: "Собрать .db0 архив"
  }
};

// v010 tab dictionary (tab labels, buttons, console, placement bar) moved
// verbatim out of frontend/studio_v010_alpha.js (M2.3 slice). studio_v010_alpha.js
// now reads it at runtime via window.I18N_V010 instead of carrying its own copy.
export const I18N_V010 = {
  en: {
    tab_quests: "1. Story, Dialog & Quest Builder",
    tab_map: "2. 3D World & Eden Placement",
    tab_ogf: "3. 3D Asset & OGF Viewer",
    tab_pack: "4. .db0 Export & Spawn Check",
    tab_howto: "5. Handbook & Shortcuts (?)",
    btn_project: "Project: default",
    btn_settings: "Paths & Settings",
    btn_undo: "Undo (Ctrl+Z)",
    btn_redo: "Redo (Ctrl+Y)",
    btn_spawn_check: "Spawn & Load Check",
    btn_export_db0: "Export .db0",
    console_title: "Studio Console & Diagnostic Log (Direct .db0 VFS)",
    console_all: "All",
    console_info: "Info",
    console_warn: "Warn",
    console_error: "Error",
    console_spawn: "Spawn & Load",
    console_clear: "Clear",
    console_copy: "Copy",
    autosave_ready: "Meta-Autosave: ON (Level/Campaign)",
    autosave_saved: "Meta saved (Level/Campaign)",
    autosave_error: "Meta-Autosave: ERROR",
    autosave_off: "Meta-Autosave: OFF",
    place_bar_title: "3D Object Placement (CFORM + AI Node):",
    btn_place_obj: "Place on Terrain",
    btn_move_obj: "Move Selected",
    btn_rot_obj: "Rotate / Scale",
    btn_del_obj: "Delete Selected",
    lbl_snap_grid: "Grid Snap (0.5m)",
    lbl_snap_cform: "Terrain CFORM Snap",
  },
  ru: {
    tab_quests: "1. Квесты, Сюжет и Диалоги",
    tab_map: "2. 3D Мир и Размещение (Eden)",
    tab_ogf: "3. 3D Просмотр Ассетов (.ogf)",
    tab_pack: "4. Экспорт .db0 и Проверка Спавна",
    tab_howto: "5. Справочник и Хоткеи (?)",
    btn_project: "Проект: default",
    btn_settings: "Пути и Настройки",
    btn_undo: "Отмена (Ctrl+Z)",
    btn_redo: "Повтор (Ctrl+Y)",
    btn_spawn_check: "Проверка Спавна и Загрузки",
    btn_export_db0: "Экспорт .db0",
    console_title: "Консоль и Журнал Диагностики (Прямая VFS .db0)",
    console_all: "Все",
    console_info: "Инфо",
    console_warn: "Пред.",
    console_error: "Ошибки",
    console_spawn: "Спавн и Загрузка",
    console_clear: "Очистить",
    console_copy: "Копировать",
    autosave_ready: "Мета-автосохр.: ВКЛ (Level/Campaign)",
    autosave_saved: "Мета сохранена (Level/Campaign)",
    autosave_error: "Мета-автосохр.: ОШИБКА",
    autosave_off: "Мета-автосохр.: ВЫКЛ",
    place_bar_title: "3D Размещение Объектов (CFORM + ИИ-Нода):",
    btn_place_obj: "Разместить",
    btn_move_obj: "Переместить",
    btn_rot_obj: "Поворот / Масштаб",
    btn_del_obj: "Удалить",
    lbl_snap_grid: "Сетка (1м)",
    lbl_snap_cform: "Привязка к CFORM",
  },
};

function normalizeLang(lang) {
  return VALID_LANGS.has(String(lang)) ? String(lang) : DEFAULT_LANG;
}

/**
 * Create an i18n instance. Options:
 *   dict          dictionary { en, ru, ... } (default I18N)
 *   initialLang   starting language code (default "en")
 */
export function createI18n(dict = I18N, initialLang = DEFAULT_LANG) {
  const source = dict && dict[DEFAULT_LANG] ? dict : { en: {}, ru: {} };
  let lang = normalizeLang(initialLang);

  function currentLang() {
    return lang;
  }

  function languages() {
    const others = [...VALID_LANGS].filter((l) => l !== DEFAULT_LANG);
    return [DEFAULT_LANG, ...others];
  }

  function dictFor(l) {
    return source[normalizeLang(l)] || source[DEFAULT_LANG] || {};
  }

  function translate(key) {
    const d = dictFor(lang);
    return Object.prototype.hasOwnProperty.call(d, key)
      ? String(d[key])
      : String(key);
  }

  function setLanguage(next) {
    next = normalizeLang(next);
    if (next !== lang) lang = next;
    return lang;
  }

  return {
    currentLang,
    languages,
    setLanguage,
    translate,
    dictFor,
  };
}

const studioI18n = createI18n();
if (typeof window !== "undefined" && !window.createStudioI18n) {
  window.createStudioI18n = createI18n;
  window.studioI18n = studioI18n;
  window.I18N = I18N;
  window.I18N_V010 = I18N_V010;
}
