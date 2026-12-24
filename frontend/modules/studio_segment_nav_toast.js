/**
 * Anomaly 1.5.3 Studio — Segment Nav Toast
 *
 * Extracted from `frontend/studio_segment_nav.js` (whole-file M2.3 split).
 *
 * - Global `window.showStudioToast(msg, bodyOrIsError, maybeIsError)` — the
 *   two-call-form toast ((msg, isError) or (title, body, isError)) that the
 *   rest of the frontend calls via `window.showStudioToast?.(...)`. Formerly
 *   studio_segment_nav.js lines 2-23.
 * - `studioSegmentToast(title, details, isError)` — the internal segment-nav
 *   banner toast (formerly the IIFE-local `showStudioToast`, lines 182-201)
 *   used by the segment-nav modules. Exported so those modules can import it
 *   as their local `showStudioToast`.
 *
 * English (EN) only. Loads headless under Node (no DOM access at import time;
 * all DOM access is inside function bodies).
 */

// --- Global toast (formerly studio_segment_nav.js lines 2-23) ---
window.showStudioToast = function (msg, bodyOrIsError, maybeIsError) {
  // Zwei Aufrufformen im Code: (msg, isError) und (title, body, isError).
  let isError = bodyOrIsError;
  if (typeof bodyOrIsError === "string") {
    msg = msg + "\n" + bodyOrIsError;
    isError = maybeIsError;
  }
  let box = document.getElementById("studioNonBlockingToast");
  if (!box) {
    box = document.createElement("div");
    box.id = "studioNonBlockingToast";
    box.style.cssText = "position:fixed;bottom:22px;right:22px;max-width:520px;padding:12px 18px;border-radius:8px;font-family:monospace;font-size:12px;line-height:1.45;z-index:99999;box-shadow:0 8px 24px rgba(0,0,0,0.65);transition:opacity 0.25s;pointer-events:none;white-space:pre-wrap;";
    document.body.appendChild(box);
  }
  box.style.background = isError ? "rgba(65,18,18,0.95)" : "rgba(16,38,28,0.95)";
  box.style.border = isError ? "1px solid #d29a86" : "1px solid #7d8a5f";
  box.style.color = isError ? "#d29a86" : "#a9b287";
  box.textContent = String(msg || "");
  box.style.opacity = "1";
  clearTimeout(window._studioToastTimer);
  window._studioToastTimer = setTimeout(() => { box.style.opacity = "0"; }, 5500);
};

// --- Internal segment-nav banner toast (formerly IIFE-local showStudioToast) ---
export function studioSegmentToast(title, details, isError) {
  let banner = document.getElementById("studioSegmentToast");
  if (!banner) {
    banner = document.createElement("div");
    banner.id = "studioSegmentToast";
    banner.className = "studio-toast-banner";
    document.body.appendChild(banner);
  }
  banner.style.borderColor = isError ? "#d29a86" : "#a9b287";
  banner.style.borderLeftColor = isError ? "#d29a86" : "#a9b287";
  banner.innerHTML = `
    <div style="font-weight:700;margin-bottom:4px;color:${isError ? '#d29a86' : '#a9b287'};">${escapeHtml(title)}</div>
    <div style="color:#bdbcb2;white-space:pre-wrap;font-family:monospace;font-size:11px;">${escapeHtml(details || '')}</div>
  `;
  banner.style.display = "block";
  clearTimeout(banner._hideTimer);
  banner._hideTimer = setTimeout(() => {
    banner.style.display = "none";
  }, 6500);
}

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = text;
  return div.innerHTML;
}
