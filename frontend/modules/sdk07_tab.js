/* =========================================================================
   ANOMALY STUDIO 1.5.3 — X-RAY SDK 0.7 PREVIEW TAB (SHADERS / PPE / LANIMS / SENV / OMF / VALIDATOR)
   frontend/modules/sdk07_tab.js  (M2.3 slice 16 of the frontend strangler split)

   Read-only preview of Anomaly 1.5.3 engine-asset indexes served by
   GET /api/sdk07/overview plus per-asset inspection via GET /api/sdk07/inspect.
   The /api/sdk07/validate backend module is not in this build (HTTP 503), so
   the Validator sub-tab honestly reports unavailability instead of faking numbers.

   Extracted verbatim (behaviour-wise) from frontend/studio_pro_tabs.js
   (window.loadSdk07ParityTab, switchSdk07Sub, renderSdk07List,
   inspectSdk07Item, renderSdk07OverviewDashboard, runSdk07ScriptValidator;
   old monolith lines ~5292-5573). UI strings moved unchanged except one German
   label ("Skelett-Animationen" -> "Skeletal Animations", English-only rule).

   Plain ES module: no DOM/fetch at load time -- every browser access goes
   through injected getters/callbacks, so it loads headless under Node and
   its deferred <script type="module"> tag loads before the classic-script
   monoliths finish. Exposed as window.createStudioSdk07Tab.

   Usage:
     const sdk07 = createStudioSdk07Tab({
       doc: document,
       fetch: window.fetch,
       escapeHtml: window.escapeHtml,
       studioBackendError: window.studioBackendError,
       switchTab: window.switchTab,
     });
     await sdk07.load();
   ========================================================================= */
