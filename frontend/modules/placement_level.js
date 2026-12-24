/** frontend/modules/placement_level.js (M2.3 placement split)
 * Refresh placed objects for a level, with the project-switch epoch
 * and stale-response guards from the original monolith.
 */
"use strict";

window.refreshPlacedObjectsForLevel = function (levelName) {
  const switchEpoch = window.captureProjectSwitchEpoch?.();
  const level = levelName || window.currentLevel || "l01_escape";
  return window.postPlacementAction({ op: "list", level })
    .then((d) => {
      const staleEpoch = window.rejectIfStaleProjectResponse?.(
        switchEpoch, "placed object list");
      if (staleEpoch) {
        return false;
      }
      if (!d || d.ok === false || !Array.isArray(d.objects)) {
        throw new Error(window.studioBackendError(d));
      }
      // Stale guard (N-01): a slow list response for a level the
      // user already left must not overwrite the current list.
      if (window.currentLevel && window.currentLevel !== level) {
        return false;
      }
      if (d.objects) {
        window.placedStudioObjects = d.objects;
        window.syncPlacedGroupState(d);
        window.selectedStudioObjectIds =
          (window.selectedStudioObjectIds || []).filter((id) =>
            d.objects.some((o) => o.id === id));
        if (window.selectedStudioObjectId &&
            !d.objects.some((o) => o.id === window.selectedStudioObjectId)) {
          window.selectedStudioObjectId = null;
        }
        window.renderPlaced3DObjectsOnMap();
      }
      return true;
    })
    .catch((e) => {
      // Paket AO: was .catch(() => {}) and ok:false bodies were
      // ignored -- the previous level's placed objects stayed on
      // screen as if they belonged to this level.
      const staleEpoch = window.rejectIfStaleProjectResponse?.(
        switchEpoch, "placed object list");
      if (staleEpoch) {
        return false;
      }
      if (window.currentLevel && window.currentLevel !== level) {
        return false;
      }
      window.showStudioToast?.(
        `Placed objects for ${level} could not be loaded `
        + `(${(e && e.message) || e}) -- shown objects may be `
        + "stale; reload the level to retry.", true);
      return false;
    });
};
