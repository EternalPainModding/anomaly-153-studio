/**
 * frontend/modules/ltx_editor_tab.js  (M2.3 slice 27)
 * Tab 3: LTX editor, overrides, diff
 */
"use strict";

import { createVfsLazyTree } from "./vfs_lazy_tree.js";
import { initLtxProjectSwitch } from "./ltx_project_switch.js";
// === TAB 3: LTX CONFIG EDITOR ===
let ltxLazyTree = null;
let currentLtxRel = '';
let ltxLoadedRel = '';
let ltxLoadToken = 0;
// Dirty-state tracking: user edits are flagged via the editor's input
// event and cleared by the last load/save. Unsaved edits must never be
// discarded silently when the user opens another LTX file.
let ltxDirty = false;
let ltxSaveInFlight = false;
let ltxLoadInFlight = false;
function ensureLtxLazyTree() {
  const container = document.getElementById('ltxList');
  if (!container) return null;
  if (!ltxLazyTree) {
    ltxLazyTree = createVfsLazyTree({
      apiBrowse: "/api/ltx_browse",
      container,
      onPickFile: (rel) => loadLtxFile(rel),
      emptyHint: 'Mount a full Anomaly installation in Settings for base-game configs.',
    });
  }
  return ltxLazyTree;
}
async function searchLtxList() {
  // Latest search wins (kept on the function so the page-level function stays
  // self-contained when extracted for headless tests).
  const token = (searchLtxList._token = (searchLtxList._token || 0) + 1);
  const q = document.getElementById('ltxSearch')?.value || '';
  const header = document.getElementById('ltxFilesHeader');
  const container = document.getElementById('ltxList');
  if (!container) return [];
  let data;
  try {
    const res = await fetch(`/api/ltx_list?q=${encodeURIComponent(q)}&limit=250`);
    data = await res.json().catch(() => null);
    if (!res.ok || !data || data.ok === false || !Array.isArray(data.matches)) {
      throw new Error((data && data.error) || `HTTP ${res.status}`);
    }
  } catch (err) {
    if (token !== searchLtxList._token) return [];
    if (header) header.textContent = 'LTX Configs (?)';
    container.innerHTML = '<div class="list-item" style="color:#d29a86;">'
      + `LTX list could not be loaded (${escapeHtml((err && err.message) || String(err))}). `
      + 'Nothing is listed; search again to retry.</div>';
    return [];
  }
  // A newer keystroke already started its own search: an older response must
  // not overwrite the list with stale matches for a previous query.
  if (token !== searchLtxList._token) return data.matches;
  const matches = data.matches;
  if (header) {
    if (!q.trim()) {
      try {
        const br = await fetch('/api/ltx_browse?prefix=');
        const bd = await br.json().catch(() => null);
        if (token !== searchLtxList._token) return matches;
        if (br.ok && bd && bd.ok) {
          header.textContent = `LTX Configs (${bd.catalog_total.toLocaleString('en-US')} in mount)`;
        } else {
          header.textContent = data.truncated
            ? `LTX Configs (${matches.length} of ${data.total} shown, refine search)`
            : `LTX Configs (${matches.length})`;
        }
      } catch (_e) {
        if (token !== searchLtxList._token) return matches;
        header.textContent = data.truncated
          ? `LTX Configs (${matches.length} of ${data.total} shown, refine search)`
          : `LTX Configs (${matches.length})`;
      }
    } else {
      header.textContent = data.truncated
        ? `LTX Configs (${matches.length} of ${data.total} shown, refine search)`
        : `LTX Configs (${matches.length})`;
    }
  }
  if (token !== searchLtxList._token) return matches;
  const tree = ensureLtxLazyTree();
  if (tree) {
    try {
      await tree.load(q.trim());
    } catch (_e) { /* vfs_lazy_tree shows tree error */ }
  }
  if (token !== searchLtxList._token) return matches;
  const hasTreeRows = typeof container.querySelector === 'function'
    && container.querySelector('.spawn-item, .spawn-group-head, .list-item');
  if (matches.length === 0 && !hasTreeRows) {
    container.innerHTML = '<div class="list-item" style="color:#a3a49b;">'
      + 'No LTX files in the mounted data match. Mount a full Anomaly installation in Settings for base-game configs.</div>';
  }
  return matches;
}

