/* Quests overview failure state (M2.3 follow-up).
 *
 * Single owner for the quests overview failure banner: the graph badge,
 * the validation badge/panel and the sidebar list all get a readable,
 * non-loading error message instead of stale/ellipsis copy. The campaign
 * selector itself is wired by the overview loader (it owns the campaign
 * list); this module exports the full message and the list renderer.
 * DOM/fetch only at call time; loads headless under Node.
 */
import { state } from "./quest_graph_state.js";

export const QUESTS_ERROR_FULL_MESSAGE =
  "Campaigns unavailable — backend error, reopen tab to retry";

export function renderQuestsOverviewError(listEl) {
  if (!listEl) return;
  listEl.innerHTML =
    '<div style="padding:14px 12px;color:#a3a49b;font-size:12px;line-height:1.55;">' +
    '<div style="font-weight:700;color:#e9e7de;margin-bottom:4px;">Quest data unavailable (backend error)</div>' +
    "<div>The quest/dialog overview could not be loaded. Reopen the Quests tab to retry. No graph was loaded.</div>" +
    "</div>";
}

export function applyQuestsOverviewError() {
  const badge = document.getElementById("qGraphBadge");
  if (badge) badge.textContent = "Quest data unavailable (backend error)";

  const validationBadge = document.getElementById("qValidationBadge");
  if (validationBadge) {
    validationBadge.textContent = "Validation: unavailable";
    validationBadge.style.color = "#d29a86";
    validationBadge.style.borderColor = "#5b332a";
  }

  const panel = document.getElementById("qValidationPanel");
  if (panel) {
    panel.textContent =
      `Quest data unavailable (${QUESTS_ERROR_FULL_MESSAGE}). Validation could not run; `
      + "reopen the Quests tab to retry. No graph was loaded.";
    panel.style.display = "block";
  }

  state.questsOverviewError = true;
}