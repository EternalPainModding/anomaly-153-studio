/**
 * Anomaly 1.5.3 Studio — Segment Nav Quest Item Cloner
 *
 * Extracted from `frontend/studio_segment_nav.js` (whole-file M2.3 split).
 *
 * Owns the quest-item cloner panel: template loading (GET /api/quests/
 * item_templates with built-in fallback list), section-id sanitization
 * (mirrors backend `_sanitize_section_id`), input validation, the modal
 * panel DOM, and the clone POST to `/api/quests/clone_item`.
 *
 * Imports `studioSegmentToast` (from `studio_segment_nav_toast.js`) as its
 * local `showStudioToast`, matching the IIFE-local binding the code had
 * before extraction. English (EN) only. Loads headless under Node (no DOM
 * access at import time; `clonerSanitizeSectionId`/`clonerValidateInput` are
 * pure and run under plain Node).
 */

import { studioSegmentToast as showStudioToast } from "./studio_segment_nav_toast.js";

// Valid quest-item template_ids (mirror of the backend catalog; used
// as fallback when GET /api/quests/item_templates is unreachable).
// Arbitrary item sections like pda/detector_elite/wpn_pm are NOT valid
// template_ids and the cloner rejects them (B10).
const QUEST_ITEM_TEMPLATE_FALLBACK = [
  { template_id: 'safe_container', label_en: 'Armored Military / Transceiver Case' },
  { template_id: 'box_black', label_en: 'Flight Recorder / Blackbox' },
  { template_id: 'box_toolkit_3', label_en: 'Heavy Technical / Toolkit Package' },
  { template_id: 'notes_writing_book_2', label_en: 'Classified Field Journal / Documents' },
  { template_id: 'item_merger', label_en: 'Encrypted Main-Story Special Briefcase' },
];

async function loadQuestItemTemplates() {
  try {
    const resp = await fetch('/api/quests/item_templates');
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok || data.ok === false) {
      throw new Error(data.error || `HTTP ${resp.status}`);
    }
    const templates = (Array.isArray(data.templates) ? data.templates : [])
      .map(t => ({
        template_id: t.template_id || t.id,
        label_en: t.label_en || t.label_de || t.template_id || t.id,
      }))
      .filter(t => t.template_id);
    if (!templates.length) throw new Error('No quest item templates returned');
    return templates;
  } catch (err) {
    showStudioToast(
      'Quest Item Templates',
      `Could not load templates (${err.message || err}); using built-in list.`,
      true
    );
    return QUEST_ITEM_TEMPLATE_FALLBACK;
  }
}

function clonerSanitizeSectionId(raw) {
  // Mirror of backend _sanitize_section_id
  // (quest_item_cloner_service.py), minus its empty-string
  // default: the panel validates emptiness itself.
  let cleaned = String(raw || '').trim()
    .replace(/[^a-zA-Z0-9_]/g, '_').replace(/^_+|_+$/g, '')
    .toLowerCase();
  if (cleaned && /^[0-9]/.test(cleaned)) cleaned = 'q_' + cleaned;
  return cleaned;
}

function clonerValidateInput(templateId, sectionRaw, nameRaw) {
  const section = clonerSanitizeSectionId(sectionRaw);
  if (!templateId) {
    return { ok: false, error: 'Pick a quest item template first.' };
  }
  if (!section) {
    return { ok: false,
      error: 'Section ID is empty -- enter one (letters, digits, underscore). Nothing was cloned.' };
  }
  const name = String(nameRaw || '').trim()
    || `Quest-Item (${section})`;
  return {
    ok: true, templateId, section, name,
    // inv_name is a string-table id, not the display name.
    // The old prompt flow sent the display text as inv_name,
    // which landed verbatim in the LTX and as the XML string
    // id; the backend default st_<section>_name is correct.
    invName: `st_${section}_name`,
    sanitized: section !== String(sectionRaw || '').trim(),
  };
}

