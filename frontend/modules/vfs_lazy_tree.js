/**
 * frontend/modules/vfs_lazy_tree.js (Wave 3)
 *
 * Lazy folder tree + global search UI for flat VFS path lists (OGF/LTX).
 * Backed by GET /api/ogf_browse and GET /api/ltx_browse.
 */
"use strict";

function escapeHtml(value) {
  if (typeof window !== "undefined" && typeof window.escapeHtml === "function") {
    return window.escapeHtml(value);
  }
  if (value === null || value === undefined) return "";
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

/**
 * @param {object} opts
 * @param {string} opts.apiBrowse  e.g. "/api/ogf_browse"
 * @param {HTMLElement} opts.container
 * @param {(rel:string)=>void} opts.onPickFile
 * @param {string} [opts.emptyHint]
 */
export function createVfsLazyTree(opts) {
  const apiBrowse = opts.apiBrowse;
  const container = opts.container;
  const onPickFile = opts.onPickFile;
  const emptyHint = opts.emptyHint || "Nothing in the mounted data.";

  let prefix = "";
  let loadSeq = 0;
  let lastSearch = "";

  function setStatus(html) {
    if (!container) return;
    container.innerHTML = html;
  }

  async function fetchBrowse(q) {
    const params = new URLSearchParams();
    if (q && q.trim()) {
      params.set("q", q.trim());
      params.set("search_limit", "2000");
    } else {
      params.set("prefix", prefix || "");
      params.set("file_limit", "400");
    }
    const res = await fetch(`${apiBrowse}?${params.toString()}`);
    const data = await res.json().catch(() => null);
    if (!res.ok || !data || data.ok === false) {
      throw new Error((data && data.error) || `HTTP ${res.status}`);
    }
    return data;
  }

  function renderBrowse(data) {
    if (!container) return;
    container.innerHTML = "";
    const head = document.createElement("div");
    head.className = "stat-card";
    head.style.cssText = "font-size:11px;color:var(--text-muted);margin-bottom:6px;line-height:1.45;";
    const crumbs = prefix
      ? `<button type="button" class="btn" data-vfs-up style="padding:2px 7px;font-size:10px;margin-right:6px;">↑ Up</button>`
        + `<code>${escapeHtml(prefix)}</code>`
      : "<span>Root</span>";
    const note = data.truncated
      ? ` · showing first ${data.returned_files} of ${data.file_count} files here`
      : "";
    head.innerHTML = `${crumbs}<div style="margin-top:4px;">${data.entries_under_prefix.toLocaleString("en-US")} entries under this folder · ${data.catalog_total.toLocaleString("en-US")} total in mount${note}</div>`;
    container.appendChild(head);
    head.querySelector("[data-vfs-up]")?.addEventListener("click", () => {
      prefix = data.parent_prefix || "";
      load("");
    });

    if (!data.subdirs.length && !data.files.length) {
      const empty = document.createElement("div");
      empty.className = "list-item";
      empty.style.color = "var(--text-muted)";
      empty.textContent = "This folder is empty in the mounted data.";
      container.appendChild(empty);
      return;
    }

    data.subdirs.forEach((sd) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "spawn-group-head";
      btn.style.width = "100%";
      btn.innerHTML = `<span class="spawn-group-caret">▸</span><span class="spawn-group-label">${escapeHtml(sd.name)}/</span>`;
      btn.addEventListener("click", () => {
        prefix = sd.path || "";
        load("");
      });
      container.appendChild(btn);
    });

    data.files.forEach((rel) => {
      const base = String(rel).split("/").pop();
      const row = document.createElement("div");
      row.className = "list-item spawn-item";
      row.title = rel;
      row.innerHTML = `<div class="spawn-main"><div class="spawn-name-row"><strong class="spawn-name">${escapeHtml(base)}</strong></div></div>`;
      row.addEventListener("click", () => onPickFile(rel));
      container.appendChild(row);
    });
  }

  function renderSearch(data, q) {
    if (!container) return;
    container.innerHTML = "";
    const head = document.createElement("div");
    head.className = "stat-card";
    head.style.cssText = "font-size:11px;color:var(--text-muted);margin-bottom:6px;";
  const trunc = data.truncated
      ? ` (first ${data.returned} shown — refine search)`
      : "";
    head.textContent = `${data.total.toLocaleString("en-US")} match${data.total === 1 ? "" : "es"} for "${q}"${trunc}`;
    container.appendChild(head);

    if (!data.matches.length) {
      const empty = document.createElement("div");
      empty.className = "list-item";
      empty.style.color = "var(--text-muted)";
      empty.textContent = `No files match "${q}" in the mounted data.`;
      container.appendChild(empty);
      return;
    }

    data.matches.forEach((rel) => {
      const base = String(rel).split("/").pop();
      const dir = String(rel).slice(0, String(rel).length - base.length);
      const row = document.createElement("div");
      row.className = "list-item spawn-item";
      row.title = rel;
      row.innerHTML = `<div class="spawn-main"><div class="spawn-name-row"><strong class="spawn-name">${escapeHtml(base)}</strong></div>`
        + `<div class="sub spawn-meta">${escapeHtml(dir)}</div></div>`;
      row.addEventListener("click", () => onPickFile(rel));
      container.appendChild(row);
    });
  }

  // Latest request wins: a slower, older fetch must never overwrite a newer
  // query's results (typing fires one search per keystroke). The previous
  // `loading` guard silently dropped the newest query while a fetch was in
  // flight, leaving results for an older search on screen.
  async function load(q) {
    if (!container) return;
    const seq = ++loadSeq;
    lastSearch = q || "";
    setStatus('<div class="list-item" style="color:var(--text-muted);">Loading…</div>');
    try {
      const data = await fetchBrowse(q);
      if (seq !== loadSeq) return;
      if (q && q.trim()) {
        renderSearch(data, q.trim());
      } else {
        renderBrowse(data);
      }
    } catch (err) {
      if (seq !== loadSeq) return;
      setStatus(`<div class="stat-card" style="color:#d29a86;font-size:11px;">`
        + `Could not load file tree (${escapeHtml((err && err.message) || err)}). `
        + `${escapeHtml(emptyHint)} Retry your search or reopen this tab.</div>`);
    }
  }

  return {
    load,
    resetToRoot() {
      prefix = "";
      return load("");
    },
    getPrefix: () => prefix,
  };
}