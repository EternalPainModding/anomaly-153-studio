/**
 * frontend/modules/ltx_default_selection.js
 *
 * Pure selection helper for the World-tab bootstrap default LTX file.
 *
 * The bootstrap would like to open the canonical weapon config on startup,
 * but it must not guess a path that is not in the current mount: probing a
 * hardcoded file that is absent only produces a 404 and a misleading load
 * error while the editor is simply supposed to start empty.  Returns the
 * path to open, or "" when the mount has no such file so the caller can
 * leave the editor empty and honest.
 *
 * `preferred` is the canonical path (owned by the caller/bootstrap); the
 * helper falls back to any other *w_ak74.ltx in the mount.
 */

export const DEFAULT_LTX_PATH = "items/weapons/w_ak74.ltx";

export function selectDefaultLtx(matches, preferred = DEFAULT_LTX_PATH) {
  const list = Array.isArray(matches) ? matches : [];
  if (list.includes(preferred)) return preferred;
  const found = list.find(
    (entry) => typeof entry === "string" && entry.endsWith("w_ak74.ltx")
  );
  return found || "";
}
