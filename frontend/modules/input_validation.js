/**
 * frontend/modules/input_validation.js  (M2.3 slice 3 of the frontend strangler split)
 *
 * Pure input sanitizers / validators extracted verbatim from
 * frontend/studio_pro_tabs.js (camera bookmark load/save + mod-archive
 * export name/version/author validation). No DOM, no fetch — the
 * load/save functions take a storage-like object (e.g.
 * window.localStorage) as an argument, so the module runs headless under
 * Node and is covered by real logic tests
 * (tests/m23_input_validation_node_test.js). In the browser it is
 * exposed as `window.createStudioInputValidation` (factory) and
 * `window.studioInputValidation` (singleton), so
 * frontend/studio_pro_tabs.js delegates camera-bookmark persistence and
 * name/version validation to it instead of carrying its own copies.
 *
 *   const iv = createStudioInputValidation();
 *   iv.modArchiveValidateInput("My Mod", "1.0.0", "EternalPain"); // { ok: true, ... }
 *   iv.cameraBookmarkValidateName("View 1", []);                  // { ok: true, name: "View 1" }
 *   iv.cameraBookmarkLoad(fakeStorage);                           // [{ name, pos, target }, ...]
 *   iv.cameraBookmarkSave(fakeStorage, bookmarks);                // true
 *
 * These mirror the backend sanitizers (quest_logic_service.build_moddb_addon_zip,
 * path_security.sanitize_component) so frontend rejections match what the
 * backend would refuse — no guesswork, no duplicate logic.
 */

"use strict";

export const CAM_BOOKMARK_MAX = 100;
export const CAM_BOOKMARK_NAME_MAX = 80;

/**
 * Sanitize a parsed camera-bookmark list from localStorage. Drops entries
 * with missing/empty names, non-finite 3-vectors, or duplicate names
 * (case-insensitive); caps at CAM_BOOKMARK_MAX entries.
 */
export function cameraBookmarkSanitizeList(parsed) {
  if (!Array.isArray(parsed)) return [];
  const seen = new Set();
  const out = [];
  for (const b of parsed) {
    if (!b || typeof b.name !== "string") continue;
    const name = b.name.trim().replace(/\s+/g, " ");
    if (!name || name.length > CAM_BOOKMARK_NAME_MAX) continue;
    if (!Array.isArray(b.pos) || b.pos.length !== 3
        || !b.pos.every(Number.isFinite)) continue;
    if (!Array.isArray(b.target) || b.target.length !== 3
        || !b.target.every(Number.isFinite)) continue;
    const key = name.toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    out.push({ name, pos: b.pos.slice(), target: b.target.slice() });
    if (out.length >= CAM_BOOKMARK_MAX) break;
  }
  return out;
}

/**
 * Validate a camera bookmark name against an optional list of existing
 * names. Returns { ok: true, name } or { ok: false, error }.
 */
export function cameraBookmarkValidateName(raw, existingNames) {
  const name = String(raw || "").trim().replace(/\s+/g, " ");
  if (!name) {
    return { ok: false,
      error: "Bookmark name is empty -- type one first. Nothing was saved." };
  }
  if (name.length > CAM_BOOKMARK_NAME_MAX) {
    return { ok: false,
      error: `Bookmark name is ${name.length} characters (max ${CAM_BOOKMARK_NAME_MAX}). Nothing was saved.` };
  }
  if ((existingNames || []).some(
      (n) => String(n).toLowerCase() === name.toLowerCase())) {
    return { ok: false,
      error: `A camera bookmark named "${name}" already exists -- pick another name or delete the old one. Nothing was overwritten.` };
  }
  if ((existingNames || []).length >= CAM_BOOKMARK_MAX) {
    return { ok: false,
      error: `Already ${CAM_BOOKMARK_MAX} camera bookmarks -- delete one first. Nothing was saved.` };
  }
  return { ok: true, name };
}

