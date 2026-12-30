/**
 * frontend/modules/particles_panel.js  (M2.3 slice 22)
 *
 * Tab 6: Particle preview panel (approximation only — not a particles.xr editor).
 * Owns the particle catalog state, sidebar rendering, effect presets, slider sync,
 * 2D canvas preview loop, and pt* DOM wiring.
 *
 * Plain ES module: no DOM/fetch at load time — all browser access goes through
 * injected getters/callbacks, so it loads headless under Node and is covered by
 * real logic tests (tests/m23_particles_panel_node_test.js), not string-matched.
 * In the browser it is exposed as `window.createStudioParticlesPanel` (factory);
 * the monolith builds `window.studioParticlesPanel` at call time.
 *
 *   const p = createStudioParticlesPanel({
 *     document,
 *     fetchJson: (url, init) => window.studioFetchJson(url, init),
 *     showToast: (msg, isWarn) => showStudioToast(msg, isWarn),
 *     studioBackendError: (data, status) => String(status),
 *     escapeHtml: window.escapeHtml,
 *   });
 *   p.loadCatalog();          // GET /api/particles -> render sidebar + preview
 *   p.renderSidebar();        // re-render the particle list
 *   p.selectEffect(particle); // set active effect + preset + sliders
 *   p.startCanvasLoop();      // begin the 2D preview animation frame loop
 *   p.wireEvents();           // bind pt* DOM listeners
 *   p.showMore();             // +100 shown + re-render
 *   p.dispose();              // cancel the animation frame
 */

"use strict";

const defaultEscapeHtml = (value) => {
  if (value === null || value === undefined) return "";
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
};

const raf = (typeof window !== "undefined" && window.requestAnimationFrame)
  || ((cb) => setTimeout(cb, 16));
const caf = (typeof window !== "undefined" && window.cancelAnimationFrame)
  || clearTimeout;

/**
 * Create a particle-panel instance. Every side effect (DOM, fetch, toasts,
 * animation frame) is injected, so the factory is pure and runs headless
 * under Node with fake callbacks.
 */
