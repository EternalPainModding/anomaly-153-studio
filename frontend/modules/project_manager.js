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
       getLang: () => window.currentLang,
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
    getLang,
  } = opts;

  let modal = null;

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
      modal.innerHTML = `<div style="background:#202326;border:1px solid #c58a3a;border-radius:10px;padding:18px 24px;color:#f0eee6;font-size:13px;">Loading Project Manager...</div>`;
    }
    return modal;
  }

  async function open() {
    const m = ensureModal();
    const isRu = getLang() === "ru";
    let projectLoadError = "";
    let data;
    try {
      data = await fetchJson("/api/projects");
    } catch (err) {
      projectLoadError = String(err.message || err);
      data = {};
    }
    if (projectLoadError) {
      m.innerHTML = `<div style="width:560px;max-width:96vw;background:#202326;border:1px solid #8a4a3a;border-radius:10px;padding:18px;color:#d29a86;font-size:13px;">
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
      <div style="width:940px;max-width:96vw;max-height:90vh;overflow:auto;resize:both;background:#202326;border:1px solid #8ab8b8;border-radius:10px;padding:18px;color:#e9e7de;box-shadow:0 20px 50px rgba(0,0,0,0.85);display:flex;flex-direction:column;gap:14px;">
        <div style="display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid #303438;padding-bottom:10px;">
          <div>
            <h3 style="margin:0;color:#8ab8b8;font-size:16px;">${isRu ? "Менеджер Проектов (project.anomaly) и Генератор Lua Спавна" : "Project Workspace Manager (project.anomaly) & In-Game Lua Spawn Generator"}</h3>
            <div style="font-size:11px;color:#a3a49b;margin-top:3px;">
              ${isRu ? "Базовые архивы Anomaly 1.5.3 (.db0) остаются 100% только для чтения. Каждый проект изолирован в projects/<id>/." : "Base Anomaly 1.5.3 .db0 archives stay 100% read-only. Each mod workspace is isolated in projects/<id>/."}
            </div>
          </div>
          <button class="btn" id="btnCloseProjectModal">${isRu ? "Закрыть" : "Close"}</button>
        </div>

        <div style="display:grid;grid-template-columns:1fr 1fr;gap:14px;">
          <!-- Left: Active Project Manifest & Project List -->
          <div style="background:#1d2123;border:1px solid #303438;border-radius:8px;padding:12px;display:flex;flex-direction:column;gap:8px;">
            <div style="font-size:12px;font-weight:700;color:#8ab8b8;">${isRu ? "Активный Проект (project.anomaly)" : "Active Project Manifest (project.anomaly)"}</div>
            <div style="display:grid;grid-template-columns:110px 1fr;gap:6px;align-items:center;font-size:11.5px;">
              <span style="color:#a3a49b;">Project ID:</span>
              <code style="color:#a9b287;font-weight:700;">projects/${escapeHtml(act.project_id || "default")}/project.anomaly</code>
              <span style="color:#a3a49b;">Title:</span>
              <input id="inpProjTitle" class="search-box" style="margin:0;" value="${escapeHtml(mf.title || "")}">
              <span style="color:#a3a49b;">Version:</span>
              <input id="inpProjVersion" class="search-box" style="margin:0;" value="${escapeHtml(mf.version || "0.1.0")}">
              <span style="color:#a3a49b;">Output .db0:</span>
              <input id="inpProjArchive" class="search-box" style="margin:0;" value="${escapeHtml(mf.archive_name || "zzz_default.db0")}">
            </div>
            <label style="font-size:11px;color:#a3a49b;">${isRu ? "Описание мода:" : "Mod Description:"}</label>
            <textarea id="inpProjDesc" class="search-box" style="width:100%;min-height:52px;resize:both;margin:0;font-family:sans-serif;">${escapeHtml(mf.description || "")}</textarea>
            <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:4px;">
              <button class="btn primary" id="btnSaveProjManifest" style="font-size:11px;">${isRu ? "Сохранить project.anomaly + Lua" : "Save project.anomaly & Generate Lua"}</button>
              <button class="btn" id="btnSnapProjManifest" style="font-size:11px;border-color:#8ab8b8;color:#8ab8b8;">${isRu ? "Создать Снапшот" : "Save Snapshot"}</button>
              <button class="btn primary" id="btnExportProjDb0Now" style="background:#7d8a5f;border-color:#51583b;color:#2e3527;font-size:11px;font-weight:700;">${isRu ? "Собрать .db0 Архив" : "Build & Export .db0"}</button>
            </div>

            <div style="border-top:1px solid #303438;margin-top:6px;padding-top:8px;">
              <div style="font-size:12px;font-weight:700;color:#bdbcb2;margin-bottom:6px;">${isRu ? "Все Проекты (" + projects.length + ")" : "Available Projects (" + projects.length + ")"}</div>
              <div style="max-height:135px;overflow-y:auto;display:flex;flex-direction:column;gap:5px;">
                ${projects
                  .map(
                    (p) => `
                  <div style="display:flex;justify-content:space-between;align-items:center;padding:6px 8px;background:${p.is_active ? "#174b50" : "#202326"};border:1px solid ${p.is_active ? "#8ab8b8" : "#303438"};border-radius:6px;font-size:11px;">
                    <div>
                      <strong style="color:${p.is_active ? "#a9b287" : "#f0eee6"};">${escapeHtml(p.manifest?.title || p.project_id)}</strong>
                      <span style="color:#a3a49b;"> (${escapeHtml(p.project_id)} v${escapeHtml(p.manifest?.version || "0.1.0")})</span>
                      <div style="font-size:10px;color:#777873;">3D Objects: ${p.stats?.placed_objects_count || 0} | Quests: ${p.stats?.quest_edits_count || 0} | Snapshots: ${p.stats?.snapshots_count || 0}</div>
                      ${p.stats_warning ? `<div style="font-size:10px;color:#d6a055;">Counts unreliable: ${escapeHtml(p.stats_warning)}</div>` : ""}
                      ${p.manifest_warning ? `<div style="font-size:10px;color:#d6a055;">Manifest unreliable: ${escapeHtml(p.manifest_warning)}</div>` : ""}
                    </div>
                    ${
                      p.is_active
                        ? `<span style="font-size:10px;background:#3e4630;color:#a9b287;padding:2px 6px;border-radius:4px;font-weight:700;">ACTIVE</span>`
                        : `<button class="btn btn-switch-proj" data-pid="${escapeHtml(p.project_id)}" style="padding:3px 8px;font-size:10.5px;">Switch</button>`
                    }
                  </div>`
                  )
                  .join("")}
              </div>
            </div>

            <!-- Create New Project -->
            <div style="border-top:1px solid #303438;margin-top:4px;padding-top:8px;">
              <div style="font-size:11.5px;font-weight:700;color:#d6a055;margin-bottom:4px;">${isRu ? "Создать Новый Изолированный Проект" : "Create New Isolated Mod Project"}</div>
              <div style="display:grid;grid-template-columns:1fr 1fr auto;gap:6px;">
                <input id="inpNewProjId" class="search-box" style="margin:0;font-size:11px;" placeholder="project_id (e.g. cordon_story)">
                <input id="inpNewProjTitle" class="search-box" style="margin:0;font-size:11px;" placeholder="Mod Title">
                <button class="btn primary" id="btnCreateNewProj" style="padding:4px 10px;font-size:11px;">+ Create</button>
              </div>
            </div>
          </div>

          <!-- Right: Live In-Game Lua Spawn Script Generator -->
          <div style="background:#1d2123;border:1px solid #303438;border-radius:8px;padding:12px;display:flex;flex-direction:column;gap:8px;">
            <div style="display:flex;justify-content:space-between;align-items:center;">
              <div>
                <div style="font-size:12px;font-weight:700;color:#a9b287;">${isRu ? "Генератор Lua-Скрипта Спавна в Игре" : "In-Game ALife Lua Spawn Script Generator"}</div>
                <code id="lblLuaScriptRelPath" style="font-size:10.5px;color:#a3a49b;">${escapeHtml(luaInfo.script_rel || "gamedata/scripts/mod_studio_spawns_default.script")} (${luaInfo.entity_count || 0} entities)</code>
              </div>
              <div style="display:flex;gap:6px;">
                <button class="btn" id="btnRegenLuaSpawn" style="padding:3px 8px;font-size:10.5px;">Refresh Lua</button>
                <button class="btn primary" id="btnSimLuaSpawnModal" style="padding:3px 8px;font-size:10.5px;background:#51583b;border-color:#7d8a5f;color:#f0eee6;">Simulate ALife VM</button>
                <button class="btn primary" id="btnCopyLuaSpawn" style="padding:3px 8px;font-size:10.5px;">Copy .script</button>
              </div>
            </div>
            <textarea id="txtLuaSpawnPreview" spellcheck="false" style="flex:1;width:100%;min-height:330px;resize:both;background:#202326;color:#a9b287;border:1px solid #3b4044;border-radius:6px;padding:10px;font-family:monospace;font-size:11px;line-height:1.45;">${escapeHtml(luaInfo.lua_code || "")}</textarea>
            <div style="font-size:10.5px;color:#a3a49b;">
              ${isRu ? "Этот скрипт автоматически упаковывается в .db0 и спавнит все размещённые в 3D-редакторе объекты один раз на сохранение через alife_create(section, pos, lvid, gvid)." : "Automatically packed into your .db0 build. Spawns all placed 3D objects once per savegame via alife_create(section, pos, lvid, gvid) with exact rotation and story_id."}
            </div>
          </div>
        </div>
      </div>
    `;

    doc.getElementById("btnCloseProjectModal").onclick = () => (m.style.display = "none");

    doc.getElementById("btnSaveProjManifest").onclick = async () => {
      const payload = {
        project_id: act.project_id || "default",
        title: doc.getElementById("inpProjTitle").value.trim(),
        version: doc.getElementById("inpProjVersion").value.trim(),
        archive_name: doc.getElementById("inpProjArchive").value.trim(),
        description: doc.getElementById("inpProjDesc").value.trim(),
        create_snapshot: false,
      };
      let res;
      try {
        res = await fetchJson("/api/projects/save", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
      } catch (err) {
        showToast?.(`Project save failed: ${err.message || err}`, true);
        return;
      }
      await pollConsoleLogs();
      await refreshActiveProjectBadge();
      if (res.lua_spawn_script) {
        doc.getElementById("txtLuaSpawnPreview").value = res.lua_spawn_script.lua_code || "";
      }
      showToast?.("Saved project.anomaly & updated Lua spawn script!", false);
    };

    doc.getElementById("btnSnapProjManifest").onclick = async () => {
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
        showToast?.(`Snapshot failed: ${err.message || err}`, true);
        return;
      }
      await pollConsoleLogs();
      showToast?.(`Snapshot saved: ${res.snapshot_created || "ok"}`, false);
      open();
    };

    doc.getElementById("btnExportProjDb0Now").onclick = async () => {
      await openExportDb0Modal(act.project_id || "default", doc.getElementById("inpProjArchive").value.trim());
    };

    doc.getElementById("btnSimLuaSpawnModal").onclick = async () => {
      const simRes = await runLuaPlacerSimulation(act.project_id || "default");
      if (simRes && simRes.lua_code) {
        const ta = doc.getElementById("txtLuaSpawnPreview");
        if (ta) ta.value = simRes.lua_code;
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

    doc.getElementById("btnCreateNewProj").onclick = async () => {
      const project_id = doc.getElementById("inpNewProjId").value.trim();
      const title = doc.getElementById("inpNewProjTitle").value.trim() || project_id;
      if (!project_id) {
        showToast?.("Please enter a Project ID", true);
        return;
      }
      try {
        await flushQuestGraphPersistence?.();
        await fetchJson("/api/projects/create", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ project_id, title, switch_to: true }),
        });
      } catch (err) {
        showToast?.(`Project create failed: ${err.message || err}`, true);
        return;
      }
      await resetQuestGraphForProjectSwitch?.();
      await pollConsoleLogs();
      await refreshActiveProjectBadge();
      await refreshPlacedObjectsForLevel(getCurrentLevel() || "l01_escape");
      showToast?.(`Created & switched to project '${project_id}'`, false);
      open();
    };

    m.querySelectorAll(".btn-switch-proj").forEach((btn) => {
      btn.onclick = async () => {
        const pid = btn.getAttribute("data-pid");
        try {
          await flushQuestGraphPersistence?.();
          await fetchJson("/api/projects/switch", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ project_id: pid }),
          });
        } catch (err) {
          showToast?.(`Project switch failed: ${err.message || err}`, true);
          return;
        }
        await resetQuestGraphForProjectSwitch?.();
        await pollConsoleLogs();
        await refreshActiveProjectBadge();
        await refreshPlacedObjectsForLevel(getCurrentLevel() || "l01_escape");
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