// Mark the editor dirty only on real user input (typing, paste, drag-drop,
// undo). Comparing the textarea to the last loaded/saved content alone would
// flag a harmless initial-population race as "unsaved changes".
let ltxEditorTrackingEl = null;
function onLtxEditorInput() {
  ltxDirty = true;
  refreshLtxDirtyUi();
}
function trackLtxEditorInput() {
  const editor = document.getElementById('ltxEditor');
  if (!editor || typeof editor.addEventListener !== 'function') return;
  if (ltxEditorTrackingEl === editor) return;
  if (ltxEditorTrackingEl && typeof ltxEditorTrackingEl.removeEventListener === 'function') {
    try { ltxEditorTrackingEl.removeEventListener('input', onLtxEditorInput); } catch (_e) { /* stale element */ }
  }
  ltxEditorTrackingEl = editor;
  editor.addEventListener('input', onLtxEditorInput);
}

function isLtxDirty() {
  if (!currentLtxRel || currentLtxRel !== ltxLoadedRel) return false;
  return ltxDirty;
}

function refreshLtxDirtyUi() {
  const dirty = isLtxDirty();
  const badge = document.getElementById('ltxDirtyBadge');
  if (badge) badge.style.display = dirty ? '' : 'none';
  const pathEl = document.getElementById('currentLtxPath');
  if (pathEl && currentLtxRel) pathEl.textContent = currentLtxRel + (dirty ? ' *' : '');
}

function setLtxStatus(message, isError) {
  const statusEl = document.getElementById('ltxSaveStatus');
  if (!statusEl) return;
  statusEl.style.color = isError ? '#d29a86' : '';
  statusEl.textContent = message || '';
  refreshLtxDirtyUi();
}

// Guard against silently discarding unsaved edits when the user picks a
// different LTX file. Returns false (and aborts the load) when the user
// cancels or when no confirmation UI is available -- destructive actions
// are never auto-confirmed.
async function confirmDiscardLtxChanges() {
  if (typeof window.studioConfirm !== 'function') return false;
  const ok = await window.studioConfirm({
    title: 'Unsaved LTX changes',
    message: `You have unsaved changes in ${currentLtxRel}. Opening another file will discard them.\n\nSave your changes first, or discard them to continue.`,
    confirmLabel: 'Discard changes',
    cancelLabel: 'Keep editing',
  });
  return Boolean(ok);
}

