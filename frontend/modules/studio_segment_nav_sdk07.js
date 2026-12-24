/**
 * Anomaly 1.5.3 Studio — Segment Nav SDK 0.7 Action Bar
 *
 * Extracted from `frontend/studio_segment_nav.js` (whole-file M2.3 split).
 *
 * Owns `injectSdk07ActionButtons()` which injects the honest disabled/503
 * SDK 0.7 lab action buttons (NavMesh-Builder, Static Prop + CFORM,
 * Smart-Terrain & Waypoints, Verified Spawn Catalog) into the map drawer,
 * plus the disabled OGF binary-patch and SDK 0.7 texture/.ppe compiler
 * stubs into the OGF and SDK 0.7 tabs.
 *
 * All browser/fetch access goes through injected globals
 * (`window.showStudioToast`, `window.studioFetchJson`, `window.currentLevel`)
 * so the module loads headless under Node. English (EN) only.
 */

export function injectSdk07ActionButtons() {
  const mapDrawer = document.getElementById("landscapeCraterCard") || document.querySelector("#tab-map .sidebar-right .inspector-body");
  if (mapDrawer && !document.getElementById("btnNavMeshTools")) {
    const bar = document.createElement("div");
    bar.id = "sdk07CoreMapActions";
    bar.classList.add("studio-lab-stub");
    bar.style.cssText = "display:flex;flex-wrap:wrap;gap:6px;margin-top:8px;padding:6px;background:rgba(20,26,34,0.9);border:1px solid #3b4044;border-radius:6px;";
    bar.innerHTML = `
      <button id="btnNavMeshTools" type="button" disabled title="Not in this build (backend 503)" style="padding:5px 9px;background:#3b4044;color:#a3a49b;border:none;border-radius:4px;cursor:not-allowed;font-size:11px;font-weight:600;">xrAI NavMesh-Builder — not in this build</button>
      <button id="btnPlaceStaticProp" type="button" disabled title="Not in this build: static_prop_placer backend module is missing (HTTP 503). Placed objects export via Lua spawns instead." style="padding:5px 9px;background:#3b4044;color:#a3a49b;border:none;border-radius:4px;cursor:not-allowed;font-size:11px;font-weight:600;">Bake Static 3D Prop + CFORM — not in this build</button>
      <button id="btnSmartWaypointBuilder" type="button" style="padding:5px 9px;background:#7d8a5f;color:#f0eee6;border:none;border-radius:4px;cursor:pointer;font-size:11px;font-weight:600;">Smart-Terrain & Waypoints</button>
      <button id="btnSpawnCatalogPicker" type="button" style="padding:5px 9px;background:#c58a3a;color:#202326;border:none;border-radius:4px;cursor:pointer;font-size:11px;font-weight:700;">Verified Spawn Catalog</button>
    `;
    mapDrawer.appendChild(bar);

    document.getElementById("btnNavMeshTools").onclick = async () => {
      window.showStudioToast("xrAI NavMesh-Builder is not in this build (backend 503).", true);
    };
    document.getElementById("btnPlaceStaticProp").onclick = async () => {
      try {
        const res = await window.studioFetchJson("/api/map/place_static_prop", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({level: window.currentLevel || "l01_escape", ogf_path:"dynamics/box/konteyner_01.ogf", pos:[-145,-16.58,-110], rot:[0,0,0], scale:[1,1,1], dry_run:true})});
        window.showStudioToast("Static Prop + CFORM Check: LVID=" + (res.lvid ?? "—") + ", GVID=" + (res.gvid ?? "—"));
      } catch (err) {
        window.showStudioToast("Static Prop check failed: " + (err.message || err), true);
      }
    };
    document.getElementById("btnSmartWaypointBuilder").onclick = async () => {
      try {
        const lvl = window.currentLevel || "l01_escape";
        const res = await window.studioFetchJson("/api/smart_terrains/" + encodeURIComponent(lvl));
        const smarts = Array.isArray(res.smart_terrains) ? res.smart_terrains.length : "—";
        window.showStudioToast(`Smart-Terrains (${lvl}): ${smarts} smarts, ${res.total_patrols ?? "—"} patrol chains.`);
      } catch (err) {
        window.showStudioToast("Smart-Terrains failed: " + (err.message || err), true);
      }
    };
    document.getElementById("btnSpawnCatalogPicker").onclick = async () => {
      try {
        const res = await window.studioFetchJson("/api/spawns/catalog");
        window.showStudioToast("Spawn catalog loaded: " + JSON.stringify(res.counts || res.summary || "no counts returned"));
      } catch (err) {
        window.showStudioToast("Spawn catalog failed: " + (err.message || err), true);
      }
    };
  }

  const ogfToolbar = document.querySelector("#tab-ogf .viewport-toolbar");
  if (ogfToolbar && !document.getElementById("btnPatchOgfBinary")) {
    const b = document.createElement("button");
    b.id = "btnPatchOgfBinary";
    b.classList.add("studio-lab-stub");
    b.type = "button";
    b.textContent = "ActorEditor: Binary Patch OGF — not in this build";
    b.disabled = true;
    b.title = "Not in this build: no backend endpoint for binary OGF patching";
    b.style.cssText = "padding:5px 10px;background:#3b4044;color:#a3a49b;border:none;border-radius:4px;cursor:not-allowed;font-size:11px;font-weight:600;";
    ogfToolbar.appendChild(b);
  }

  const sdkTab = document.getElementById("tab-sdk07");
  if (sdkTab && !document.getElementById("btnGenerateThmDds")) {
    const wrap = document.createElement("div");
    wrap.className = "studio-lab-stub";
    wrap.style.cssText = "display:flex;flex-direction:column;gap:8px;padding:8px;width:250px;flex:none;align-self:flex-start;";
    wrap.innerHTML = `
      <button id="btnGenerateThmDds" type="button" disabled title="Not in this build (backend 503)" style="padding:6px 10px;background:#3b4044;color:#a3a49b;border:none;border-radius:4px;cursor:not-allowed;font-size:12px;font-weight:600;">Texture Pipeline: Generate .dds + .thm — not in this build</button>
      <button id="btnCompilePpeXr" type="button" disabled title="Not in this build (backend 503)" style="padding:6px 10px;background:#3b4044;color:#a3a49b;border:none;border-radius:4px;cursor:not-allowed;font-size:12px;font-weight:600;">Postprocess (.ppe) & .xr Compiler — not in this build</button>
    `;
    sdkTab.prepend(wrap);
  }
}
