/**
 * Active-project badge loader (extracted from
 * frontend/studio_v010_alpha.js in R1 -- endless-v02-014-refactor).
 *
 * Owns refreshActiveProjectBadge: /api/projects, the honest "Project: ?
 * (backend error)" state and the active-project snapshot application.
 * The classic shell keeps only a thin call-time delegate; this ES module is
 * loaded before the shell and publishes window.refreshActiveProjectBadge.
 */

  window.refreshActiveProjectBadge = async function () {
    try {
      const r = await fetch("/api/projects");
      const data = await r.json().catch(() => null);
      if (!r.ok || !data || !data.ok) {
        // Paket AM: was silent -- the badge kept naming the
        // previous project as if it were confirmed current.
        const btn = document.getElementById("btnV010ProjectMgr");
        if (btn) {
          btn.textContent = "Project: ?"
            + " (backend error)";
          btn.title = "Active project could not be loaded ("
            + window.studioBackendError(data, r.status)
            + "). The previous project name is not shown because it may be stale.";
        }
        return;
      }
      if (data && data.ok) {
        if (typeof window.applyActiveProjectSnapshot === "function") {
          window.applyActiveProjectSnapshot(data);
        } else {
          window.activeStudioProjectId = data.active_project || "default";
          if (Number.isInteger(data.project_generation)) {
            window.activeStudioProjectGeneration = data.project_generation;
          }
        }
        const btn = document.getElementById("btnV010ProjectMgr");
        const count = data.active_summary?.stats?.placed_objects_count ?? 0;
        if (btn) {
          btn.textContent = "Project: " + window.activeStudioProjectId + ` (${count})`;
          btn.title = "";
        }
      }
    } catch (e) {
      const btn = document.getElementById("btnV010ProjectMgr");
      if (btn) {
        btn.textContent = "Project: ?"
          + " (backend error)";
        btn.title = "Active project could not be loaded ("
          + String((e && e.message) || e)
          + "). The previous project name is not shown because it may be stale.";
      }
    }
  };