async function loadLtxFile(rel, opts = null) {
  const options = opts || {};
  trackLtxEditorInput();
  if (!rel) return;
  if (currentLtxRel === rel && ltxLoadedRel === rel && !options.forceReload) return;
  if (ltxLoadInFlight) return;
  ltxLoadInFlight = true;
  if (isLtxDirty() && !options.skipDirtyPrompt) {
    const ok = await confirmDiscardLtxChanges();
    if (!ok) {
      ltxLoadInFlight = false;
      setLtxStatus('Save abandoned: unsaved changes kept. Save or discard them first.', true);
      return;
    }
  }
  const token = ++ltxLoadToken;
  const statusEl = document.getElementById('ltxSaveStatus');
  try {
    const res = await fetch(`/api/ltx/${encodeURIComponent(rel)}`);
    const data = await res.json().catch(() => null);
    if (token !== ltxLoadToken) return;
    if (!res.ok || !data || typeof data.content !== 'string') {
      throw new Error((data && data.error) || `HTTP ${res.status}`);
    }
    // Pfad/Editor erst nach Erfolg setzen: ein Ladefehler darf nie einen
    // leeren Editor auf eine echte Datei zeigen (Save wuerde sie leeren).
    currentLtxRel = rel;
    ltxLoadedRel = rel;
    ltxDirty = false;
    document.getElementById('currentLtxPath').textContent = rel;
    // Route LTX selection through the shared studioStore contract so the
    // Outliner/viewport/Inspector stay in sync for `kind: ltx`.
    if (typeof window.studioStore?.select === 'function') {
      window.studioStore.select([rel], { active: rel, mode: "translate", kind: 'ltx' });
    }
    document.getElementById('ltxEditor').value = data.content;
    // File B must not keep file A's validation banner.
    renderLtxValidation([], []);
    if (statusEl) {
      statusEl.style.color = '';
      // Paket U: say when the file came from the saved project
      // override (that copy is what the export ships).
      statusEl.textContent = data.source === 'project_override'
        ? `Project override (project '${data.project || ''}') — exports as ${data.export_path || ('gamedata/configs/' + rel)}`
        : '';
      refreshLtxDirtyUi();
    }
  } catch (err) {
    if (token !== ltxLoadToken) return;
    if (statusEl) {
      statusEl.style.color = '#d29a86';
      statusEl.textContent = (opts && opts.silent)
        ? 'No LTX file open — pick a config from the folder tree on the left.'
        : `LTX load failed (${rel}): ${err.message || err} — previous file stays open.`;
      refreshLtxDirtyUi();
    }
    if (!opts || !opts.silent) {
      window.showStudioToast?.(`LTX load failed (${rel}): ${err.message || err}`, true);
    }
  } finally {
    ltxLoadInFlight = false;
  }
}

async function saveCurrentLtx() {
  if (ltxSaveInFlight) return;
  trackLtxEditorInput();
  const saveBtn = document.getElementById('btnSaveLtx');
  if (!currentLtxRel || currentLtxRel !== ltxLoadedRel) {
    setLtxStatus('Save blocked: no LTX file loaded successfully.', true);
    return;
  }
  ltxSaveInFlight = true;
  if (saveBtn) {
    saveBtn.disabled = true;
    saveBtn.textContent = 'Saving...';
  }
  const relAtSave = currentLtxRel;
  const content = document.getElementById('ltxEditor').value;
  // M3.4 pre-flight: validate the edited LTX against the mounted base config
  // before anything is written. Conflicts block the save; warnings are shown
  // but do not block. If validation itself cannot run, block honestly.
  try {
    const validation = await validateLtx(relAtSave, content);
    if (validation === null) {
      setLtxStatus('Save blocked: LTX validation could not run.', true);
      return;
    }
    renderLtxValidation(validation.conflicts || [], validation.warnings || []);
    if ((validation.conflicts || []).length) {
      setLtxStatus('Save blocked: LTX conflict (engine abort risk) — fix the sections above.', true);
      return;
    }
    try {
      const res = await fetch('/api/save_ltx', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path: relAtSave, content })
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || !data.ok) {
        throw new Error(data.error || data.message_en || `HTTP ${res.status}`);
      }
      // The saved bytes are exactly `content`. If the editor changed while
      // the request was in flight it must remain dirty (badge stays visible).
      hideLtxDiff(); // a shown diff is stale after a save
      renderLtxValidation(validation.conflicts || [], validation.warnings || []); // re-show warnings, clear when clean
      refreshLtxOverrides();
      const unchanged = document.getElementById('ltxEditor').value === content;
      ltxDirty = !unchanged;
      setLtxStatus(
        unchanged
          ? (data.export_path
              ? `Saved to project '${data.project || ''}' (${data.bytes} Bytes) — exports as ${data.export_path}`
              : `Saved (${data.bytes} Bytes)`)
          : `Saved (${data.bytes} Bytes) — unsaved changes remain`,
        false);
    } catch (err) {
      setLtxStatus(`Save failed (${relAtSave}): ${err.message || err}`, true);
      window.showStudioToast?.(`LTX save failed: ${err.message || err}`, true);
    }
  } finally {
    ltxSaveInFlight = false;
    if (saveBtn) {
      saveBtn.disabled = false;
      saveBtn.textContent = 'Save LTX File';
    }
  }
}

