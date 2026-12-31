/* =========================================================================
   ANOMALY STUDIO 1.5.3 — PROJECT WORKSPACE MANAGER (project.anomaly)
   frontend/modules/project_manager.js  (M2.3 slice 15 of the frontend
   strangler split)

   Modal for the active-project manifest (project.anomaly), the available
   projects list, project create / switch / snapshot, the in-game ALife Lua
   spawn script generator / preview / copy, and one-click .db0 export.

   Extracted verbatim (behaviour-wise) from
   frontend/studio_v010_alpha.js (old window.openProjectManagerModal,
   approx. lines 809-1091). All strings (EN + RU opt-in via getLang()) moved
   unchanged -- zero strings invented or translated here.

   Plain ES module: no DOM/fetch at load time -- every browser access goes
   through injected getters/callbacks, so it loads headless under Node and
   its deferred <script type="module"> tag loads before the classic-script
   monoliths finish. Exposed as window.createStudioProjectManager.

   Usage:
     const mgr = createStudioProjectManager({
       doc: document,
       fetchJson: window.studioFetchJson,
       showToast: window.showStudioToast,
       pollConsoleLogs: window.pollConsoleLogs,
       refreshActiveProjectBadge: window.refreshActiveProjectBadge,
       runLuaPlacerSimulation: window.runLuaPlacerSimulation,
       openExportDb0Modal: window.openExportDb0Modal,
       flushQuestGraphPersistence: window.flushQuestGraphPersistence,
       resetQuestGraphForProjectSwitch: window.resetQuestGraphForProjectSwitch,
       refreshPlacedObjectsForLevel: window.refreshPlacedObjectsForLevel,
       getCurrentLevel: () => window.currentLevel,
       escapeHtml: window.escapeHtml,
       copyText: window.studioCopyText,
     });
     await mgr.open();
   ========================================================================= */
