/** frontend/modules/world_level_load_plan.js
 * Pure decision helper for the World-tab level auto-load (M4).
 *
 * Kept free of DOM/three.js imports so it can be unit-tested under Node.
 * Returns:
 *   null       -> a level is already loaded or a load is already running
 *   undefined  -> the overview is ready but no level is loadable (caller shows the empty state)
 *   string     -> the level key to load
 *
 * The previous switchTab implementation latched __level3DLoadedOnce before a
 * load finished, so a World activation while the VFS was still mounting (or
 * while the overview had no loadable levels) never retried. Keying off the
 * actual loaded/loading state keeps the tab retryable.
 */
export function selectWorldLevelToLoad({ loadedLevelName, levelLoading, loadableLevels, currentLevel }) {
  if (loadedLevelName || levelLoading) return null;
  if (!Array.isArray(loadableLevels) || loadableLevels.length === 0) return undefined;
  if (currentLevel && loadableLevels.includes(currentLevel)) return currentLevel;
  if (loadableLevels.includes("l01_escape")) return "l01_escape";
  return loadableLevels[0];
}