// === M3.4: LTX/DLTX conflict-warning validation (pre-save) ===
// Calls the live POST /api/ltx/validate route (owned by
// backend/routes/ltx_dltx.py) before a save so a plain-duplicate-section
// conflict (engine abort, the prom_9 crash) is blocked and an
// override-of-nothing warning is surfaced.  Warnings never block a save.

async function validateLtx(rel, content) {
  try {
    const res = await fetch('/api/ltx/validate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path: rel, content })
    });
    const data = await res.json().catch(() => null);
    if (!res.ok || !data || typeof data.ok !== 'boolean') {
      throw new Error((data && data.error) || `HTTP ${res.status}`);
    }
    return data;
  } catch (err) {
    window.showStudioToast?.(`LTX validation could not run: ${err.message || err}`, true);
    return null;
  }
}

function formatLtxConflictLine(c) {
  if (c && c.message) {
    return `Line ${c.line_no}: ${String(c.message)}`;
  }
  const section = String(c.section || '');
  return `Line ${c.line_no}: [${section}] redeclares an existing base section. Use ![${section}] (override marker).`;
}

function formatLtxWarningLine(w) {
  if (w && w.message) {
    return `Line ${w.line_no}: ${String(w.message)}`;
  }
  const section = String(w.section || '');
  return `Line ${w.line_no}: ![${section}] overrides a section absent from the base config; use a plain [${section}] for a new section.`;
}

function renderLtxValidation(conflicts, warnings) {
  const panel = document.getElementById('ltxValidationPanel');
  if (!panel) return;
  let html = '';
  if (Array.isArray(conflicts) && conflicts.length) {
    html += '<div style="color:#d29a86; margin-bottom:6px;"><strong>Conflicts (save blocked — engine abort risk):</strong></div>';
    conflicts.forEach(c => {
      html += `<div style="margin-left:14px; color:#d29a86;">${escapeHtml(formatLtxConflictLine(c))}</div>`;
    });
  }
  if (Array.isArray(warnings) && warnings.length) {
    html += '<div style="color:#e8c27a; margin-bottom:6px;"><strong>Warnings:</strong></div>';
    warnings.forEach(w => {
      html += `<div style="margin-left:14px; color:#e8c27a;">${escapeHtml(formatLtxWarningLine(w))}</div>`;
    });
  }
  if (html) {
    panel.innerHTML = html;
    panel.style.display = '';
  } else {
    panel.innerHTML = '';
    panel.style.display = 'none';
  }
}

// === TAB 3b: LTX PROJECT OVERRIDES (Paket V) ===
// List/delete for the overrides Paket U introduced.  Delete is a
// soft-delete into the project trash with an Undo token; the
// confirmation says exactly what happens (export, mount cache,
// editor reload) before anything moves.
let ltxOverrideUndo = null; // {path, trash_token} of last delete

function setLtxOverrideStatus(html) {
  const el = document.getElementById('ltxOverrideStatus');
  if (!el) return;
  el.innerHTML = html || '';
  el.style.display = html ? '' : 'none';
}

