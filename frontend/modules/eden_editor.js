/* =========================================================================
   ANOMALY STUDIO 1.5.3 — ZONE 3D DIRECTOR (ARMA EDEN-STYLE 3D BUILDER)
   frontend/modules/eden_editor.js  (M2.3 slice 27 of the frontend strangler split)

   The "Zone 3D Director" toolbar for the Map tab: place waypoints, trigger
   zones and quest targets on the 3D terrain, drag existing markers, link
   waypoints, inspect/edit/delete entities, compile the campaign to LTX +
   String-Table XML via POST /api/eden/save, and load/save per level via
   GET/POST /api/eden/<level>.

   All DOM/3D/network access is injected, so the module runs headless under
   Node with a fake DOM + THREE stub (see tests/m23_eden_editor_node_test.js).
   The classic monolith keeps only the composition root and calls inject().

   Usage:
     const eden = createStudioEdenEditor({
       window, document,
       getLevel: () => currentLevelName,
       getScene: () => mapScene,
       getCamera: () => mapCamera,
       getControls: () => mapControls,
       fetchJson: (url, init) => studioFetchJson(url, init),
       toast: (msg, isWarn) => showStudioToast(msg, isWarn),
       escapeHtml,
     });
     eden.inject();       // idempotent; installs toolbar + pointer wiring
     eden.syncForLevel(l); // load/replace the campaign for a level
     eden.rebuild();        // re-create the 3D group from campaign state

   Exposed in the browser as `window.createStudioEdenEditor`.
   ========================================================================= */

const DEFAULT_LEVEL = "l01_escape";

