"use strict";

/**
 * frontend/modules/pie_audio.js (M2.3: Play-in-Editor audio & pointer lock)
 *
 * Pointer-lock request with an honest drag-look fallback, and the WebAudio
 * geiger/flashlight click audio context with an honest "unavailable" toast.
 * Extracted verbatim from frontend/studio_play_mode.js.
 *
 * Plain ES module: no DOM/fetch at module load. Accesses `window` and
 * `window.studioPlayMode` at call time. Runs headless under Node.
 */

// Paket AR: pointer-lock failures were swallowed (sync throw
// and, in Chrome, a rejected promise) -- Play mode then had no
// mouse-look and no explanation. Name it once per session; the
// drag-look fallback keeps working either way.
export function requestStudioPointerLock(canvas) {
  if (!canvas || !canvas.requestPointerLock) return;
  const failed = () => {
    if (window._pointerLockToastShown) return;
    window._pointerLockToastShown = true;
    window.showStudioToast?.(
      "Pointer lock unavailable -- hold and drag the mouse to look around in Play mode.",
      true);
  };
  try {
    const pending = canvas.requestPointerLock();
    if (pending && typeof pending.catch === "function") pending.catch(failed);
  } catch (e) { failed(); }
}

// Paket AS: audio failures were swallowed -- geiger/flashlight
// simply stayed silent with no hint the browser refused audio.
export function noteAudioUnavailable() {
  if (window._audioUnavailableToastShown) return;
  window._audioUnavailableToastShown = true;
  window.showStudioToast?.(
    "Play-mode sound unavailable in this browser -- geiger counter and flashlight click stay silent.",
    true);
}

export function ensureAudioContext() {
  if (window.studioPlayMode.geigerMuted) return null;
  if (!window.studioPlayMode.audioCtx) {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) { noteAudioUnavailable(); return null; }
    try {
      window.studioPlayMode.audioCtx = new AudioCtx();
    } catch (e) {
      window.studioPlayMode.audioCtx = null;
      noteAudioUnavailable();
    }
  }
  if (window.studioPlayMode.audioCtx && window.studioPlayMode.audioCtx.state === "suspended") {
    const resumed = window.studioPlayMode.audioCtx.resume();
    if (resumed && typeof resumed.catch === "function") {
      resumed.catch(noteAudioUnavailable);
    }
  }
  return window.studioPlayMode.audioCtx;
}

export function playGeigerBeep(intensity) {
  const ctx = ensureAudioContext();
  if (!ctx) return;
  try {
    const now = ctx.currentTime;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = intensity > 0.65 ? "square" : "sawtooth";
    osc.frequency.setValueAtTime(1350 + Math.random() * 550 + intensity * 600, now);
    gain.gain.setValueAtTime(0.001, now);
    gain.gain.linearRampToValueAtTime(Math.min(0.12, 0.03 + intensity * 0.07), now + 0.003);
    gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.022 + intensity * 0.015);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(now);
    osc.stop(now + 0.04);
  } catch (e) { noteAudioUnavailable(); }
}

export function playFlashlightClick(on) {
  const ctx = ensureAudioContext();
  if (!ctx) return;
  try {
    const now = ctx.currentTime;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = "triangle";
    osc.frequency.setValueAtTime(on ? 920 : 640, now);
    gain.gain.setValueAtTime(0.06, now);
    gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.035);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(now);
    osc.stop(now + 0.04);
  } catch (e) { noteAudioUnavailable(); }
}