async function refreshLtxOverrides() {
  const list = document.getElementById('ltxOverrideList');
  const header = document.getElementById('ltxOverridesHeader');
  if (!list) return;
  try {
    const res = await fetch('/api/ltx_overrides');
    const data = await res.json().catch(() => null);
    if (!res.ok || !data || !Array.isArray(data.files)) {
      throw new Error((data && data.error) || `HTTP ${res.status}`);
    }
    if (header) {
      header.textContent =
        `Project Overrides (${data.count}) — ${data.project || ''}`;
    }
    // Paket W: trash/originals are never auto-deleted; show their
    // size so the growth is a visible decision, not a surprise.
    const storageEl = document.getElementById('ltxOverrideStorage');
    if (storageEl && data.storage) {
      const t = data.storage.trash || {};
      const o = data.storage.originals || {};
      const capped = (t.truncated || o.truncated)
        ? ' (scan capped, actual size may be larger)' : '';
      storageEl.textContent =
        `Trash: ${t.files || 0} file(s), ${t.bytes || 0} Bytes · `
        + `Pre-edit snapshots: ${o.files || 0} file(s), `
        + `${o.bytes || 0} Bytes${capped} — nothing is `
        + 'auto-deleted; no rotation yet.';
      storageEl.style.display = '';
    }
    list.innerHTML = '';
    if (!data.files.length) {
      list.innerHTML = '<div class="list-item" style="color:#a3a49b;">'
        + 'No LTX overrides in this project yet. Saving a file in '
        + 'the editor creates one; it then ships in the export.</div>';
    }
    data.files.forEach(f => {
      const div = document.createElement('div');
      div.className = 'list-item';
      div.style.alignItems = 'flex-start';
      const info = document.createElement('div');
      info.style.cssText = 'word-break:break-all; flex:1;';
      info.innerHTML = `<div>${escapeHtml(f.path)}</div>`
        + `<div style="color:#a3a49b; font-size:11px;">${f.bytes} Bytes`
        + ` — exports as ${escapeHtml(f.export_path || '')}`
        + (f.has_original ? '' : ' — no pre-edit snapshot (legacy)')
        + '</div>';
      info.title = 'Open in editor';
      info.onclick = () => loadLtxFile(f.path);
      const diffBtn = document.createElement('button');
      diffBtn.className = 'btn';
      diffBtn.textContent = 'Diff';
      diffBtn.title = f.has_original
        ? 'Show diff: pre-edit original vs. this override'
        : 'No pre-edit snapshot (legacy) — diff unavailable, '
          + 'click for the honest reason';
      diffBtn.style.cssText = 'padding:2px 8px; font-size:11px;';
      diffBtn.onclick = (ev) => { ev.stopPropagation(); showLtxDiff(f); };
      const del = document.createElement('button');
      del.className = 'btn';
      del.textContent = 'Delete';
      del.title = 'Move this override to the project trash (Undo available)';
      del.style.cssText = 'padding:2px 8px; font-size:11px; color:#d29a86;';
      del.onclick = (ev) => { ev.stopPropagation(); deleteLtxOverride(f); };
      div.appendChild(info);
      div.appendChild(diffBtn);
      div.appendChild(del);
      list.appendChild(div);
    });
    if (Array.isArray(data.errors) && data.errors.length) {
      setLtxOverrideStatus('<span style="color:#d29a86;">Export blocked: '
        + data.errors.map(e => escapeHtml(e.message_en || e.code || ''))
            .join('; ') + '</span>');
    }
    return data;
  } catch (err) {
    if (header) header.textContent = 'Project Overrides (?)';
    list.innerHTML = '<div class="list-item" style="color:#d29a86;">'
      + `Override list failed: ${escapeHtml(err.message || String(err))}</div>`;
    return null;
  }
}

// === TAB 3c: LTX OVERRIDE DIFF (Paket W) ===
// Unified diff of an override against its pre-edit snapshot.
// Legacy overrides have no snapshot: the panel then shows the
// honest reason instead of a diff against the mount cache, which
// may already contain the edit and would lie about the change.
let ltxDiffToken = 0;

function hideLtxDiff() {
  ltxDiffToken++;
  const panel = document.getElementById('ltxDiffPanel');
  if (panel) panel.style.display = 'none';
}