function ensureQuestItemClonerPanel() {
  let panel = document.getElementById('questItemClonerPanel');
  if (panel) return panel;
  panel = document.createElement('div');
  panel.id = 'questItemClonerPanel';
  panel.style.cssText = 'display:none;position:fixed;inset:0;z-index:100000;'
    + 'background:rgba(2,6,16,0.72);align-items:center;justify-content:center;';
  panel.innerHTML = `
    <div style="background:#202326;border:1px solid #8ab8b8;border-radius:10px;
                padding:16px 18px;width:min(480px,92vw);color:#e9e7de;
                display:flex;flex-direction:column;gap:8px;">
      <div style="font-weight:700;font-size:14px;color:#8ab8b8;">Quest Item Cloner</div>
      <div style="font-size:11px;color:#a3a49b;">
        Clones a verified quest-item template into the custom quest
        items index (LTX/DLTX + string table, bundled on export).
        An existing item with the same section ID is replaced --
        the result line says so.
      </div>
      <label style="font-size:11px;color:#bdbcb2;">Template
        <select id="selClonerTemplate" class="search-box" style="width:100%;padding:5px 6px;font-size:12px;margin-top:3px;"></select>
      </label>
      <label style="font-size:11px;color:#bdbcb2;">New section ID
        <input type="text" id="inpClonerSection" class="search-box" maxlength="128"
               style="width:100%;padding:5px 6px;font-size:12px;margin-top:3px;box-sizing:border-box;">
      </label>
      <label style="font-size:11px;color:#bdbcb2;">Inventory display name
        <input type="text" id="inpClonerName" class="search-box" maxlength="256"
               style="width:100%;padding:5px 6px;font-size:12px;margin-top:3px;box-sizing:border-box;">
      </label>
      <div id="lblClonerPreview" style="font-size:11px;color:#a3a49b;font-family:monospace;"></div>
      <div id="lblClonerStatus" style="font-size:11px;color:#bdbcb2;"></div>
      <div style="display:flex;gap:8px;justify-content:flex-end;">
        <button type="button" class="btn" id="btnClonerClose" style="padding:5px 10px;font-size:12px;">Close</button>
        <button type="button" class="btn primary" id="btnClonerClone" style="padding:5px 10px;font-size:12px;">Clone quest item</button>
      </div>
    </div>`;
  document.body.appendChild(panel);

  const sel = panel.querySelector('#selClonerTemplate');
  const inpSection = panel.querySelector('#inpClonerSection');
  const inpName = panel.querySelector('#inpClonerName');
  const preview = panel.querySelector('#lblClonerPreview');
  const status = panel.querySelector('#lblClonerStatus');
  const refreshPreview = () => {
    const v = clonerValidateInput(sel.value, inpSection.value, inpName.value);
    preview.textContent = v.ok
      ? `Will write [${v.section}] from template ${v.templateId}, `
        + `inv_name = ${v.invName}`
        + (v.sanitized ? ' (section ID was sanitized to this form)' : '')
      : v.error;
  };
  panel._refreshClonerPreview = refreshPreview;
  sel.addEventListener('change', () => {
    // Follow the template with the defaults until the user
    // typed their own section/name.
    if (!inpSection.dataset.touched) {
      inpSection.value = `quest_${sel.value}_custom`;
    }
    if (!inpName.dataset.touched) {
      inpName.value = `Quest-Item (${inpSection.value})`;
    }
    refreshPreview();
  });
  inpSection.addEventListener('input', () => {
    inpSection.dataset.touched = '1';
    refreshPreview();
  });
  inpName.addEventListener('input', () => {
    inpName.dataset.touched = '1';
    refreshPreview();
  });
  const close = () => { panel.style.display = 'none'; };
  panel.querySelector('#btnClonerClose')
    .addEventListener('click', close);
  panel.addEventListener('click', (ev) => {
    if (ev.target === panel) close();
  });
  panel.addEventListener('keydown', (ev) => {
    if (ev.key === 'Escape') close();
  });
  panel.querySelector('#btnClonerClone')
    .addEventListener('click', async () => {
      const v = clonerValidateInput(
        sel.value, inpSection.value, inpName.value);
      if (!v.ok) {
        status.textContent = v.error;
        status.style.color = '#d29a86';
        return;
      }
      const autoStart = Boolean(
        document.getElementById('chkQuestAutoStart')?.checked);
      status.textContent = 'Cloning…';
      status.style.color = '#bdbcb2';
      try {
        const resp = await fetch('/api/quests/clone_item', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            template_id: v.templateId,
            section_id: v.section,
            name_en: v.name,
            quest_item: true,
            can_trade: false,
            auto_start_test_mode: autoStart
          })
        });
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok || data.ok === false) {
          throw new Error(data.error || `HTTP ${resp.status}`);
        }
        const replacedNote = data.replaced
          ? ' Replaced the existing custom item with this section ID.'
          : '';
        status.textContent =
          `Cloned [${data.section_id || v.section}] from template `
          + `${data.template_id || v.templateId}; inv_name = `
          + `${(data.item && data.item.inv_name) || v.invName}.`
          + replacedNote
          + (data.bundle
            ? ' Bundled into gamedata.'
            : ' DLTX/LTX blocks generated (bundled on export).');
        status.style.color = '#a9b287';
        showStudioToast(
          'Quest Item Cloned Successfully',
          `Section: [${data.section_id || v.section}]\n`
            + `Template: [${data.template_id || v.templateId}]`
            + replacedNote
            + (data.index_path ? `\nIndex: ${data.index_path}` : ''),
          false
        );
        window.dispatchEvent(
          new CustomEvent('questItemCloned', { detail: data }));
      } catch (err) {
        status.textContent =
          `Clone failed: ${err.message || err}`;
        status.style.color = '#d29a86';
        showStudioToast(
          'Quest Item Clone Error', String(err.message || err), true);
      }
    });
  return panel;
}

export async function triggerQuestItemCloner() {
  const panel = ensureQuestItemClonerPanel();
  panel.style.display = 'flex';
  const sel = panel.querySelector('#selClonerTemplate');
  const inpSection = panel.querySelector('#inpClonerSection');
  const inpName = panel.querySelector('#inpClonerName');
  const status = panel.querySelector('#lblClonerStatus');
  status.textContent = 'Loading templates…';
  status.style.color = '#bdbcb2';
  const templates = await loadQuestItemTemplates();
  const prev = sel.value;
  sel.innerHTML = templates.map((t) =>
    `<option value="${escapeHtml(t.template_id)}">`
    + `${escapeHtml(t.label_en)} [${escapeHtml(t.template_id)}]</option>`
  ).join('');
  if (templates.some((t) => t.template_id === prev)) sel.value = prev;
  if (!inpSection.dataset.touched) {
    inpSection.value = `quest_${sel.value}_custom`;
  }
  if (!inpName.dataset.touched) {
    inpName.value = `Quest-Item (${inpSection.value})`;
  }
  status.textContent = '';
  panel._refreshClonerPreview?.();
  inpSection.focus();
  inpSection.select();
}

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = text;
  return div.innerHTML;
}
