"use strict";

/**
 * frontend/modules/pie_i18n.js (M2.3: Play-in-Editor UI strings)
 *
 * English (EN) only UI strings for the Play-in-Editor mode, extracted
 * verbatim out of frontend/studio_play_mode.js. No DOM/fetch/localStorage
 * — runs headless under Node.
 */

export const PIE_I18N = {
  en: {
    btn_play_here: "▶ Play Here (F5)",
    btn_stop_play: "⏹ Stop Play Mode (F5/ESC)",
    btn_play_engine: "Launch in Anomaly 1.5.3",
    hud_title: " S.T.A.L.K.E.R. PLAY-IN-EDITOR (PIE)",
    hud_stop_hint: "[ESC / F5] Stop Play Mode",
    hud_controls_hint: "WASD / Arrows: Walk | Shift: Sprint | Space: Jump | C: Crouch | F: Flashlight / Interact | LMB: Mouselook",
    hud_flashlight_on: " Flashlight [F]: ON",
    hud_flashlight_off: " Flashlight [F]: OFF",
    hud_stance_stand: "STANDING (1.70m)",
    hud_stance_crouch: "CROUCHED (1.05m)",
    hud_stance_sprint: "SPRINTING (1.70m)",
    hud_ai_node: "AI-Node (LVID)",
    hud_geiger_safe: " GEIGER COUNTER: NOMINAL (0.12 µSv/h)",
    hud_geiger_warn: " WARNING — ANOMALY DETECTED NEARBY!",
    hud_geiger_danger: " DANGER — CRITICAL ANOMALY PROXIMITY!",
    hud_interact_prefix: "[F] Use / Inspect:",
    hud_inspected_badge: " PDA INSPECTION LOCKED",
    modal_title: "Launch in Anomaly 1.5.3 (64-bit Monolith Engine)",
    modal_sub: "Launches S.T.A.L.K.E.R. Anomaly 1.5.3 (64-bit Monolith Engine) in the active level at your current 3D camera coordinates.",
    modal_cmd_lbl: "Copy-ready Launch Command (CLI):",
    modal_ltx_lbl: "Generated Auto-Teleport & Debug Script (configs/scripts/studio_play_here.ltx):",
    modal_copy_btn: " Copy Command",
    modal_copied: " Copied!",
    modal_launch_now: " Launch Engine Process Now",
    modal_close: "Close"
  }
};

export function t(key) {
  return PIE_I18N.en[key] || key;
}