async function showLtxDiff(f) {
  const token = ++ltxDiffToken;
  const panel = document.getElementById('ltxDiffPanel');
  const title = document.getElementById('ltxDiffTitle');
  const body = document.getElementById('ltxDiffBody');
  if (!panel || !title || !body) return;
  panel.style.display = '';
  title.textContent = `Diff: ${f.path} (loading…)`;
  body.textContent = '';
  try {
    const res = await fetch(
      `/api/ltx_overrides/diff?path=${encodeURIComponent(f.path)}`);
    const data = await res.json().catch(() => null);
    if (token !== ltxDiffToken) return;
    if (!res.ok || !data || !data.ok) {
      throw new Error((data && data.error) || `HTTP ${res.status}`);
    }
    if (!data.diff_available) {
      title.textContent = `Diff unavailable: ${data.path}`;
      body.style.whiteSpace = 'normal'; // prose wraps, diff lines don't
      body.textContent = data.reason
        || 'No original available to diff against.';
      return;
    }
    body.style.whiteSpace = '';
    title.textContent = `Diff: ${data.path} — `
      + `+${data.added_lines} / -${data.removed_lines} line(s) `
      + 'vs. pre-edit original';
    body.textContent = '';
    if (!data.diff) {
      body.style.whiteSpace = 'normal';
      body.textContent = 'No differences — this override is '
        + 'identical to the pre-edit original.';
    } else {
      // textContent per line: diff content is user file content
      // and must never be parsed as HTML.
      data.diff.split('\n').forEach(line => {
        const div = document.createElement('div');
        div.textContent = line || ' ';
        if (line.startsWith('+++') || line.startsWith('---')) {
          div.className = 'ltx-diff-meta';
        } else if (line.startsWith('+')) {
          div.className = 'ltx-diff-add';
        } else if (line.startsWith('-')) {
          div.className = 'ltx-diff-del';
        } else if (line.startsWith('@@')) {
          div.className = 'ltx-diff-hunk';
        }
        body.appendChild(div);
      });
    }
    if (data.diff_truncated && data.reason) {
      const note = document.createElement('div');
      note.className = 'ltx-diff-meta';
      note.textContent = data.reason;
      body.appendChild(note);
    }
  } catch (err) {
    if (token !== ltxDiffToken) return;
    title.textContent = `Diff failed: ${f.path}`;
    body.style.whiteSpace = 'normal';
    body.textContent = `Diff failed (${f.path}): `
      + `${err.message || String(err)}`;
  }
}

async function deleteLtxOverride(f) {
  const isOpen = currentLtxRel === f.path;
  const cacheLine = f.has_original
    ? 'The mount cache is restored to the pre-edit original.'
    : 'No pre-edit snapshot exists for this legacy override, so the '
      + 'mount cache still shows the edit until the next remount.';
  const ok = await window.studioConfirm({
    title: `Delete LTX override "${f.path}"?`,
    message: `It will no longer be exported as ${f.export_path}. `
      + 'The file is moved to the project trash (not erased) and '
      + 'Undo can restore it.\n'
      + cacheLine
      + (isOpen ? '\nThe editor reloads this file; unsaved editor '
        + 'changes are lost.' : ''),
    confirmLabel: 'Delete override',
  });
  if (!ok) return;
  try {
    const res = await fetch('/api/ltx_overrides/delete', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path: f.path })
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok || !data.ok) {
      throw new Error(data.error || `HTTP ${res.status}`);
    }
    ltxOverrideUndo = { path: data.path, trash_token: data.trash_token };
    setLtxOverrideStatus(
      `<span>${escapeHtml(data.message || 'Override deleted.')}</span> `
      + '<button class="btn ltx-override-undo-btn" '
      + 'style="padding:2px 8px; font-size:11px;">Undo</button>');
    document.querySelector('.ltx-override-undo-btn').onclick =
      undoDeleteLtxOverride;
    hideLtxDiff();
    await refreshLtxOverrides();
    if (isOpen) await loadLtxFile(f.path, { skipDirtyPrompt: true });
  } catch (err) {
    setLtxOverrideStatus('<span style="color:#d29a86;">Delete failed '
      + `(${escapeHtml(f.path)}): ${escapeHtml(err.message || String(err))}</span>`);
    window.showStudioToast?.(`LTX override delete failed: ${err.message || err}`, true);
  }
}