export function createStudioParticlesPanel(opts = {}) {
  const document = opts.document;
  const fetchJson = opts.fetchJson || ((url, init) => fetch(url, init));
  const showToast = opts.showToast || ((msg) => console.log(msg));
  const studioBackendError = opts.studioBackendError || ((_data, status) => String(status || ""));
  const escapeHtml = opts.escapeHtml || defaultEscapeHtml;

  const PT_PREVIEW_URL = "/api/particles";

  let particlesData = { total: 0, categories: [], particles: [] };
  let selectedParticle = null;
  let ptAnimId = null;
  let ptParticles = [];
  let ptConfig = { max: 220, rate: 65, speed: 2.4, size: 4.5, color: "#8ab8b8" };
  let particleShown = 100;

  function getEl(id) {
    return document && document.getElementById ? document.getElementById(id) : null;
  }

  function _groupHeads(items, keyFn) {
    const counts = {};
    items.forEach((it) => { const k = keyFn(it); counts[k] = (counts[k] || 0) + 1; });
    return counts;
  }
  function _headHtml(label, count) {
    return `<div class="spawn-group-head" style="cursor:default"><span class="spawn-group-caret">▾</span><span class="spawn-group-label">${escapeHtml(label)}</span><span class="spawn-group-count">${count}</span></div>`;
  }
  function _showMoreHtml(kind, shown, total) {
    return total > shown
      ? `<button type="button" class="spawn-show-more" data-show-more="${kind}">Show more (${shown} of ${total})</button>` : "";
  }
  function _bindShowMore(listEl) {
    if (!listEl) return;
    listEl.querySelectorAll("[data-show-more]").forEach((b) => {
      b.addEventListener("click", () => {
        if (b.dataset.showMore === "particle") { showMore(); }
      });
    });
  }

  let loadToken = 0;

  function populateCategorySelect() {
    const catSel = getEl("ptCategorySelect");
    if (!catSel) return;
    const particles = Array.isArray(particlesData.particles) ? particlesData.particles : [];
    const counts = {};
    particles.forEach((p) => {
      const name = (p && p.category) ? String(p.category) : "uncategorized";
      counts[name] = (counts[name] || 0) + 1;
    });
    const names = Object.keys(counts).sort((a, b) => a.localeCompare(b));
    const prev = catSel.value;
    catSel.innerHTML =
      `<option value="">All categories (${particles.length})</option>`
      + names.map((name) =>
        `<option value="${escapeHtml(name)}">${escapeHtml(name)} (${counts[name]})</option>`
      ).join("");
    if (prev && Object.prototype.hasOwnProperty.call(counts, prev)) catSel.value = prev;
    else catSel.value = "";
  }

  async function loadCatalog() {
    const token = ++loadToken;
    const listEl = getEl("ptItemList");
    if (listEl) listEl.innerHTML =
      '<div class="list-item" style="color:#a3a49b;">Loading particle catalog…</div>';
    try {
      const res = await fetchJson(PT_PREVIEW_URL);
      const data = await res.json().catch(() => null);
      if (token !== loadToken) return;
      // An ok:false body (e.g. corrupt particles_index.json -> backend 500) is a failure.
      if (!res.ok || !data || data.ok === false || !Array.isArray(data.particles)) {
        throw new Error(studioBackendError(data, res.status));
      }
      // Drop unpreviewable entries (non-object / no usable string name); all-malformed is an error.
      const particles = data.particles.filter(
        (p) => p && typeof p.name === "string" && p.name.trim() !== "");
      if (!particles.length && data.particles.length) throw new Error("particle catalog entries are malformed (no usable names)");
      particlesData = { ...data, particles };
      if (data.custom_overrides_warning) {
        showToast(data.custom_overrides_warning, true);
      }
      populateCategorySelect();
      renderSidebar();
      if (particlesData.particles && particlesData.particles[0]) {
        selectEffect(particlesData.particles[0]);
      } else {
        // No particles_index.json in this build/mount: say so, not invented counts.
        selectedParticle = null;
        const titleEl = getEl("ptActiveTitle");
        if (titleEl) titleEl.textContent = "Particle Preview — no catalog in this build";
        if (listEl) listEl.innerHTML =
          '<div class="list-item" style="color:#a3a49b;">No particle catalog (index/particles_index.json) in this build, so there are no effects to preview. This tab is a preview shell, not a particles.xr editor.</div>';
        const catSel = getEl("ptCategorySelect");
        if (catSel) catSel.innerHTML = '<option value="">No particle catalog in this build</option>';
      }
      startCanvasLoop();
    } catch (e) {
      if (token !== loadToken) return;
      console.error("Failed to load particles:", e);
      if (listEl) listEl.innerHTML =
        '<div class="list-item" style="color:#d29a86;">Particle catalog failed to load ('
        + escapeHtml(String((e && e.message) || e))
        + '). Nothing is previewed; reopen the tab to retry.</div>';
      const titleEl = getEl("ptActiveTitle");
      if (titleEl) titleEl.textContent = "Particle Preview — catalog failed to load";
    }
  }

  function renderSidebar() {
    const listEl = getEl("ptItemList");
    if (!listEl) return;
    const cat = getEl("ptCategorySelect")?.value || "";
    const q = (getEl("ptSearchInput")?.value || "").toLowerCase();

    const matching = (particlesData.particles || [])
      .filter((p) => (!cat || p.category === cat) && (!q || p.name.toLowerCase().includes(q)));
    const _sortedParticles = [...matching].sort((a, b) =>
      String(a.category).localeCompare(String(b.category)) || a.name.localeCompare(b.name));
    const filtered = _sortedParticles.slice(0, particleShown);
    const _pCounts = _groupHeads(_sortedParticles, (p) => p.category || "uncategorized");
    let _lastCat = "";

    listEl.innerHTML = (particlesData.custom_overrides_warning
      ? '<div class="list-item" style="color:#d6a055;">'
        + escapeHtml(particlesData.custom_overrides_warning) + '</div>'
      : "") + (matching.length === 0
      ? '<div class="list-item" style="color:#a3a49b;">No particles match the category/search.</div>'
      : "") + (matching.length > filtered.length
      ? `<div class="list-item" style="color:#a3a49b;">Showing first ${filtered.length} of ${matching.length} particles</div>`
      : "") + filtered
      .map((p) => {
        const catName = p.category || "uncategorized";
        const head = catName !== _lastCat ? _headHtml(catName, _pCounts[catName]) : "";
        _lastCat = catName;
        return head + `
      <div class="list-item" data-pname="${escapeHtml(p.name)}" style="padding:7px 10px;border-bottom:1px solid var(--border);cursor:pointer;">
        <div style="font-weight:600;font-size:12px;color:#e9e7de;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${escapeHtml(p.name)}</div>
      </div>`;
      })
      .join("") + _showMoreHtml("particle", filtered.length, matching.length);

    _bindShowMore(listEl);
    listEl.querySelectorAll(".list-item").forEach((el) => {
      el.addEventListener("click", () => {
        const p = (particlesData.particles || []).find((x) => x.name === el.dataset.pname);
        if (p) selectEffect(p);
      });
    });
  }

  function selectEffect(p) {
    selectedParticle = p;
    const nameField = getEl("ptNameField");
    const titleEl = getEl("ptActiveTitle");
    if (nameField) nameField.value = p.name;
    if (titleEl) titleEl.textContent = `Particle Preview (approximation): ${p.name}`;

    // Derive deterministic visual preset from effect name
    const n = p.name.toLowerCase();
    if (n.includes("fire") || n.includes("burner") || n.includes("campfire")) {
      ptConfig = { max: 280, rate: 95, speed: 3.1, size: 5.5, color: "#d6a055" };
    } else if (n.includes("electr") || n.includes("el_") || n.includes("spark")) {
      ptConfig = { max: 180, rate: 80, speed: 5.8, size: 3.5, color: "#8ab8b8" };
    } else if (n.includes("acid") || n.includes("chem") || n.includes("gas")) {
      ptConfig = { max: 240, rate: 50, speed: 1.4, size: 6.5, color: "#a9b287" };
    } else if (n.includes("blood") || n.includes("hit_flesh")) {
      ptConfig = { max: 160, rate: 90, speed: 4.0, size: 4.0, color: "#b96a55" };
    } else {
      ptConfig = { max: p.max_particles || 220, rate: p.rate || 65, speed: p.speed || 2.4, size: p.size || 4.5, color: p.color || "#51583b" };
    }

    syncSliders();
    ptParticles = [];
  }

  function syncSliders() {
    const setV = (id, v) => { const el = getEl(id); if (el && document.activeElement !== el) el.value = v; };
    setV("ptMaxSlider", ptConfig.max); setV("ptMaxInput", ptConfig.max);
    setV("ptRateSlider", ptConfig.rate); setV("ptRateInput", ptConfig.rate);
    setV("ptSpeedSlider", ptConfig.speed); setV("ptSpeedInput", ptConfig.speed);
    setV("ptSizeSlider", ptConfig.size); setV("ptSizeInput", ptConfig.size);
    setV("ptColorPicker", ptConfig.color);
  }

  function startCanvasLoop() {
    if (ptAnimId) caf(ptAnimId);
    const canvas = getEl("ptPreviewCanvas");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");

    function step() {
      ptAnimId = raf(step);
      if (!getEl("tab-particles")?.classList.contains("active")) return;

      const w = canvas.width;
      const h = canvas.height;
      ctx.fillStyle = "rgba(9, 13, 20, 0.22)";
      ctx.fillRect(0, 0, w, h);

      // Draw 3D grid floor
      ctx.strokeStyle = "rgba(56, 189, 248, 0.12)";
      ctx.lineWidth = 1;
      for (let i = -5; i <= 5; i++) {
        ctx.beginPath();
        ctx.moveTo(w / 2 + i * 55, h * 0.72);
        ctx.lineTo(w / 2 + i * 95, h * 0.92);
        ctx.stroke();
      }

      // Spawn new particles (only with a selected effect; without
      // a catalog the canvas stays empty instead of faking one.
      // The local Preview Burst button still works.)
      const toSpawn = selectedParticle
        ? Math.max(1, Math.round(ptConfig.rate / 30)) : 0;
      for (let i = 0; i < toSpawn && ptParticles.length < ptConfig.max; i++) {
        const angle = Math.random() * Math.PI * 2;
        const spread = (Math.random() - 0.5) * ptConfig.speed * 1.6;
        ptParticles.push({
          x: w / 2 + (Math.random() - 0.5) * 18,
          y: h * 0.72,
          vx: Math.cos(angle) * spread,
          vy: -Math.random() * ptConfig.speed * 1.8 - 0.8,
          life: 1.0,
          decay: 0.008 + Math.random() * 0.014,
          size: ptConfig.size * (0.7 + Math.random() * 0.7),
        });
      }

      for (let i = ptParticles.length - 1; i >= 0; i--) {
        const p = ptParticles[i];
        p.x += p.vx;
        p.y += p.vy;
        p.life -= p.decay;
        if (p.life <= 0) {
          ptParticles.splice(i, 1);
          continue;
        }
        ctx.save();
        ctx.globalAlpha = Math.max(0, p.life);
        ctx.fillStyle = ptConfig.color;
        ctx.shadowColor = ptConfig.color;
        ctx.shadowBlur = 12;
        ctx.beginPath();
        ctx.arc(p.x, p.y, p.size, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
      }
    }
    step();
  }

  function wireEvents() {
    getEl("ptCategorySelect")?.addEventListener("change", renderSidebar);
    getEl("ptSearchInput")?.addEventListener("input", renderSidebar);

    [
      ["ptMaxSlider", "ptMaxInput", "max", true],
      ["ptRateSlider", "ptRateInput", "rate", true],
      ["ptSpeedSlider", "ptSpeedInput", "speed", false],
      ["ptSizeSlider", "ptSizeInput", "size", false],
    ].forEach(([slId, inId, key, isInt]) => {
      const handler = (rawVal) => {
        const v = isInt ? parseInt(rawVal, 10) : parseFloat(rawVal);
        if (!isNaN(v) && v > 0) {
          ptConfig[key] = v;
          syncSliders();
        }
      };
      getEl(slId)?.addEventListener("input", (e) => handler(e.target.value));
      getEl(inId)?.addEventListener("input", (e) => handler(e.target.value));
    });
    getEl("ptColorPicker")?.addEventListener("input", (e) => {
      ptConfig.color = e.target.value;
      syncSliders();
    });

    getEl("btnPtBurst")?.addEventListener("click", () => {
      const canvas = getEl("ptPreviewCanvas");
      if (!canvas) return;
      for (let i = 0; i < 120; i++) {
        const a = Math.random() * Math.PI * 2;
        const spd = 1 + Math.random() * ptConfig.speed * 3;
        ptParticles.push({
          x: canvas.width / 2,
          y: canvas.height * 0.65,
          vx: Math.cos(a) * spd,
          vy: Math.sin(a) * spd - 1.5,
          life: 1.0,
          decay: 0.012,
          size: ptConfig.size * 1.3,
        });
      }
    });

    getEl("btnPtSave")?.addEventListener("click", async () => {
      const st = getEl("ptSaveStatus");
      if (!selectedParticle) {
        if (st) st.textContent =
          "Nothing to save: no particle effect selected (no catalog in this build).";
        return;
      }
      const saveBtn = getEl("btnPtSave");
      if (saveBtn) saveBtn.disabled = true;
      if (st) {
        st.style.color = "#bdbcb2";
        st.textContent = "Saving preview preset…";
      }
      try {
        const res = await fetchJson("/api/save_particle", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            name: selectedParticle.name,
            max_particles: ptConfig.max,
            rate: ptConfig.rate,
            speed: ptConfig.speed,
            size: ptConfig.size,
            color: ptConfig.color,
          }),
        });
        const data = await (res && typeof res.json === "function"
          ? res.json().catch(() => null)
          : Promise.resolve(null));
        if (!res || !res.ok || !data || data.ok === false) {
          const detail = (data && (data.error || data.message_en))
            || `HTTP ${res && res.status}`;
          throw new Error(detail);
        }
      } catch (e) {
        if (st) {
          st.style.color = "#d29a86";
          st.textContent =
            `Save failed: ${(e && e.message) || e} (preset not stored)`;
        }
        if (showToast) showToast(`Save preset failed: ${(e && e.message) || e}`, true);
        return;
      } finally {
        if (saveBtn) saveBtn.disabled = false;
      }
      if (st) {
        st.style.color = "#a9b287";
        st.textContent =
          `Preview preset stored locally for ${selectedParticle.name} (JSON note on export; particles.xr unchanged, no in-game effect).`;
      }
      if (showToast) {
        showToast(`Saved preview preset for ${selectedParticle.name} (local only)`, false);
      }
    });
  }

  function showMore() { particleShown += 100; renderSidebar(); }

  function dispose() { if (ptAnimId) caf(ptAnimId); ptAnimId = null; }

  return {
    loadCatalog,
    renderSidebar,
    selectEffect,
    syncSliders,
    startCanvasLoop,
    wireEvents,
    showMore,
    dispose,
  };
}

if (typeof window !== "undefined") {
  window.createStudioParticlesPanel = createStudioParticlesPanel;
}