export function createStudioProjectManager(opts = {}) {
  const {
    doc,
    fetchJson,
    showToast,
    pollConsoleLogs,
    refreshActiveProjectBadge,
    runLuaPlacerSimulation,
    openExportDb0Modal,
    flushQuestGraphPersistence,
    resetQuestGraphForProjectSwitch,
    refreshPlacedObjectsForLevel,
    getCurrentLevel,
    escapeHtml,
    copyText,
  } = opts;

  let modal = null; const breakablePath = (value) => escapeHtml(String(value)).replace(/\//g, "/<wbr>");
  function ensureModal() {
    if (!modal) {
      modal = doc.createElement("div");
      modal.id = "v010ProjectModal";
      modal.style.cssText =
        "position:fixed;inset:0;background:rgba(0,0,0,0.78);z-index:10030;display:flex;align-items:center;justify-content:center;padding:16px;";
      doc.body.appendChild(modal);
    }
    modal.style.display = "flex";
    if (!modal.innerHTML) {
      modal.innerHTML = `<div style="background:#202326;border:1px solid #c58a3a;border-radius:2px;padding:18px 24px;color:#f0eee6;font-size:13px;">Loading Project Manager...</div>`;
    }
    return modal;
  }
  async function open() {
    const m = ensureModal();
    let projectLoadError = "";
    let data;
    try {
      data = await fetchJson("/api/projects");
    } catch (err) {
      projectLoadError = String(err.message || err);
      data = {};
    }
    if (projectLoadError) {
      m.innerHTML = `<div style="width:560px;max-width:96vw;background:#202326;border:1px solid #8a4a3a;border-radius:2px;padding:18px;color:#d29a86;font-size:13px;">
        <strong>Project Manager could not be loaded:</strong> ${escapeHtml(projectLoadError)}<br><br>
        No project data is shown and nothing can be saved from this state.
        <div style="margin-top:12px;display:flex;gap:8px;justify-content:flex-end;">
          <button class="btn" id="btnRetryProjectModal">Retry</button>
          <button class="btn" id="btnCloseProjectModalErr">Close</button>
        </div></div>`;
      doc.getElementById("btnRetryProjectModal").onclick = () => open();
      doc.getElementById("btnCloseProjectModalErr").onclick = () => (m.style.display = "none");
      return;
    }
    const act = data.active_summary || {};
    const mf = act.manifest || {};
    const luaInfo = data.lua_spawn_script || {};
    const projects = data.projects || [];
    m.style.display = "flex";
    m.innerHTML = `
      <div style="width:1180px;max-width:96vw;max-height:92vh;overflow:auto;resize:both;background:#202326;border:1px solid #8ab8b8;border-radius:2px;padding:18px;color:#e9e7de;box-shadow:0 20px 50px rgba(0,0,0,0.85);display:flex;flex-direction:column;gap:14px;">
        <div class="modal-header-row" style="border-bottom:1px solid #303438;padding-bottom:10px;">
          <div class="modal-header-main">
            <h3 style="margin:0;color:#8ab8b8;font-size:16px;">Project Workspace Manager (project.anomaly) & In-Game Lua Spawn Generator</h3>
            <div style="font-size:11px;color:#a3a49b;margin-top:3px;">
              Base Anomaly 1.5.3 .db0 archives stay 100% read-only. Each mod workspace is isolated in ${escapeHtml("projects/<id>/")}.
            </div>
          </div>
          <div class="modal-header-actions">
            <button class="btn" id="btnCloseProjectModal">Close</button>
          </div>
        </div>

        <div style="display:grid;grid-template-columns:minmax(420px,1.05fr) minmax(380px,0.95fr);gap:14px;">
          <!-- Left: Active Project Manifest & Project List -->
          <div style="background:#1d2123;border:1px solid #303438;border-radius:2px;padding:12px;display:flex;flex-direction:column;gap:8px;min-width:0;">
            <div style="font-size:12px;font-weight:700;color:#8ab8b8;">Active Project Manifest (project.anomaly)</div>
            <div style="display:grid;grid-template-columns:110px minmax(0,1fr);gap:6px;align-items:center;font-size:11.5px;">
              <span style="color:#a3a49b;">Project ID:</span>
              <code style="color:#a9b287;font-weight:700;min-width:0;overflow-wrap:anywhere;">${breakablePath(`projects/${act.project_id || "default"}/project.anomaly`)}</code>
              <span style="color:#a3a49b;">Title:</span>
              <input id="inpProjTitle" class="search-box" style="margin:0;" value="${escapeHtml(mf.title || "")}">
              <span style="color:#a3a49b;">Version:</span>
              <input id="inpProjVersion" class="search-box" style="margin:0;" value="${escapeHtml(mf.version || "0.1.0")}">
              <span style="color:#a3a49b;">Output .db0:</span>
              <input id="inpProjArchive" class="search-box" style="margin:0;" value="${escapeHtml(mf.archive_name || "zzz_default.db0")}">
            </div>
            <label style="font-size:11px;color:#a3a49b;">Mod Description:</label>
            <textarea id="inpProjDesc" class="search-box" style="width:100%;min-height:52px;resize:both;margin:0;font-family:sans-serif;">${escapeHtml(mf.description || "")}</textarea>
            <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:4px;">
              <button class="btn primary" id="btnSaveProjManifest" style="font-size:11px;">Save project.anomaly & Generate Lua</button>
              <button class="btn" id="btnSnapProjManifest" style="font-size:11px;border-color:#8ab8b8;color:#8ab8b8;">Save Snapshot</button>
              <button class="btn primary" id="btnExportProjDb0Now" style="background:#7d8a5f;border-color:#51583b;color:#2e3527;font-size:11px;font-weight:700;">Build & Export .db0</button>
            </div>

            <div style="border-top:1px solid #303438;margin-top:6px;padding-top:8px;">
              <div style="font-size:12px;font-weight:700;color:#bdbcb2;margin-bottom:6px;">${"Available Projects (" + projects.length + ")"}</div>
              <div style="max-height:135px;overflow-y:auto;display:flex;flex-direction:column;gap:5px;">
                ${projects
                  .map(
                    (p) => `
                  <div style="display:flex;justify-content:space-between;align-items:center;padding:6px 8px;background:${p.is_active ? "#174b50" : "#202326"};border:1px solid ${p.is_active ? "#8ab8b8" : "#303438"};border-radius:2px;font-size:11px;">
                    <div>
                      <strong style="color:${p.is_active ? "#a9b287" : "#f0eee6"};">${escapeHtml(p.manifest?.title || p.project_id)}</strong>
                      <span style="color:#a3a49b;"> (${escapeHtml(p.project_id)} v${escapeHtml(p.manifest?.version || "0.1.0")})</span>
                      <div style="font-size:10px;color:#777873;">3D Objects: ${p.stats?.placed_objects_count || 0} | Quests: ${p.stats?.quest_edits_count || 0} | Snapshots: ${p.stats?.snapshots_count || 0}</div>
                      ${p.stats_warning ? `<div style="font-size:10px;color:#d6a055;">Counts unreliable: ${escapeHtml(p.stats_warning)}</div>` : ""}
                      ${p.manifest_warning ? `<div style="font-size:10px;color:#d6a055;">Manifest unreliable: ${escapeHtml(p.manifest_warning)}</div>` : ""}
                    </div>
                    ${
                      p.is_active
                        ? `<span style="font-size:10px;background:#3e4630;color:#a9b287;padding:2px 6px;border-radius:2px;font-weight:700;">ACTIVE</span>`
                        : `<button class="btn btn-switch-proj" data-pid="${escapeHtml(p.project_id)}" style="padding:3px 8px;font-size:10.5px;">Switch</button>`
                    }
                  </div>`
                  )
                  .join("")}
              </div>
            </div>

            <!-- Create New Project -->
            <div style="border-top:1px solid #303438;margin-top:4px;padding-top:8px;">
              <div style="font-size:11.5px;font-weight:700;color:#d6a055;margin-bottom:4px;">Create New Isolated Mod Project</div>
              <div style="display:grid;grid-template-columns:1fr 1fr auto;gap:6px;">
                <input id="inpNewProjId" class="search-box" style="margin:0;font-size:11px;" placeholder="project_id (e.g. cordon_story)">
                <input id="inpNewProjTitle" class="search-box" style="margin:0;font-size:11px;" placeholder="Mod Title">
                <button class="btn primary" id="btnCreateNewProj" style="padding:4px 10px;font-size:11px;">+ Create</button>
              </div>
            </div>
          </div>

          <!-- Right: Live In-Game Lua Spawn Script Generator -->
          <div style="background:#1d2123;border:1px solid #303438;border-radius:2px;padding:12px;display:flex;flex-direction:column;gap:8px;min-width:0;">
            <div style="display:flex;flex-direction:column;gap:8px;min-width:0;">
              <div style="min-width:0;">
                <div id="lblLuaSpawnTitle" style="font-size:12px;font-weight:700;color:#a9b287;">In-Game ALife Lua Spawn Script Generator</div>
                <code id="lblLuaScriptRelPath" style="font-size:10.5px;color:#a3a49b;overflow-wrap:anywhere;">${breakablePath(luaInfo.script_rel || "gamedata/scripts/mod_studio_spawns_default.script")} (${luaInfo.entity_count || 0} entities)</code>
              </div>
              <div style="display:flex;gap:6px;flex-wrap:wrap;justify-content:flex-end;">
                <button class="btn" id="btnRegenLuaSpawn" style="padding:3px 8px;font-size:10.5px;">Refresh Lua</button>
                <button class="btn primary" id="btnSimLuaSpawnModal" style="padding:3px 8px;font-size:10.5px;background:#51583b;border-color:#7d8a5f;color:#f0eee6;">Simulate ALife VM</button>
                <button class="btn primary" id="btnCopyLuaSpawn" style="padding:3px 8px;font-size:10.5px;">Copy .script</button>
              </div>
            </div>
            <textarea id="txtLuaSpawnPreview" spellcheck="false" style="flex:1;width:100%;min-height:330px;resize:both;background:#202326;color:#a9b287;border:1px solid #3b4044;border-radius:2px;padding:10px;font-family:monospace;font-size:11px;line-height:1.45;">${escapeHtml(luaInfo.lua_code || "")}</textarea>
            <div style="font-size:10.5px;color:#a3a49b;">
              Automatically packed into your .db0 build. Spawns all placed 3D objects once per savegame via alife_create(section, pos, lvid, gvid) with exact rotation and story_id.
            </div>
          </div>
        </div>
      </div>
    `;

    doc.getElementById("btnCloseProjectModal").onclick = () => (m.style.display = "none");

    const btnSaveManifest = doc.getElementById("btnSaveProjManifest");
    btnSaveManifest.onclick = async () => {
      if (btnSaveManifest.disabled) return;
      const payload = {
        project_id: act.project_id || "default",
        title: doc.getElementById("inpProjTitle").value.trim(),
        version: doc.getElementById("inpProjVersion").value.trim(),
        archive_name: doc.getElementById("inpProjArchive").value.trim(),
        description: doc.getElementById("inpProjDesc").value.trim(),
        create_snapshot: false,
      };
      btnSaveManifest.disabled = true;
      let res;
      try {
        res = await fetchJson("/api/projects/save", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
      } catch (err) {
        btnSaveManifest.disabled = false;
        showToast?.(`Project save failed: ${err.message || err}`, true);
        return;
      }
      btnSaveManifest.disabled = false;
      await pollConsoleLogs();
      await refreshActiveProjectBadge();
      if (res.lua_spawn_script) {
        doc.getElementById("txtLuaSpawnPreview").value = res.lua_spawn_script.lua_code || "";
      }
      const saveWarnings = Array.isArray(res.warnings) ? res.warnings : [];
      showToast?.(
        "Saved project.anomaly & updated Lua spawn script!"
          + (saveWarnings.length ? ` Warning: ${saveWarnings.join(" ")}` : ""),
        saveWarnings.length > 0
      );
    };

    const btnSnapManifest = doc.getElementById("btnSnapProjManifest");
    btnSnapManifest.onclick = async () => {
      if (btnSnapManifest.disabled) return;
      btnSnapManifest.disabled = true;
      let res;
      try {
        res = await fetchJson("/api/projects/save", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            project_id: act.project_id || "default",
            title: doc.getElementById("inpProjTitle").value.trim(),
            version: doc.getElementById("inpProjVersion").value.trim(),
            archive_name: doc.getElementById("inpProjArchive").value.trim(),
            description: doc.getElementById("inpProjDesc").value.trim(),
            create_snapshot: true,
            snapshot_label: "manual",
          }),
        });
      } catch (err) {
        btnSnapManifest.disabled = false;
        showToast?.(`Snapshot failed: ${err.message || err}`, true);
        return;
      }
      btnSnapManifest.disabled = false;
      await pollConsoleLogs();
      showToast?.(`Snapshot saved: ${res.snapshot_created || "ok"}`, false);
      open();
    };

    const btnExportNow = doc.getElementById("btnExportProjDb0Now");
    btnExportNow.onclick = async () => {
      if (btnExportNow.disabled) return;
      btnExportNow.disabled = true;
      try {
        await openExportDb0Modal(act.project_id || "default", doc.getElementById("inpProjArchive").value.trim());
      } catch (err) {
        showToast?.(`Export failed: ${(err && err.message) || err}`, true);
      } finally {
        btnExportNow.disabled = false;
      }
    };

    const btnSimLua = doc.getElementById("btnSimLuaSpawnModal");
    btnSimLua.onclick = async () => {
      if (btnSimLua.disabled) return;
      btnSimLua.disabled = true;
      try {
        const simRes = await runLuaPlacerSimulation(act.project_id || "default");
        if (simRes && simRes.lua_code) {
          const ta = doc.getElementById("txtLuaSpawnPreview");
          if (ta) ta.value = simRes.lua_code;
        }
      } catch (err) {
        showToast?.(`Lua Placer simulation failed: ${(err && err.message) || err}`, true);
      } finally {
        btnSimLua.disabled = false;
      }
    };

    doc.getElementById("btnRegenLuaSpawn").onclick = async () => {
      let res;
      try {
        res = await fetchJson("/api/projects/generate_lua_spawns", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ project_id: act.project_id || "default" }),
        });
      } catch (err) {
        showToast?.(
          `Lua spawn script was NOT regenerated: ${err.message || err} -- the preview still shows the previous script.`,
          true);
        return;
      }
      doc.getElementById("txtLuaSpawnPreview").value = res.lua_code || "";
      doc.getElementById("lblLuaScriptRelPath").textContent = `${res.script_rel} (${res.entity_count} entities)`;
      showToast?.(`Generated ${res.script_rel} (${res.entity_count} entities)`
        + ((res.warnings || []).length ? ` WARNING: ${res.warnings.join(" ")}` : ""),
        Boolean((res.warnings || []).length));
    };

    doc.getElementById("btnCopyLuaSpawn").onclick = async () => {
      const code = doc.getElementById("txtLuaSpawnPreview")?.value || "";
      const res = await copyText(code);
      showToast?.(res.ok
        ? "Copied Lua spawn script to clipboard!"
        : `Copy failed (${res.error}) — select the script text and copy it manually.`,
        !res.ok);
    };

    const btnCreateNewProj = doc.getElementById("btnCreateNewProj");
    btnCreateNewProj.onclick = async () => {
      if (btnCreateNewProj.disabled) return;
      const project_id = doc.getElementById("inpNewProjId").value.trim();
      const title = doc.getElementById("inpNewProjTitle").value.trim() || project_id;
      if (!project_id) {
        showToast?.("Please enter a Project ID", true);
        return;
      }
      btnCreateNewProj.disabled = true;
      let createRes;
      try {
        await flushQuestGraphPersistence?.();
        createRes = await fetchJson("/api/projects/create", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ project_id, title, switch_to: true }),
        });
      } catch (err) {
        btnCreateNewProj.disabled = false;
        showToast?.(`Project create failed: ${err.message || err}`, true);
        return;
      }
      btnCreateNewProj.disabled = false;
      if (!createRes || createRes.ok === false) {
        const reason = (createRes && (createRes.error || createRes.message_en)) || "Project create was not confirmed by the backend.";
        showToast?.(`Project create failed: ${reason}`, true);
        open();
        return;
      }
      if (typeof globalThis.applyActiveProjectSnapshot === "function") {
        globalThis.applyActiveProjectSnapshot({ active_project: createRes?.active_project || project_id, project_generation: createRes?.project_generation }, { projectSwitch: true });
      }
      await resetQuestGraphForProjectSwitch?.();
      await pollConsoleLogs();
      await refreshActiveProjectBadge();
      await refreshPlacedObjectsForLevel(getCurrentLevel() || "l01_escape");
      await globalThis.seedPlacedObjectHistory?.();
      showToast?.(`Created & switched to project '${project_id}'`, false);
      open();
    };

    m.querySelectorAll(".btn-switch-proj").forEach((btn) => {
      btn.onclick = async () => {
        const pid = btn.getAttribute("data-pid");
        let switchRes;
        try {
          await flushQuestGraphPersistence?.();
          switchRes = await fetchJson("/api/projects/switch", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ project_id: pid }),
          });
        } catch (err) { showToast?.(`Project switch failed: ${err.message || err}`, true); return; }
        if (!switchRes || switchRes.ok === false) {
          return showToast?.(`Project switch failed: ${(switchRes && (switchRes.error || switchRes.code)) || "unknown error"}`, true);
        }
        if (typeof globalThis.applyActiveProjectSnapshot === "function") {
          globalThis.applyActiveProjectSnapshot({
            active_project: switchRes?.active_project || pid,
            project_generation: switchRes?.project_generation,
          }, { projectSwitch: true });
        }
        await resetQuestGraphForProjectSwitch?.();
        await pollConsoleLogs();
        await refreshActiveProjectBadge();
        await refreshPlacedObjectsForLevel(getCurrentLevel() || "l01_escape");
        await globalThis.seedPlacedObjectHistory?.();
        showToast?.(`Switched active project to '${pid}'`, false);
        open();
      };
    });
  }

  return { open };
}

// Browser wiring: factory on window for the classic-script monoliths. The
// monolith builds its configured instance at call time (the deferred module
// loads before the classic scripts; the 3D viewport may not exist yet).
if (typeof window !== "undefined") {
  window.createStudioProjectManager = createStudioProjectManager;
}