export function createStudioSdk07Tab(opts = {}) {
  const {
    doc = typeof document !== "undefined" ? document : null,
    fetch: fetchFn = typeof fetch !== "undefined" ? fetch : null,
    escapeHtml,
    studioBackendError,
    switchTab,
  } = opts;

  let sdk07Data = null;
  let sdk07SubMode = "shaders";
  let currentItems = []; // last rendered search result set (drives inspectSdk07Item)

  function getEl(id) {
    return doc && doc.getElementById ? doc.getElementById(id) : null;
  }

  function defaultEscapeHtml(value) {
    if (value === null || value === undefined) return "";
    return String(value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }
  const e = escapeHtml || defaultEscapeHtml;

  function backendError(data, status) {
    if (studioBackendError) return studioBackendError(data, status);
    return status ? `HTTP ${status}` : "Request failed";
  }

  async function load() {
    if (!sdk07Data) {
      try {
        const r = await fetchFn("/api/sdk07/overview");
        sdk07Data = await r.json().catch(() => null);
        if (!r.ok || !sdk07Data || sdk07Data.ok === false) {
          const main = getEl("sdk07MainContent");
          if (main) {
            main.textContent = "This preview tab is not available in this build (no index/sdk07_parity_index.json): " +
              backendError(sdk07Data, r.status) +
              ". The controls are disabled; nothing here can edit engine assets.";
          }
          ["sdkSubShaders", "sdkSubPpe", "sdkSubOmf", "sdkSubDiag",
           "sdk07SearchInput"].forEach((id) => {
            const el = getEl(id);
            if (el) {
              el.disabled = true;
              el.title = "Not available in this build (backend 503)";
            }
          });
          sdk07Data = null;
          return;
        }
      } catch (err) {
        // Paket AL: was console-only, then renderSdk07List ran
        // on null data. Say so and stop; reopening retries.
        console.error("Failed to load SDK 0.7 index:", err);
        const main = getEl("sdk07MainContent");
        if (main) main.textContent =
          "SDK 0.7 preview index could not be loaded (" +
          ((err && err.message) || err) +
          "). Nothing is shown; reopen the tab to retry.";
        sdk07Data = null;
        return;
      }
    }
    renderList();
    renderOverviewDashboard();
  }

  function switchSub(mode) {
    sdk07SubMode = mode;
    ["shaders", "ppe", "omf", "diag"].forEach((m) => {
      const btnId = m === "shaders" ? "sdkSubShaders" : m === "ppe" ? "sdkSubPpe" : m === "omf" ? "sdkSubOmf" : "sdkSubDiag";
      const el = getEl(btnId);
      if (el && el.classList) el.classList.toggle("primary", m === mode);
    });
    renderList();
    if (mode === "diag") {
      if (!sdk07Data) {
        const main = getEl("sdk07MainContent");
        if (main) main.textContent = "Validator is not in this build (backend 503).";
        return;
      }
      runValidator();
    } else {
      renderOverviewDashboard();
    }
  }

  function renderList() {
    const listEl = getEl("sdk07ItemList");
    if (!listEl || !sdk07Data) return;
    const q = (getEl("sdk07SearchInput")?.value || "").toLowerCase().trim();

    let items = [];
    if (sdk07SubMode === "shaders") {
      (sdk07Data.shaders_xrlc?.entries || []).forEach((entry) => {
        items.push({ title: `[xrLC] ${entry.name}`, sub: `Light/Compile Shader · Translucency: ${entry.vert_translucency}`, type: "xrlc", data: entry });
      });
      ((sdk07Data.shader_files_hlsl?.sample || []) || []).forEach((f) => {
        items.push({ title: `[${f.renderer.toUpperCase()}] ${f.name}`, sub: `${f.rel_path} (${f.size} B)`, type: "file", path: f.rel_path });
      });
    } else if (sdk07SubMode === "ppe") {
      ((sdk07Data.postprocess_ppe?.files || []) || []).forEach((f) => {
        items.push({ title: `${f.name}`, sub: `${f.rel_path} (${f.size} B)`, type: "file", path: f.rel_path });
      });
      (sdk07Data.lanims_xr?.entries || []).forEach((l) => {
        items.push({ title: `[lanim] ${l.name}`, sub: `FPS: ${l.fps} · Frames: ${l.frame_count} · Keys: ${l.keys?.length || 0}`, type: "lanim", data: l });
      });
      (sdk07Data.senvironment_xr?.environments || []).forEach((z) => {
        items.push({ title: `[SoundEnv] ${z}`, sub: `senvironment.xr EAX/OpenAL Preset`, type: "senv", name: z });
      });
    } else if (sdk07SubMode === "omf") {
      ((sdk07Data.actor_motions_omf?.sample || []) || []).forEach((f) => {
        items.push({ title: `${f.name}`, sub: `${f.rel_path} (${Math.round(f.size / 1024)} KB)`, type: "omf", data: f });
      });
    } else if (sdk07SubMode === "diag") {
      items = [
        { title: "Lua & LTX Bulk Validator", sub: "Validates syntax, brackets & sections in gamedata/", type: "diag_run" },
        { title: "xrLC / CFORM / Spawn Compiler", sub: "Direct bridge to DB0/CFORM/Spawn Repacker", type: "goto_pack" },
      ];
    }

    if (q) {
      items = items.filter((it) => it.title.toLowerCase().includes(q) || it.sub.toLowerCase().includes(q));
    }

    const shownSdk07 = items.slice(0, 250);
    listEl.innerHTML = (items.length === 0
      ? '<div class="list-item"><div class="meta">No entries match the search in this mode.</div></div>'
      : shownSdk07.map((it, idx) => `
      <div class="list-item" onclick="window.inspectSdk07Item(${idx})" data-sdk-idx="${idx}">
        <div class="title">${e(it.title)}</div>
        <div class="meta">${e(it.sub)}</div>
      </div>
    `).join("") + (items.length > shownSdk07.length
        ? `<div class="list-item"><div class="meta">Showing first ${shownSdk07.length} of ${items.length} entries — narrow the search to see the rest.</div></div>`
        : ""));
    currentItems = shownSdk07;
  }

  async function inspectItem(idx) {
    const it = (currentItems || [])[idx];
    const mainEl = getEl("sdk07MainContent");
    if (!it || !mainEl) return;

    if (it.type === "file") {
      mainEl.textContent = `Loading SDK07 inspect for ${it.path}...`;
      let r, d;
      try {
        r = await fetchFn(`/api/sdk07/inspect?path=${encodeURIComponent(it.path)}`);
        d = await r.json().catch(() => null);
      } catch (err) {
        // Paket AN: was an unhandled rejection -- the previous
        // item stayed on screen as if it were the clicked one.
        mainEl.textContent = "SDK07 inspect unavailable: "
          + `${(err && err.message) || err}. Nothing is shown for `
          + `${it.path}; click it again to retry.`;
        return;
      }
      if (!r.ok || !d || d.ok === false) {
        mainEl.textContent = `SDK07 inspect unavailable: ${backendError(d, r.status)}`;
        return;
      }
      if (d.type === "ppe") {
        mainEl.innerHTML = `
          <h3 style="margin-top:0;color:#8ab8b8;">Postprocess Effector (.PPE): ${e(d.path)}</h3>
          <div style="display:flex;gap:16px;margin-bottom:14px;font-size:12px;color:#a3a49b;">
            <span>File Size: <b>${d.size} Bytes</b></span>
            <span>Version: <b>0x${(d.version || 0).toString(16)}</b></span>
            <span>Float Channels (Duality, Noise, Blur, ColorMatrix): <b>${(d.float_preview || []).length} values</b></span>
          </div>
          <div style="background:#202326;border:1px solid #303438;border-radius:8px;padding:12px;margin-bottom:14px;">
            <div style="font-weight:700;color:#c58a3a;margin-bottom:6px;">Channel Curve Values (Float32 Preview):</div>
            <div style="font-family:monospace;font-size:12px;color:#a9b287;line-height:1.6;">${(d.float_preview || []).join("  |  ")}</div>
          </div>
          <div style="background:#202326;border:1px solid #303438;border-radius:8px;padding:12px;">
            <div style="font-weight:700;color:#a9c8c4;margin-bottom:6px;">Binary Hex Dump (First 256 Bytes):</div>
            <pre style="font-family:monospace;font-size:11px;color:#bdbcb2;white-space:pre-wrap;word-break:break-all;margin:0;">${e(d.hex_head || "")}</pre>
          </div>
        `;
      } else {
        mainEl.innerHTML = `
          <h3 style="margin-top:0;color:#8ab8b8;">Shader Source / Blender Table: ${e(d.path)}</h3>
          <textarea style="width:100%;height:72vh;background:#1d2123;color:#e9e7de;border:1px solid #3b4044;border-radius:8px;padding:14px;font-family:monospace;font-size:12px;line-height:1.5;" spellcheck="false">${e(d.content || "")}</textarea>
        `;
      }
    } else if (it.type === "lanim") {
      const l = it.data;
      const swatchHtml = (l.keys || []).map((k) => {
        const [r, g, b] = k.rgba || [255, 255, 255];
        return `<div style="padding:8px 12px;border-radius:6px;background:rgb(${r},${g},${b});color:${r + g + b > 380 ? '#171a1c' : '#f0eee6'};font-family:monospace;font-size:11px;font-weight:700;">Frame ${k.frame}: rgb(${r},${g},${b})</div>`;
      }).join("");
      mainEl.innerHTML = `
        <h3 style="margin-top:0;color:#d6a055;">Light Animation (lanims.xr): ${e(l.name)}</h3>
        <p style="font-size:13px;color:#a3a49b;">Speed: <b>${l.fps} FPS</b> · Duration: <b>${l.frame_count} Frames</b> · Keyframes: <b>${(l.keys || []).length}</b></p>
        <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:12px;">${swatchHtml}</div>
      `;
    } else if (it.type === "xrlc") {
      const entry = it.data;
      mainEl.innerHTML = `
        <h3 style="margin-top:0;color:#8ab8b8;">Compiler Shader (shaders_xrlc.xr): ${e(entry.name)}</h3>
        <div style="background:#202326;border:1px solid #303438;border-radius:8px;padding:16px;font-size:13px;line-height:1.8;">
          <div>• <b>Shader Name:</b> <code>${e(entry.name)}</code></div>
          <div>• <b>Flags (Bitmask):</b> <code>0x${(entry.flags || 0).toString(16)}</code></div>
          <div>• <b>Vertex Translucency:</b> <code>${entry.vert_translucency}</code></div>
          <div>• <b>Vertex Ambient:</b> <code>${entry.vert_ambient}</code></div>
          <div>• <b>Lightmap Density (lm_density):</b> <code>${entry.lm_density}</code></div>
        </div>
      `;
    } else if (it.type === "omf") {
      const f = it.data;
      mainEl.innerHTML = `
        <h3 style="margin-top:0;color:#51583b;">ActorEditor Skeletal Motion (.OMF): ${e(f.name)}</h3>
        <p style="font-size:13px;color:#bdbcb2;">Path: <code>${e(f.rel_path)}</code> (${f.size.toLocaleString()} Bytes)</p>
        <p style="font-size:12px;color:#a3a49b;">Tip: In the <b>3D OGF, Animations & Textures</b> tab you can preview any 3D model alongside its linked <code>.omf</code> skeletal animations and physics parameters.</p>
        <button class="btn primary" onclick="window.switchTab('ogf')">Open in 3D OGF Viewer (Tab 3)</button>
      `;
    } else if (it.type === "goto_pack") {
      if (switchTab) switchTab("pack");
    } else if (it.type === "diag_run") {
      runValidator();
    }
  }

  function renderOverviewDashboard() {
    const mainEl = getEl("sdk07MainContent");
    if (!mainEl || !sdk07Data) return;
    const m = sdk07Data.sdk07_parity_matrix || {};
    const cardsHtml = Object.entries(m).map(([k, v]) => `
      <div style="background:#202326;border:1px solid #303438;border-radius:8px;padding:12px;">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
          <b style="color:#8ab8b8;font-size:14px;">${e(k)}</b>
          <span style="background:#3e4630;color:#a9b287;padding:2px 7px;border-radius:4px;font-size:10px;font-weight:700;">AVAILABLE</span>
        </div>
        <div style="font-size:11px;color:#a3a49b;margin-bottom:4px;">Legacy SDK Tool: <code>${e(v.sdk_exe)}</code></div>
        <div style="font-size:12px;color:#e9e7de;">Studio Workspace: <b>${e(v.studio_tab)}</b></div>
      </div>
    `).join("");

    mainEl.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:14px;">
        <div>
          <h2 style="margin:0;color:#f0eee6;font-size:18px;">Monolith Engine Assets — Shaders, Postprocess (.PPE), Motions & Validator</h2>
          <div style="font-size:12px;color:#a3a49b;margin-top:4px;">Inspect Anomaly 1.5.3 shaders, postprocess effectors (.ppe), light animations (lanims.xr), sound environments, and skeletal motions (.omf)</div>
        </div>
        <button class="btn primary" disabled title="Not in this build: /api/sdk07/validate backend module is missing (HTTP 503). Use the Spawn & Load Check / typechecker in the export tab instead.">Lua & LTX Batch Validator — not in this build</button>
      </div>
      <div style="display:grid;grid-template-columns:repeat(4, 1fr);gap:10px;margin-bottom:18px;">
        <div style="background:#202326;border:1px solid #303438;border-radius:8px;padding:12px;">
          <div style="font-size:11px;color:#a3a49b;">HLSL / Render Shaders</div>
          <div style="font-size:22px;font-weight:800;color:#8ab8b8;">${sdk07Data.shader_files_hlsl?.count ?? "—"}</div>
          <div style="font-size:11px;color:#777873;">r1 / r2 / r3 (DX10/DX11)</div>
        </div>
        <div style="background:#202326;border:1px solid #303438;border-radius:8px;padding:12px;">
          <div style="font-size:11px;color:#a3a49b;">Postprocess (.PPE) & Lanims</div>
          <div style="font-size:22px;font-weight:800;color:#c58a3a;">${(typeof sdk07Data.postprocess_ppe?.count === "number" && typeof sdk07Data.lanims_xr?.count === "number") ? sdk07Data.postprocess_ppe.count + sdk07Data.lanims_xr.count : "—"}</div>
          <div style="font-size:11px;color:#777873;">${sdk07Data.postprocess_ppe?.count ?? "—"} .ppe + ${sdk07Data.lanims_xr?.count ?? "—"} lanims.xr</div>
        </div>
        <div style="background:#202326;border:1px solid #303438;border-radius:8px;padding:12px;">
          <div style="font-size:11px;color:#a3a49b;">xrLC Shaders & Sound-Env</div>
          <div style="font-size:22px;font-weight:800;color:#7d8a5f;">${(typeof sdk07Data.shaders_xrlc?.count === "number" && typeof sdk07Data.senvironment_xr?.count === "number") ? sdk07Data.shaders_xrlc.count + sdk07Data.senvironment_xr.count : "—"}</div>
          <div style="font-size:11px;color:#777873;">${sdk07Data.shaders_xrlc?.count ?? "—"} shaders_xrlc.xr + ${sdk07Data.senvironment_xr?.count ?? "—"} EAX zones</div>
        </div>
        <div style="background:#202326;border:1px solid #303438;border-radius:8px;padding:12px;">
          <div style="font-size:11px;color:#a3a49b;">Actor Motions (.OMF)</div>
          <div style="font-size:22px;font-weight:800;color:#51583b;">${sdk07Data.actor_motions_omf?.count ?? "—"}</div>
          <div style="font-size:11px;color:#777873;">Skeletal Animations</div>
        </div>
      </div>
      <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;">
        ${cardsHtml}
      </div>
    `;
  }

  async function runValidator() {
    const mainEl = getEl("sdk07MainContent");
    if (!mainEl) return;
    mainEl.innerHTML = `<div style="color:#8ab8b8;font-size:14px;">Validating Lua scripts and LTX configs...</div>`;
    try {
      const r = await fetchFn("/api/sdk07/validate");
      const d = await r.json().catch(() => null);
      if (!r.ok || !d || d.ok === false) {
        mainEl.innerHTML = `<div style="color:#d29a86;">Validator unavailable: ${e(backendError(d, r.status))}</div>`;
        return;
      }
      mainEl.innerHTML = `
        <h3 style="margin-top:0;color:#7d8a5f;">Lua & LTX Batch Validation Result</h3>
        <div style="display:flex;gap:16px;margin-bottom:14px;">
          <div style="background:#202326;border:1px solid #51583b;border-radius:8px;padding:12px;flex:1;">
            <div style="font-size:12px;color:#a3a49b;">Validated Lua Scripts</div>
            <div style="font-size:22px;font-weight:800;color:#a9b287;">${d.checked_lua_scripts}</div>
          </div>
          <div style="background:#202326;border:1px solid #174b50;border-radius:8px;padding:12px;flex:1;">
            <div style="font-size:12px;color:#a3a49b;">Validated LTX Files</div>
            <div style="font-size:22px;font-weight:800;color:#8ab8b8;">${d.checked_ltx_configs}</div>
          </div>
          <div style="background:#202326;border:1px solid ${d.issues_count === 0 ? '#51583b' : '#d29a86'};border-radius:8px;padding:12px;flex:1;">
            <div style="font-size:12px;color:#a3a49b;">Syntax Errors Found</div>
            <div style="font-size:22px;font-weight:800;color:${d.issues_count === 0 ? '#a9b287' : '#d29a86'};">${d.issues_count}</div>
          </div>
        </div>
        <div style="background:#202326;border:1px solid #303438;border-radius:8px;padding:12px;font-size:12px;color:#bdbcb2;">
          ${d.issues_count === 0 ? "All validated Lua scripts and LTX sections are syntactically clean!" : e(JSON.stringify(d.issues, null, 2))}
        </div>
      `;
    } catch (err) {
      mainEl.innerHTML = `<div style="color:#d29a86;">Validator Error: ${e(String(err))}</div>`;
    }
  }

  return { load, switchSub, renderList, inspectItem, renderOverviewDashboard, runValidator };
}

// Browser wiring: factory on window for the classic-script monoliths. The
// monolith builds its configured instance at call time (the deferred module
// loads before the classic scripts; the 3D viewport may not exist yet).
if (typeof window !== "undefined") {
  window.createStudioSdk07Tab = createStudioSdk07Tab;
}
