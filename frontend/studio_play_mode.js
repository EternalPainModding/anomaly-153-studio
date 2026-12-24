/**
 * Anomaly 1.5.3 Studio — Play in Editor (PIE) & 1-Click Native X-Ray Engine Launch
 * Mode A: Instant First-Person S.T.A.L.K.E.R. Play-Test Mode inside the 3D Viewport (F5)
 * Mode B: 1-Click Launch in Native X-Ray / Anomaly Engine at current camera position (POST /api/play_in_engine)
 * English (EN) only.
 *
 * Thin live-delegating shell (M2.3 strangler split). All logic now lives in focused
 * `frontend/modules/pie_*.js` modules; this file only wires the legacy `window.*`
 * names the rest of the frontend still calls and boots the extension.
 * No dead inline copy remains here.
 */
import { pieState } from "./modules/pie_state.js";
import { requestStudioPointerLock, noteAudioUnavailable } from "./modules/pie_audio.js";
import { togglePlayHereMode, startPlayHereMode, stopPlayHereMode } from "./modules/pie_spawn.js";
import { triggerPlayInEngine } from "./modules/pie_engine.js";
import { initPieExtension } from "./modules/pie_loop.js";

// Legacy window.* names the monolith used to own — now live delegates to the modules.
window.studioPlayMode = pieState;
window.requestStudioPointerLock = requestStudioPointerLock;
window.noteStudioAudioUnavailable = noteAudioUnavailable;
window.togglePlayHereMode = togglePlayHereMode;
window.startPlayHereMode = startPlayHereMode;
window.stopPlayHereMode = stopPlayHereMode;
window.triggerPlayInEngine = triggerPlayInEngine;

// Boot the PIE extension once the module graph is loaded.
if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", initPieExtension);
} else {
  initPieExtension();
}
