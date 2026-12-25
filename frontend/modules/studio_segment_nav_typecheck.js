/**
 * Anomaly 1.5.3 Studio — Segment Nav unified Pre-Flight check
 *
 * Wave 1: Tab 1 "Pre-Flight Check" uses the same VFS-backed engine as Tab 5
 * (`POST /api/preflight`), not a separate exports/gamedata typechecker path.
 */

import { studioSegmentToast as showStudioToast } from "./studio_segment_nav_toast.js";

export async function triggerXrayPreFlightTypecheck() {
  const activeLevel =
    (typeof window.currentLevel === 'string' && window.currentLevel) ||
    document.getElementById('currentLevelBadge')?.textContent?.trim() ||
    'l01_escape';
  const project = window.activeStudioProjectId || 'default';

  try {
    const resp = await fetch('/api/preflight', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ level: activeLevel, project }),
    });
    const data = await resp.json().catch(() => null);
    if (!data || !Array.isArray(data.checks)) {
      throw new Error(window.studioBackendError(data, resp.status));
    }
    const summary = (data.summary && typeof data.summary === 'object') ? data.summary : {};
    const checksRun = summary.checks_run ?? data.checks.length;
    const checksPassed = summary.checks_passed
      ?? data.checks.filter((c) => c.ok).length;
    const failedDomains = data.checks.filter((c) => !c.ok)
      .map((c) => c.domain || 'check');
    const errorLines = (Array.isArray(data.errors) ? data.errors : [])
      .slice(0, 5)
      .map((e) => {
        if (typeof e === 'string') return `• ${e}`;
        const msg = e.message_en || e.message || e.code || JSON.stringify(e);
        return `• ${msg}`;
      })
      .join('\n');
    const more = (data.errors || []).length > 5
      ? `\n• … +${data.errors.length - 5} more error(s)` : '';
    showStudioToast(
      `Unified Pre-Flight (${checksPassed}/${checksRun} checks passed)`,
      data.ok
        ? `All pre-flight domains passed for level "${activeLevel}" (${summary.warn_count ?? 0} warnings).`
        : `Blocked: ${failedDomains.join(', ') || 'unknown'}`
          + (errorLines ? `\n${errorLines}${more}` : '')
          + (data.error ? `\n${data.error}` : ''),
      !data.ok
    );
    window.dispatchEvent(new CustomEvent('xrayTypecheckCompleted', { detail: data }));
  } catch (err) {
    showStudioToast('Unified Pre-Flight Warning', String(err.message || err), true);
  }
}