async function undoDeleteLtxOverride() {
  if (!ltxOverrideUndo) return;
  const undo = ltxOverrideUndo;
  try {
    const res = await fetch('/api/ltx_overrides/restore', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(undo)
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok || !data.ok) {
      throw new Error(data.error || `HTTP ${res.status}`);
    }
    ltxOverrideUndo = null;
    setLtxOverrideStatus(escapeHtml(
      data.message || `Override restored: ${data.path}`));
    hideLtxDiff();
    await refreshLtxOverrides();
    if (currentLtxRel === data.path) await loadLtxFile(data.path, { skipDirtyPrompt: true });
  } catch (err) {
    // Keep the Undo handle: a conflict (newer override saved) is
    // resolved by deleting that one first, then Undo works again.
    setLtxOverrideStatus('<span style="color:#d29a86;">Undo failed: '
      + `${escapeHtml(err.message || String(err))}</span> `
      + '<button class="btn ltx-override-undo-btn" '
      + 'style="padding:2px 8px; font-size:11px;">Undo</button>');
    document.querySelector('.ltx-override-undo-btn').onclick =
      undoDeleteLtxOverride;
  }
}
// Exposed for headless Node testing of the M3.4 pre-save validation flow
// and the dirty-state guard (R1 workflow polish).
export {
  validateLtx, renderLtxValidation, saveCurrentLtx, loadLtxFile,
  formatLtxWarningLine, formatLtxConflictLine, isLtxDirty, refreshLtxDirtyUi,
  trackLtxEditorInput,
};
export function setLtxLoadedForTesting(rel) {
  trackLtxEditorInput();
  currentLtxRel = rel;
  ltxLoadedRel = rel;
  ltxDirty = false;
}
async function openInspectorSectionInConfig(sectionName) {
  const sec = (sectionName || document.getElementById("inspSection")?.value || "").trim();
  if (!sec) {
    window.showStudioToast?.("No LTX section selected to open in Config.", true);
    return;
  }
  let rel = "";
  try {
    const res = await fetch(`/api/ltx_list?q=${encodeURIComponent(sec)}&limit=120`);
    const data = await res.json().catch(() => null);
    const matches = (data && Array.isArray(data.matches)) ? data.matches : [];
    rel = matches.find((m) => String(m).toLowerCase().includes(sec.toLowerCase()))
      || matches[0]
      || "";
  } catch (err) {
    window.showStudioToast?.(`LTX lookup failed: ${(err && err.message) || err}`, true);
    return;
  }
  if (!rel) {
    window.showStudioToast?.(`No mounted LTX file matched section "${sec}". Try Config search.`, true);
    if (typeof window.switchTab === "function") window.switchTab("ltx");
    return;
  }
  if (typeof window.switchTab === "function") window.switchTab("ltx");
  await loadLtxFile(rel);
  window.showStudioToast?.(`Opened config for section "${sec}" (${rel})`, false);
}

export function createStub() { return {}; }
if (typeof document !== 'undefined') trackLtxEditorInput();
if (typeof window !== "undefined") {
  window.searchLtxList = searchLtxList;
  window.loadLtxFile = loadLtxFile;
  window.openInspectorSectionInConfig = openInspectorSectionInConfig;
  window.saveCurrentLtx = saveCurrentLtx;
  window.validateLtx = validateLtx;
  window.setLtxOverrideStatus = setLtxOverrideStatus;
  window.refreshLtxOverrides = refreshLtxOverrides;
  window.hideLtxDiff = hideLtxDiff;
  window.showLtxDiff = showLtxDiff;
  window.deleteLtxOverride = deleteLtxOverride;
  window.undoDeleteLtxOverride = undoDeleteLtxOverride;
  window.setLtxLoadedForTesting = setLtxLoadedForTesting;
}
initLtxProjectSwitch({ isDirty: isLtxDirty, reload: (rel) => loadLtxFile(rel, { forceReload: true, skipDirtyPrompt: true }) });

