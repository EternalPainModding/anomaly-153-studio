/**
 * frontend/modules/inspector_numeric.js
 *
 * Strict numeric parsing/marking for the World-tab Inspector.  The legacy
 * `parseFloat(...) || 0` pattern silently turned an empty, hex, comma or
 * non-finite input into 0 and autosaved it.  These helpers reject that input
 * instead, so a bad field blocks the commit (and the live auto-save) and is
 * highlighted instead of corrupting the spawn.
 */
"use strict";

const NUMERIC_RE = /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/;
const INSPECTOR_NUMBER_IDS = [
  'inspPosX', 'inspPosY', 'inspPosZ',
  'inspRotX', 'inspRotY', 'inspRotZ',
];

/** Parse a finite decimal/scientific number. Returns { ok, value }. */
export function parseInspectorNumber(raw) {
  const text = String(raw ?? '').trim();
  if (!text || !NUMERIC_RE.test(text)) return { ok: false, value: null };
  const value = Number(text);
  if (!Number.isFinite(value)) return { ok: false, value: null };
  return { ok: true, value };
}

function markField(id, ok) {
  const el = document.getElementById(id);
  if (!el) return;
  if (ok) {
    el.style.outline = '';
    el.style.borderColor = '';
    el.classList.remove('inspector-invalid');
  } else {
    el.style.outline = '1px solid #d29a86';
    el.style.borderColor = '#d29a86';
    el.classList.add('inspector-invalid');
  }
}

/** Clear any red invalid-field marking (call after a successful edit). */
export function clearInspectorNumberErrors() {
  for (const id of INSPECTOR_NUMBER_IDS) markField(id, true);
}

/**
 * Read and validate all six numeric inspector fields.
 * Returns { ok: true, position, rotation } (position in world units,
 * rotation in degrees) or { ok: false } with invalid fields marked red.
 */
export function readSpawnInspectorNumbers() {
  const values = {};
  let ok = true;
  for (const id of INSPECTOR_NUMBER_IDS) {
    const parsed = parseInspectorNumber(document.getElementById(id)?.value);
    values[id] = parsed;
    if (!parsed.ok) ok = false;
    markField(id, parsed.ok);
  }
  if (!ok) return { ok: false };
  return {
    ok: true,
    position: [values.inspPosX.value, values.inspPosY.value, values.inspPosZ.value],
    rotation: [values.inspRotX.value, values.inspRotY.value, values.inspRotZ.value],
  };
}