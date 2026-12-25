/* =========================================================================
   ANOMALY STUDIO 1.5.3 — PROJECT ACTIONS (Lua Placer Simulation + .db0 Export)
   frontend/modules/project_actions.js  (M2.3 slice 18 of the frontend
   strangler split)

   Two project-workspace actions extracted verbatim (behaviour-wise) from
   frontend/studio_v010_alpha.js (old window.runLuaPlacerSimulation,
   approx. lines 715-757, and window.openExportDb0Modal, approx. lines
   788-827). All strings moved unchanged -- zero strings invented or translated here.

   Plain ES module: no DOM/fetch at load time -- every side effect goes
   through injected getters/callbacks, so it loads headless under Node and
   its deferred <script type="module"> tag loads before the classic-script
   monoliths finish. Exposed as window.createStudioProjectActions; in the
   browser a singleton window.studioProjectActions is built at module load
   and the legacy window.runLuaPlacerSimulation / window.openExportDb0Modal
   names in the monolith become thin call-time delegates to it.
   ========================================================================= */

export function createStudioProjectActions(opts = {}) {
  const fetchFn =
    opts.fetch || (typeof window !== "undefined" ? window.fetch : undefined);
  const pollConsoleLogs = opts.pollConsoleLogs || (() => Promise.resolve());
  const showToast = opts.showToast || ((msg) => {});
  const getActiveProjectId = opts.getActiveProjectId || (() => "default");
  const getStatusBadgeEl = opts.getStatusBadgeEl;
  const backendError = opts.backendError || ((_d, status) => `HTTP ${status}`);

  async function runLuaPlacerSimulation(projectId) {
    try {
      const res = await fetchFn("/api/projects/simulate_lua_spawns", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ project_id: projectId || getActiveProjectId() }),
      }).then(async (r) => {
        const d = await r.json().catch(() => null);
        if (!r.ok || !d || d.ok === false) {
          throw new Error(backendError(d, r.status));
        }
        return d;
      });
      await pollConsoleLogs();
      const badge = getStatusBadgeEl ? getStatusBadgeEl() : undefined;
      if (badge && res) {
        badge.style.display = "block";
        badge.textContent = `[${res.lua_vm || "Lua VM"}] PASS: ${res.spawned_first_update}/${res.expected_count} ALife entities spawned (0 reload duplicates) -> ${res.script_rel}`
          + ((res.warnings || []).length ? ` | WARNING: ${res.warnings.join(" ")}` : "");
      }
      if (res && res.ok) {
        showToast?.(
          `Lua Placer [${res.lua_vm}]: ${res.spawned_first_update} ALife entities spawned, 0 duplicates on reload!`
            + ((res.warnings || []).length ? ` WARNING: ${res.warnings.join(" ")}` : ""),
          Boolean((res.warnings || []).length)
        );
      } else {
        showToast?.("Lua Placer simulation warning", true);
      }
      return res;
    } catch (e) {
      const badge = getStatusBadgeEl ? getStatusBadgeEl() : undefined;
      if (badge) {
        badge.style.display = "block";
        badge.textContent =
          `Lua Placer simulation failed: ${(e && e.message) || e}. No PASS result.`;
      }
      showToast?.("Lua Placer error: " + ((e && e.message) || e), true);
      return { ok: false, error: String((e && e.message) || e) };
    }
  }

  async function openExportDb0Modal(customProjId, customArchiveName) {
    if (arguments.length === 0) {
      if (typeof window !== "undefined" && typeof window.switchTab === "function") {
        window.switchTab("pack");
      }
      showToast?.(
        "Opened Export tab — run pre-flight, then build your .db0 archive.",
        false
      );
      return { ok: true, navigated: true, tab: "pack" };
    }
    const projId = customProjId || getActiveProjectId();
    const archName = customArchiveName || `zzz_${projId.toLowerCase()}.db0`;
    if (typeof window !== "undefined" && typeof window.switchTab === "function") {
      window.switchTab("pack");
    }
    const level = (typeof window !== "undefined" && window.currentLevel) || "l01_escape";
    let pre;
    try {
      const preRes = await fetchFn("/api/preflight", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ project: projId, level }),
      });
      pre = await preRes.json().catch(() => null);
      if (!pre) throw new Error(`HTTP ${preRes.status} (no JSON response)`);
      if (typeof window.renderPreflightReport === "function") {
        window.renderPreflightReport(pre);
      }
      if (!pre.ok) {
        const s = pre.summary || {};
        showToast?.(
          `Export blocked by pre-flight: ${s.error_count || 0} error(s). See Export tab log.`, true);
        return { ok: false, error: "preflight_blocked", preflight: pre };
      }
    } catch (err) {
      showToast?.(`Pre-flight failed: ${err.message || err}`, true);
      return { ok: false, error: String(err.message || err) };
    }
    let res;
    let httpStatus = 0;
    try {
      const x = await fetchFn("/api/export_db0", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          project: projId,
          mod_name: `Anomaly_Studio_${projId}`,
          archive_name: archName,
          deploy_target: "exports",
        }),
      });
      httpStatus = x.status;
      const d = await x.json().catch(() => null);
      if (!d) throw new Error(`HTTP ${x.status} (no JSON response)`);
      res = d;
      if (!x.ok || d.ok === false) {
        if (typeof window.renderExportDb0Failure === "function") {
          window.renderExportDb0Failure(d, x.status);
        }
        showToast?.(d.error || d.message_en || `Export failed (HTTP ${x.status})`, true);
        return { ok: false, ...d };
      }
    } catch (err) {
      showToast?.(
        `.db0 export failed: ${err.message || err}. Nothing was packed.`, true);
      return { ok: false, error: String(err.message || err) };
    }
    await pollConsoleLogs();
    const log = typeof document !== "undefined"
      ? document.getElementById("packResultLog") : null;
    if (log && res.ok) {
      log.textContent = `SUCCESS!\nArchive: ${res.output_db0 || res.archive_name} (${res.size_bytes} B)\nVerified TOC entries: ${res.verified_toc_count}`;
    }
    showToast?.(
      `Exported ${res.archive_name || archName} (${res.size_bytes} B, verified TOC entries: ${res.verified_toc_count})`,
      false
    );
    return res;
  }

  const api = { runLuaPlacerSimulation, openExportDb0Modal };

  // Browser wiring: register the factory so classic-script code can build
  // additional configured instances if needed.
  if (typeof window !== "undefined" && !window.createStudioProjectActions) {
    window.createStudioProjectActions = createStudioProjectActions;
  }
  return api;
}

// Browser wiring: singleton built at module load (the deferred module loads
// before the classic-script monoliths). Every callback closes over `window`
// and is evaluated at call time, so values defined later in the monoliths
// (window.activeStudioProjectId, #lblLuaPlacerStatus3D) resolve correctly
// when the user clicks -- never at module load time. Zero dead inline copy:
// the fetch payloads, badge writes and toasts have a single implementation
// here; studio_v010_alpha.js keeps only thin call-time delegates.
if (typeof window !== "undefined" && !window.studioProjectActions) {
  window.studioProjectActions = createStudioProjectActions({
    fetch: window.fetch,
    pollConsoleLogs: window.pollConsoleLogs,
    showToast: window.showStudioToast,
    getActiveProjectId: () => window.activeStudioProjectId || "default",
    getStatusBadgeEl: () => document.getElementById("lblLuaPlacerStatus3D"),
    backendError: window.studioBackendError,
  });
}
