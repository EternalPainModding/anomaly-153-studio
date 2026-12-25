/**
 * frontend/modules/i18n.js  (M2.3 slice 2 of the frontend strangler split)
 *
 * Shared English UI dictionary + translation state. Plain ES module:
 * no DOM, no fetch, no localStorage — runs headless under Node. In the
 * browser it is exposed as `window.createStudioI18n` (factory) and
 * `window.studioI18n` (default EN instance), so frontend/index.html's
 * inline script delegates language switching to it instead of carrying
 * its own dictionary copy.
 *
 *   const i18n = createStudioI18n({ initialLang: "en" });
 *   i18n.translate("tab_map");   // "1. 3D Map & Spawn Editor"
 *   i18n.currentLang();          // "en"
 *   i18n.languages();            // ["en"]
 *   i18n.dictFor("en");          // raw dictionary for DOM rendering
 *
 * Keys match the `data-i18n` / `data-i18n-placeholder` attributes in
 * frontend/index.html. Studio UI is strictly English (EN) only; German
 * and Russian translations were removed for the v0.2 release.
 */

"use strict";

const DEFAULT_LANG = "en";
const VALID_LANGS = new Set(["en"]);

// English UI dictionary. All strings are English (EN) only; German
// and Russian translations were removed for the v0.2 release.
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
    btn_mode_move: "Move (W)",
    btn_mode_rotate: "Rotate (E)",
    btn_mode_place: "Add (R)",
    btn_snap_ground: "Snap to Ground (G)",
    preset_inspector: "Preset: Inspector (right)",
    preset_clone: "Clone Selected",
    preset_stalker: "Stalker (sim_default_stalker_0)",
    preset_bandit: "Bandit (sim_default_bandit_0)",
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
  }
};

// v010 tab dictionary (tab labels, buttons, console, placement bar) moved
// verbatim out of frontend/studio_v010_alpha.js (M2.3 slice). studio_v010_alpha.js
// now reads it at runtime via window.I18N_V010 instead of carrying its own copy.
// English (EN) only.
export const I18N_V010 = {
  en: {
    tab_quests: "1. Story, Dialog & Quest Builder",
    tab_map: "2. World",
    tab_ogf: "3. 3D Asset & OGF Viewer",
    tab_ltx: "4. LTX Config Editor",
    tab_pack: "5. .db0 Export & Spawn Check",
    tab_howto: "6. Handbook & Shortcuts",
    tab_particles: "7. Particle Editor",
    tab_sdk07: "8. Shaders, PPE & Engine Assets",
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
  }
};

/** Canonical numbered top-nav keys on the v0.2 core strip (tabs 1–6). */
export const CORE_NAV_TAB_I18N_KEYS = [
  "tab_quests",
  "tab_map",
  "tab_ogf",
  "tab_ltx",
  "tab_pack",
  "tab_howto",
];

const TAB_NUMBER_RE = /^(\d+)\.\s/;

/** Extract leading tab numbers from I18N_V010.en labels (for tests). */
export function coreNavTabNumbers(dict = I18N_V010) {
  const en = (dict && dict.en) || {};
  return CORE_NAV_TAB_I18N_KEYS.map((key) => {
    const label = String(en[key] || "");
    const m = TAB_NUMBER_RE.exec(label);
    return m ? parseInt(m[1], 10) : -1;
  });
}

/** True when core nav tabs are sequentially numbered 1..6. */
export function coreNavTabNumbersInvariant(dict = I18N_V010) {
  const nums = coreNavTabNumbers(dict);
  return nums.every((n, i) => n === i + 1);
}

/** Merged EN dictionary for DOM updates (v010 nav labels win on conflicts). */
export function mergedEnUiDictionary() {
  return { ...I18N.en, ...I18N_V010.en };
}

function normalizeLang(_lang) {
  return DEFAULT_LANG;
}

/**
 * Create an i18n instance. Options:
 *   dict          dictionary { en, ru, ... } (default I18N)
 *   initialLang   starting language code (default "en")
 */
export function createI18n(dict = I18N, initialLang = DEFAULT_LANG) {
  const source = dict && dict[DEFAULT_LANG] ? dict : { en: {} };
  let lang = DEFAULT_LANG;

  function currentLang() {
    return lang;
  }

  function languages() {
    return [DEFAULT_LANG];
  }

  function dictFor(_l) {
    return source[DEFAULT_LANG] || {};
  }

  function translate(key) {
    const d = dictFor(lang);
    return Object.prototype.hasOwnProperty.call(d, key)
      ? String(d[key])
      : String(key);
  }

  function setLanguage(_next) {
    return DEFAULT_LANG;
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
  window.coreNavTabNumbers = coreNavTabNumbers;
  window.coreNavTabNumbersInvariant = coreNavTabNumbersInvariant;
  window.mergedEnUiDictionary = mergedEnUiDictionary;
}
