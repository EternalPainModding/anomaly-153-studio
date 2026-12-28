/** frontend/modules/quest_graph_inspector_helpers.js (M3b)
 * Shared helpers for the quest inspector: HTML escaping and the guided
 * reward Goodwill reader. Window/DOM access only at call time; loads
 * headless under Node. The thin quest_graph_inspector.js shell and the
 * kind/quest/tips inspector modules import these helpers.
 */
"use strict";

import { parseRewardGoodwill } from "./quest_reward_input.js";

export function readRewardGoodwillField() {
  const input = document.getElementById("qiRewardGoodwill");
  const parsed = parseRewardGoodwill(input ? input.value : "");
  const msg = document.getElementById("qiSaveMsg");
  if (!parsed.ok) {
    if (msg) {
      msg.textContent = `Reward goodwill: ${parsed.error}`;
      msg.style.color = "#d29a86";
    }
    return null;
  }
  if (msg) msg.style.color = "#a9b287";
  return parsed.value;
}

export function escapeHtml(value) {
  if (typeof window !== "undefined" && typeof window.escapeHtml === "function") {
    return window.escapeHtml(value);
  }
  if (value === null || value === undefined) return "";
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}
