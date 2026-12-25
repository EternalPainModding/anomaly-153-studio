/**
 * Anomaly 1.5.3 Studio — 2-Segment Navigation & Core Studio Extensions
 *
 * Thin live-delegating shell (M2.3 strangler split). All logic now lives in
 * focused `frontend/modules/studio_segment_nav_*.js` modules; this file only
 * side-effect imports them (so each self-assigns its legacy `window.*` names)
 * and boots `initStudioSegmentNav()`. No dead inline copy remains here.
 * English (EN) only.
 */

// Side-effect imports: each module self-assigns its legacy `window.*` names
// (showStudioToast, switchTab patch, StudioSegmentNav API, lab buttons, grass
// toggle, cloner, typecheck, landscape, pack card) on load.
import "./modules/studio_segment_nav_toast.js";
import "./modules/studio_segment_nav_cloner.js";
import "./modules/studio_segment_nav_typecheck.js";
import "./modules/studio_segment_nav_landscape.js";
import "./modules/studio_segment_nav_pack.js";
import "./modules/studio_segment_nav_sdk07.js";
import "./modules/studio_segment_nav_grass.js";
import { initStudioSegmentNav } from "./modules/studio_segment_nav_core.js";

// Boot after classic scripts (studio_pro_tabs.js) inject workspaces on DOMContentLoaded.
function bootSegmentNavAfterProTabs() {
  const run = () => initStudioSegmentNav();
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", run);
  } else {
    setTimeout(run, 0);
  }
}
bootSegmentNavAfterProTabs();