const CAM_BOOKMARK_STORAGE_KEY = "anomaly_cam_bookmarks_v1";

/**
 * Load and sanitize camera bookmarks from a storage-like object (e.g.
 * window.localStorage). Returns [] on any read/parse error -- never throws.
 * Pure given the storage argument, so it runs headless under Node with a
 * fake storage.
 */
export function cameraBookmarkLoad(storage) {
  if (!storage) return [];
  try {
    const raw = storage.getItem(CAM_BOOKMARK_STORAGE_KEY);
    return cameraBookmarkSanitizeList(JSON.parse(raw || "[]"));
  } catch (e) {
    return [];
  }
}

/**
 * Persist camera bookmarks to a storage-like object. Returns true on
 * success, false on quota/blocked/other storage errors -- never throws.
 * Pure given the storage argument.
 */
export function cameraBookmarkSave(storage, bookmarks) {
  if (!storage) return false;
  try {
    storage.setItem(CAM_BOOKMARK_STORAGE_KEY, JSON.stringify(bookmarks || []));
    return true;
  } catch (e) {
    return false;
  }
}

/**
 * Mirror of the backend safe_name for mod archive names: alnum, underscore,
 * hyphen only, no leading/trailing underscores. Never returns empty — the
 * caller decides the fallback ("Anomaly_Studio_Addon").
 */
export function modArchiveSanitizeName(raw) {
  return String(raw || "").trim()
    .replace(/[^A-Za-z0-9_\-]+/g, "_").replace(/^_+|_+$/g, "");
}

/**
 * Mirror of the backend version sanitizer (fallback "1.0.0").
 */
export function modArchiveSanitizeVersion(raw) {
  let text = String(raw || "").trim() || "1.0.0";
  text = text.replace(/\\/g, "/").split("/").pop().trim();
  text = text.replace(/[^A-Za-z0-9._-]+/g, "_").replace(/^[._]+|[._]+$/g, "");
  if (!text || text === "." || text === "..") return "1.0.0";
  return text.slice(0, 128);
}

/**
 * Validate mod-archive export input: non-empty name (<=128 chars), author
 * (<=4096 chars), with sanitized safeName/version and the exact zip
 * filename the backend will write under exports/.
 */
export function modArchiveValidateInput(nameRaw, versionRaw, authorRaw) {
  const modName = String(nameRaw || "").trim();
  if (!modName) {
    return { ok: false,
      error: "Mod archive name is empty -- enter one. Nothing was exported." };
  }
  if (modName.length > 128) {
    return { ok: false,
      error: `Mod archive name is ${modName.length} characters (backend max 128). Nothing was exported.` };
  }
  const author = String(authorRaw || "").trim();
  if (author.length > 4096) {
    return { ok: false,
      error: `Author is ${author.length} characters (backend max 4096). Nothing was exported.` };
  }
  const safeName = modArchiveSanitizeName(modName)
    || "Anomaly_Studio_Addon";
  const version = modArchiveSanitizeVersion(versionRaw);
  return {
    ok: true, modName, safeName, version, author,
    zipFilename: `${safeName}_v${version}.zip`,
    sanitized: safeName !== modName
      || version !== (String(versionRaw || "").trim() || "1.0.0"),
    authorDefaulted: !author,
  };
}

/**
 * Create an input-validation instance. All validators are pure functions;
 * the factory exists so the module can carry per-instance config later
 * without changing call sites.
 */
export function createStudioInputValidation() {
  return {
    cameraBookmarkSanitizeList,
    cameraBookmarkValidateName,
    cameraBookmarkLoad,
    cameraBookmarkSave,
    modArchiveSanitizeName,
    modArchiveSanitizeVersion,
    modArchiveValidateInput,
  };
}

const studioInputValidation = createStudioInputValidation();
if (typeof window !== "undefined" && !window.createStudioInputValidation) {
  window.createStudioInputValidation = createStudioInputValidation;
  window.studioInputValidation = studioInputValidation;
}
