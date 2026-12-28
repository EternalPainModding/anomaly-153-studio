/**
 * frontend/modules/quest_reward_input.js
 * Shared parser for the quest inspector's "Goodwill" field.
 *
 * The backend (backend/story_campaign_presets_service.py) accepts whole
 * numbers, including 0, and numeric strings that parse to a finite whole
 * number.  The UI must not substitute 50 for 0 or truncate decimals:
 * that would silently rewrite the quest reward the user asked for.
 *
 * Pure module (no DOM) so it can be unit-tested under Node.
 *
 * Returns { ok: true, value: number } or { ok: false, error: string }.
 */
export function parseRewardGoodwill(raw) {
  const text = String(raw ?? "").trim();
  if (text === "") {
    return { ok: false, error: "must be a whole number." };
  }
  // Mirror the backend's decimal/scientific-notation parser (Python float)
  // without accepting hex/binary literals that Number() would silently
  // reinterpret (e.g. "0x10" -> 16) or non-finite tokens.
  if (!/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/.test(text)) {
    return { ok: false, error: "must be a whole number." };
  }
  const value = Number(text);
  if (!Number.isFinite(value) || !Number.isInteger(value)) {
    return { ok: false, error: "must be a whole number." };
  }
  return { ok: true, value };
}