function defaultEscapeHtml(value) {
  if (value === null || value === undefined) return "";
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function createStudioEdenEditor(opts = {}) {
  const win = opts.window
    || (typeof window !== "undefined" ? window : undefined);
  const doc = opts.document
    || (typeof document !== "undefined" ? document : undefined);
  const getLevel = opts.getLevel
    || (() => win?.currentLevelName || DEFAULT_LEVEL);
  const getScene = opts.getScene
    || (() => win?.mapScene || null);
  const getCamera = opts.getCamera
    || (() => win?.mapCamera || null);
  const getControls = opts.getControls
    || (() => win?.mapControls || null);
  const fetchJson = opts.fetchJson
    || ((url, init) => (win?.studioFetchJson
      ? win.studioFetchJson(url, init)
      : fetch(url, init)));
  const toast = opts.toast
    || ((msg, isWarn) => (win?.showStudioToast || console.error)(msg, isWarn));
  const escapeHtml = opts.escapeHtml || defaultEscapeHtml;

  // "" | "waypoint" | "trigger" | "task" | "link"
  let mode = "";
  let campaign = {
    level: DEFAULT_LEVEL,
    mission_name: "Operation_Escape",
    entities: [],
    links: [],
  };
  let group3D = null;
  let linkStartId = null;
  let selectedEntity = null;
  let lastCheckedLevel = "";

  function rebuild() {
    const badge = doc?.getElementById("edenCountBadge");
    if (badge) badge.textContent = String((campaign.entities || []).length);
    if (!getScene() || !win?.THREE) return;
    const THREE = win.THREE;
    if (group3D) getScene().remove(group3D);
    group3D = new THREE.Group();
    group3D.name = "ArmaEden3DGroup";

    const entMap = {};
    (campaign.entities || []).forEach((e) => {
      entMap[e.id] = e;
      const [x, y, z] = e.pos || [0, 0, 0];

      if (e.type === "waypoint") {
        // Golden Arma-style diamond beacon + vertical pole
        const g = new THREE.Group();
        g.position.set(x, y, z);
        g.userData = { edenId: e.id };
        const pole = new THREE.Mesh(
          new THREE.CylinderGeometry(0.12, 0.12, 3.2, 8),
          new THREE.MeshBasicMaterial({ color: 0xd6a055 })
        );
        pole.position.y = 1.6;
        const diamond = new THREE.Mesh(
          new THREE.OctahedronGeometry(1.1, 0),
          new THREE.MeshBasicMaterial({ color: 0xc58a3a, wireframe: false })
        );
        diamond.position.y = 3.4;
        g.add(pole, diamond);
        group3D.add(g);
      } else if (e.type === "trigger") {
        // Translucent Cyan/Green Trigger Hemisphere + Ring
        const rad = Math.max(2, Number(e.radius || 12));
        const g = new THREE.Group();
        g.position.set(x, y, z);
        g.userData = { edenId: e.id };
        const dome = new THREE.Mesh(
          new THREE.SphereGeometry(rad, 24, 16, 0, Math.PI * 2, 0, Math.PI / 2),
          new THREE.MeshBasicMaterial({
            color: 0x7d8a5f,
            transparent: true,
            opacity: 0.22,
            side: THREE.DoubleSide,
          })
        );
        const wire = new THREE.Mesh(
          new THREE.CylinderGeometry(rad, rad, 0.4, 28, 1, true),
          new THREE.MeshBasicMaterial({ color: 0xa9b287, wireframe: true })
        );
        g.add(dome, wire);
        group3D.add(g);
      } else if (e.type === "task") {
        // Purple/Blue Task Objective Pillar
        const g = new THREE.Group();
        g.position.set(x, y, z);
        g.userData = { edenId: e.id };
        const box = new THREE.Mesh(
          new THREE.BoxGeometry(1.8, 1.8, 1.8),
          new THREE.MeshBasicMaterial({ color: 0x8ab8b8 })
        );
        box.position.y = 2.6;
        g.add(box);
        group3D.add(g);
      }
    });

    // Draw 3D Sync / Waypoint Lines
    (campaign.links || []).forEach((lk) => {
      const a = entMap[lk.from];
      const b = entMap[lk.to];
      if (!a || !b) return;
      const p1 = new THREE.Vector3(a.pos[0], a.pos[1] + 2.5, a.pos[2]);
      const p2 = new THREE.Vector3(b.pos[0], b.pos[1] + 2.5, b.pos[2]);
      const geom = new THREE.BufferGeometry().setFromPoints([p1, p2]);
      const color = a.type === "waypoint" && b.type === "waypoint"
        ? 0xd6a055
        : 0x8ab8b8;
      const line = new THREE.Line(
        geom,
        new THREE.LineBasicMaterial({ color, linewidth: 3 })
      );
      group3D.add(line);
    });

    const dirBar = doc?.getElementById("edenToolbarBar");
    group3D.visible = Boolean(dirBar && dirBar.style.display !== "none");
    win.edenGroup3D = group3D;
    getScene().add(group3D);
  }

  function showInspector(ent) {
    const insp = doc?.getElementById("spawnInspector");
    if (!insp) return;
    insp.innerHTML = `
      <div style="background:#3e4630;padding:8px 10px;border-radius:6px;margin-bottom:10px;color:#e9e7de;font-weight:700;font-size:12px;">
        Zone 3D Director Object: ${escapeHtml(String(ent.type || "").toUpperCase())} (${escapeHtml(ent.id)})
      </div>
      <div style="display:flex;flex-direction:column;gap:8px;font-size:12px;">
        <label>Label / Name:
          <input type="text" id="edName" class="search-box" value="${escapeHtml(ent.name || "")}">
        </label>
        <div style="font-size:11px;color:#a3a49b;">3D-Pos: (${(ent.pos || []).map((v) => Number(v) || 0).join(", ")}) · AI-Node LVID: <b>${Number(ent.lvid) || 0}</b> · GVID: <b>${Number(ent.gvid) || 0}</b></div>
        ${
          ent.type === "trigger"
            ? `<label>Trigger Radius (m):
                 <input type="number" id="edRadius" class="search-box" value="${Number(ent.radius) || 12}" step="1">
               </label>
               <label>Trigger Condition (sr_idle):
                 <select id="edTrigCond" class="search-box">
                   <option value="on_actor_inside" ${ent.trigger_cond === "on_actor_inside" ? "selected" : ""}>on_actor_inside (Player enters zone)</option>
                   <option value="on_actor_outside" ${ent.trigger_cond === "on_actor_outside" ? "selected" : ""}>on_actor_outside (Actor leaves zone)</option>
                   <option value="on_npc_in_zone" ${ent.trigger_cond === "on_npc_in_zone" ? "selected" : ""}>on_npc_in_zone (NPC enters zone)</option>
                 </select>
               </label>`
            : ""
        }
        ${
          ent.type === "waypoint"
            ? `<label>AI Waypoint Behavior (State):
                 <select id="edMoveState" class="search-box">
                   <option value="patrol" ${ent.move_state === "patrol" ? "selected" : ""}>PATROL (Standard patrol)</option>
                   <option value="assault" ${ent.move_state === "assault" ? "selected" : ""}>ASSAULT (Seek & destroy)</option>
                   <option value="sneak" ${ent.move_state === "sneak" ? "selected" : ""}>STEALTH (Sneak)</option>
                   <option value="guard" ${ent.move_state === "guard" ? "selected" : ""}>GUARD (Hold position)</option>
                 </select>
               </label>`
            : ""
        }
        ${
          ent.type === "task"
            ? `<label>Quest Title (EN):
                 <input type="text" id="edTitleEn" class="search-box" value="${escapeHtml(ent.title_en || "")}">
                </label>
                <label>Quest Description (EN):
                  <textarea id="edDescrEn" class="search-box" rows="3">${escapeHtml(ent.descr_en || "")}</textarea>
                </label>`
            : ""
        }
        <div style="display:flex;gap:6px;margin-top:6px;">
          <button class="btn primary" id="btnApplyEdenEnt" style="flex:1;">Apply</button>
          <button class="btn" id="btnDeleteEdenEnt" style="background:#5b332a;color:#d29a86;">Delete</button>
        </div>
      </div>
    `;

    doc.getElementById("btnApplyEdenEnt")?.addEventListener("click", () => {
      ent.name = doc.getElementById("edName")?.value || ent.name;
      if (doc.getElementById("edRadius")) {
        ent.radius = parseFloat(doc.getElementById("edRadius").value) || 12;
      }
      if (doc.getElementById("edTrigCond")) {
        ent.trigger_cond = doc.getElementById("edTrigCond").value;
      }
      if (doc.getElementById("edMoveState")) {
        ent.move_state = doc.getElementById("edMoveState").value;
      }
      if (doc.getElementById("edTitleEn")) {
        ent.title_en = doc.getElementById("edTitleEn").value;
      }
      if (doc.getElementById("edDescrEn")) {
        ent.descr_en = doc.getElementById("edDescrEn").value;
      }
      rebuild();
    });

    doc.getElementById("btnDeleteEdenEnt")?.addEventListener("click", () => {
      campaign.entities = (campaign.entities || [])
        .filter((x) => x.id !== ent.id);
      campaign.links = (campaign.links || [])
        .filter((l) => l.from !== ent.id && l.to !== ent.id);
      rebuild();
      insp.innerHTML = `<div style="color:var(--muted);padding:12px;">3D object deleted.</div>`;
    });
  }

  async function syncForLevel(lvlName) {
    const lvl = lvlName || getLevel() || "";
    if (lvl && lvl !== lastCheckedLevel) {
      lastCheckedLevel = lvl;
      try {
        const data = await fetchJson(`/api/eden/${encodeURIComponent(lvl)}`);
        if (!Array.isArray(data.entities) || !Array.isArray(data.links)) {
          throw new Error("Eden campaign response is malformed");
        }
        campaign = data;
        rebuild();
      } catch (e) {
        // A failed load must not stick: reset the guard so the next level
        // sync retries instead of silently keeping the previous campaign.
        lastCheckedLevel = "";
        toast(
          `Zone 3D Director campaign for '${lvl}' could not be ` +
          `loaded (${(e && e.message) || e}) -- showing the ` +
          "previous state; it will retry on the next level sync.",
          true);
      }
    }
  }

  function inject() {
    if (!doc) return false;
    const toolbar = doc.querySelector("#tab-map .viewport-toolbar");
    if (!toolbar || doc.getElementById("edenToolbarBar")) return false;

    const toggleBtn = doc.createElement("button");
    toggleBtn.className = "btn";
    toggleBtn.id = "btnToggleDirector";
    toggleBtn.style.cssText = "padding:4px 9px;font-size:11px;background:rgba(16,185,129,0.14);border:1px solid #51583b;color:#a9b287;font-weight:700;";
    toggleBtn.title = "World overlay: place waypoints, trigger zones, and quest targets on the terrain";
    toggleBtn.innerHTML = `Zone 3D Director <span id="edenCountBadge" style="background:#3e4630;padding:1px 5px;border-radius:4px;margin-left:3px;">0</span>`;
    toolbar.appendChild(toggleBtn);

    const vpEl = doc.getElementById("mapCanvas");
    const bar = doc.createElement("div");
    bar.id = "edenToolbarBar";
    bar.style.cssText = "display:none;position:absolute;top:12px;right:12px;width:310px;background:rgba(15,23,42,0.96);border:1.5px solid #51583b;border-radius:8px;padding:12px;z-index:40;color:#e9e7de;font-size:12px;box-shadow:0 12px 30px rgba(0,0,0,0.8);";
    bar.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;border-bottom:1px solid #303438;padding-bottom:6px;">
        <span style="font-size:12px;font-weight:700;color:#a9b287;">Zone 3D Director (Quest & AI)</span>
        <button class="btn" id="btnCloseDirector" style="padding:2px 7px;font-size:11px;">Close</button>
      </div>
      <div style="font-size:11px;color:#a3a49b;margin-bottom:8px;line-height:1.4;">
        Place waypoints, trigger zones, and quest targets directly on the 3D terrain or drag existing markers with the <b>left mouse button</b>.
      </div>
      <div style="display:grid;grid-template-columns:1fr 1fr;gap:6px;margin-bottom:8px;">
        <button class="btn" id="btnEdenWaypoint" title="Place a 3D AI waypoint (MOVE / PATROL / ASSAULT / GUARD) directly on the terrain" style="padding:5px 8px;font-size:11px;">+Waypoint</button>
        <button class="btn" id="btnEdenTrigger" title="Place a 3D spherical trigger zone (on_actor_inside) on the map" style="padding:5px 8px;font-size:11px;">+Trigger Zone</button>
        <button class="btn" id="btnEdenTask" title="Pin a 3D quest target marker directly to a location on the 3D map" style="padding:5px 8px;font-size:11px;">+Quest Target</button>
        <button class="btn" id="btnEdenLink" title="Connect two 3D objects (Waypoint -> Waypoint or Trigger -> Quest) with a 3D link" style="padding:5px 8px;font-size:11px;">Link Nodes</button>
      </div>
      <button class="btn primary" id="btnEdenSaveCompile" title="Compile all 3D waypoints, triggers, and quests into Anomaly 1.5.3 LTX + String-Table XML" style="width:100%;padding:6px 9px;font-size:11px;background:#51583b;border-color:#7d8a5f;">Compile & Save Campaign</button>
    `;
    vpEl?.appendChild(bar);

    toggleBtn.addEventListener("click", () => {
      const opening = bar.style.display === "none";
      bar.style.display = opening ? "block" : "none";
      if (group3D) group3D.visible = opening;
      toggleBtn.classList.toggle("primary", opening);
    });
    doc.getElementById("btnCloseDirector")?.addEventListener("click", () => {
      bar.style.display = "none";
      mode = "";
      if (group3D) group3D.visible = false;
      toggleBtn.classList.remove("primary");
    });

    const modes = [
      { id: "btnEdenWaypoint", m: "waypoint" },
      { id: "btnEdenTrigger", m: "trigger" },
      { id: "btnEdenTask", m: "task" },
      { id: "btnEdenLink", m: "link" },
    ];
    modes.forEach(({ id, m }) => {
      doc.getElementById(id)?.addEventListener("click", () => {
        mode = mode === m ? "" : m;
        linkStartId = null;
        modes.forEach((x) => doc.getElementById(x.id)?.classList.toggle("primary", mode === x.m));
      });
    });

    doc.getElementById("btnEdenSaveCompile")?.addEventListener("click", async () => {
      const lvl = getLevel() || DEFAULT_LEVEL;
      campaign.level = lvl;
      let out;
      try {
        out = await fetchJson("/api/eden/save", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(campaign),
        });
      } catch (e) {
        // Network/HTTP failure must not claim success.
        toast(
          `Zone 3D Director campaign for '${lvl}' was NOT saved: ` +
          `${(e && e.message) || e}`,
          true);
        return;
      }
      toast(
        `Zone 3D Director campaign for '${lvl}' compiled & saved!\n\n` +
        `• 3D Objects: ${out.entities_count}\n` +
        `• Sync Links: ${out.links_count}\n\n` +
        "You can now export it with 1 click as a .db0 / .zip mod archive!");
    });

    // Direct LMB Dragging for Zone 3D Director objects + Click handler for
    // placing/linking.
    let draggingEnt = null;
    let draggingMoved = false;
    let downPt = { x: 0, y: 0 };

    vpEl?.addEventListener("pointerdown", (ev) => {
      if (ev.button !== 0 || mode || !group3D || !getCamera() || !win?.THREE) return;
      downPt = { x: ev.clientX, y: ev.clientY };
      const rect = vpEl.getBoundingClientRect();
      const mouse = new win.THREE.Vector2(
        ((ev.clientX - rect.left) / rect.width) * 2 - 1,
        -((ev.clientY - rect.top) / rect.height) * 2 + 1
      );
      const raycaster = new win.THREE.Raycaster();
      raycaster.setFromCamera(mouse, getCamera());
      const hits = raycaster.intersectObjects(group3D.children, true);
      const hitObj = hits.find(
        (h) => h.object?.userData?.edenId || h.object?.parent?.userData?.edenId);
      const eid = hitObj?.object?.userData?.edenId
        || hitObj?.object?.parent?.userData?.edenId;
      if (eid) {
        const ent = (campaign.entities || []).find((x) => x.id === eid);
        if (ent) {
          draggingEnt = ent;
          draggingMoved = false;
          selectedEntity = ent;
          showInspector(ent);
          const ctrl = getControls();
          if (ctrl) ctrl.enabled = false;
        }
      }
    });

    win?.addEventListener("pointermove", (ev) => {
      if (!draggingEnt || !getScene() || !getCamera() || !win?.THREE) return;
      if (Math.hypot(ev.clientX - downPt.x, ev.clientY - downPt.y) > 3) {
        draggingMoved = true;
      }
      if (draggingMoved) {
        const rect = vpEl.getBoundingClientRect();
        const mouse = new win.THREE.Vector2(
          ((ev.clientX - rect.left) / rect.width) * 2 - 1,
          -((ev.clientY - rect.top) / rect.height) * 2 + 1
        );
        const raycaster = new win.THREE.Raycaster();
        raycaster.setFromCamera(mouse, getCamera());
        const terrainMeshes = getScene().children.filter((c) => c !== group3D);
        const hits = raycaster.intersectObjects(terrainMeshes, true);
        if (hits.length > 0) {
          const pt = hits[0].point;
          draggingEnt.pos = [
            Number(pt.x.toFixed(2)),
            Number(pt.y.toFixed(2)),
            Number(pt.z.toFixed(2)),
          ];
          rebuild();
          showInspector(draggingEnt);
        }
      }
    });

    win?.addEventListener("pointerup", () => {
      if (draggingEnt) {
        draggingEnt = null;
        const ctrl = getControls();
        if (ctrl) ctrl.enabled = true;
      }
    });

    vpEl?.addEventListener("click", async (ev) => {
      if (draggingMoved) { draggingMoved = false; return; }
      if (!mode || !getCamera() || !getScene() || !win?.THREE) return;
      const rect = vpEl.getBoundingClientRect();
      const mouse = new win.THREE.Vector2(
        ((ev.clientX - rect.left) / rect.width) * 2 - 1,
        -((ev.clientY - rect.top) / rect.height) * 2 + 1
      );
      const raycaster = new win.THREE.Raycaster();
      raycaster.setFromCamera(mouse, getCamera());

      if (mode === "link" && group3D) {
        const hits = raycaster.intersectObjects(group3D.children, true);
        const hitEnt = hits.find(
          (h) => h.object?.userData?.edenId || h.object?.parent?.userData?.edenId);
        const eid = hitEnt?.object?.userData?.edenId
          || hitEnt?.object?.parent?.userData?.edenId;
        if (eid) {
          if (!linkStartId) {
            linkStartId = eid;
          } else if (linkStartId !== eid) {
            campaign.links.push({ from: linkStartId, to: eid });
            linkStartId = null;
            rebuild();
          }
        }
        return;
      }

      const hits = raycaster.intersectObjects(getScene().children, true);
      if (!hits.length) return;
      const pt = hits[0].point;
      const lvl = getLevel() || DEFAULT_LEVEL;

      // Query nearest AI node (< 2 ms C accelerator).
      // Failure must not invent LVID/GVID 1 -- a real node somewhere else on
      // the map. 0 = no AI ids (the placement convention), and the toast says so.
      let lvid = 0, gvid = 0;
      try {
        const nd = await fetchJson(
          `/api/nearest_ai_node/${encodeURIComponent(lvl)}` +
          `?x=${pt.x.toFixed(2)}&y=${pt.y.toFixed(2)}&z=${pt.z.toFixed(2)}`);
        if (typeof nd.level_vertex_id === "number") {
          lvid = nd.level_vertex_id;
          gvid = typeof nd.game_vertex_id === "number"
            ? nd.game_vertex_id
            : 0;
        }
      } catch (e) {
        toast(
          `No AI node for '${lvl}' (${(e && e.message) || e}) -- ` +
          "entity placed with LVID/GVID 0 (no AI ids).",
          true);
      }

      const idx = (campaign.entities?.length || 0) + 1;
      const newEnt = {
        id: `${mode}_${idx}`,
        type: mode,
        name: mode === "waypoint"
          ? `WP #${idx} (PATROL)`
          : mode === "trigger"
            ? `Trigger Zone #${idx}`
            : `Mission Task #${idx}`,
        pos: [
          Number(pt.x.toFixed(2)),
          Number(pt.y.toFixed(2)),
          Number(pt.z.toFixed(2)),
        ],
        lvid,
        gvid,
        radius: mode === "trigger" ? 12.0 : 2.5,
        wp_behavior: "MOVE",
        move_state: "patrol",
        trigger_cond: "on_actor_inside",
        title_en: `Objective #${idx} on ${lvl}`,
        descr_en: `Reach sector (${pt.x.toFixed(0)}, ${pt.z.toFixed(0)}) and secure the area.`,
      };

      // Auto-chain consecutive waypoints like Zone 3D Director!
      if (mode === "waypoint") {
        const prevWps = campaign.entities.filter((x) => x.type === "waypoint");
        if (prevWps.length > 0) {
          campaign.links.push({
            from: prevWps[prevWps.length - 1].id,
            to: newEnt.id,
          });
        }
      }

      campaign.entities.push(newEnt);
      selectedEntity = newEnt;
      rebuild();
      showInspector(newEnt);
    });

    // Load saved Eden campaign whenever level changes (event-driven, zero
    // interval polling).
    win.syncEdenCampaignForLevel = syncForLevel;
    return true;
  }

  function dispose() {
    doc?.getElementById("edenToolbarBar")?.remove?.();
    doc?.getElementById("btnToggleDirector")?.remove?.();
    group3D = null;
    mode = "";
    linkStartId = null;
    selectedEntity = null;
  }

  return {
    inject,
    rebuild,
    showInspector,
    syncForLevel,
    dispose,
    getCampaign: () => campaign,
    getMode: () => mode,
    getGroup3D: () => group3D,
  };
}

if (typeof window !== "undefined" && !window.createStudioEdenEditor) {
  window.createStudioEdenEditor = createStudioEdenEditor;
}