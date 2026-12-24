/**
 * Anomaly 1.5.3 Studio — Segment Nav X-Ray Pre-Flight Typecheck
 *
 * Extracted from `frontend/studio_segment_nav.js` (whole-file M2.3 split).
 *
 * Owns `triggerXrayPreFlightTypecheck()` — POST `/api/quests/typecheck` with
 * the 7-check payload (ltx_sections, dialogs_xml, task_manager, infoportions,
 * spawn_story_ids, patrol_graphs, script_syntax), renders the passed/failed
 * summary and error lines (5-line cap), and dispatches
 * `xrayTypecheckCompleted`.
 *
 * Imports `studioSegmentToast` (from `studio_segment_nav_toast.js`) as its
 * local `showStudioToast`, matching the IIFE-local binding the code had
 * before extraction. English (EN) only. Loads headless under Node (no DOM
 * access at import time).
 */

import { studioSegmentToast as showStudioToast } from "./studio_segment_nav_toast.js";

export async function triggerXrayPreFlightTypecheck() {
  const autoStart = Boolean(document.getElementById('chkQuestAutoStart')?.checked);
  const activeLevel =
    (typeof window.currentLevel === 'string' && window.currentLevel) ||
    document.getElementById('currentLevelBadge')?.textContent?.trim() ||
    'l01_escape';

  try {
    const resp = await fetch('/api/quests/typecheck', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        level: activeLevel,
        auto_start_test_mode: autoStart,
        checks: [
          'ltx_sections',
          'dialogs_xml',
          'task_manager',
          'infoportions',
          'spawn_story_ids',
          'patrol_graphs',
          'script_syntax'
        ]
      })
    });
    const data = await resp.json().catch(() => null);
    if (!resp.ok || !data || !Array.isArray(data.checks)) {
      throw new Error(window.studioBackendError(data, resp.status));
    }
    const summary = (data.summary && typeof data.summary === 'object') ? data.summary : {};
    const checksCount = summary.total_checks ?? data.checks.length;
    const passedCount = summary.passed_checks ?? data.checks.filter(c => c.ok).length;
    const failedChecks = data.checks.filter(c => !c.ok);
    const allErrorLines = Array.isArray(data.errors) ? data.errors : [];
    // Paket AP: the 5-line cap was silent.
    const errorLines = allErrorLines.slice(0, 5)
      .map(e => `• ${e}`).join('\n')
      + (allErrorLines.length > 5
        ? `\n• … +${allErrorLines.length - 5} more error(s)` : '');
    showStudioToast(
      `X-Ray Pre-Flight Typecheck (${passedCount}/${checksCount} Checks OK)`,
      data.ok
        ? `All checks passed for level "${activeLevel}" (${summary.warning_count ?? 0} warnings).`
        : `Failed: ${failedChecks.map(c => c.id || c.name || 'check').join(', ') || 'unknown'}` +
          (errorLines ? `\n${errorLines}` : '') +
          (data.error ? `\n${data.error}` : ''),
      !data.ok
    );
    window.dispatchEvent(new CustomEvent('xrayTypecheckCompleted', { detail: data }));
  } catch (err) {
    showStudioToast('X-Ray Pre-Flight Typecheck Warning', String(err.message || err), true);
  }
}
