/**
 * Canonical 3D asset registry and level-load generation.
 * One id maps to one record. Moves update that record in place.
 * Author / Credits: EternalPain
 */
(function (root) {
  "use strict";

  var MAX_ASSETS = 20000;
  var MAX_SYNC = 20000;

  function finiteNumber(value, fallback) {
    var n = Number(value);
    return Number.isFinite(n) ? n : fallback;
  }

  function sanitizePose(pose) {
    var src = pose || {};
    return {
      x: finiteNumber(src.x, 0),
      y: finiteNumber(src.y, 0),
      z: finiteNumber(src.z, 0),
      rotY: finiteNumber(src.rotY, 0),
      scale: finiteNumber(src.scale, 1)
    };
  }

  function createRegistry() {
    return { byId: Object.create(null), ids: [], generation: 0 };
  }

  function createLoadState() {
    return { generation: 0, abort: null };
  }

  function countById(reg, id) {
    if (!reg || !reg.byId) return 0;
    return reg.byId[String(id)] ? 1 : 0;
  }

  function upsertAsset(reg, id, fields) {
    var key = String(id || "");
    if (!reg || !key) return { created: false, asset: null, error: "missing id" };
    var meta = fields || {};
    if (reg.byId[key]) {
      var existing = reg.byId[key];
      if (meta.pose) existing.pose = sanitizePose(meta.pose);
      if (meta.mesh) existing.mesh = String(meta.mesh);
      if (meta.kind) existing.kind = String(meta.kind);
      existing.revision = (existing.revision || 1) + 1;
      return { created: false, asset: existing };
    }
    if (reg.ids.length >= MAX_ASSETS) return { created: false, asset: null, error: "limit" };
    var asset = {
      id: key,
      pose: sanitizePose(meta.pose),
      mesh: meta.mesh ? String(meta.mesh) : "",
      kind: meta.kind ? String(meta.kind) : "object",
      revision: 1
    };
    reg.byId[key] = asset;
    reg.ids.push(key);
    return { created: true, asset: asset };
  }

  function moveInPlace(reg, id, pose) {
    var key = String(id || "");
    var asset = reg && reg.byId ? reg.byId[key] : null;
    if (!asset) return { ok: false, copies: 0, asset: null };
    asset.pose = sanitizePose(pose);
    asset.revision = (asset.revision || 1) + 1;
    var copies = countById(reg, key);
    if (copies !== 1) throw new Error("canonical asset copy invariant broken for " + key);
    return { ok: true, copies: copies, asset: asset };
  }

  function removeMany(reg, removed) {
    var drop = Object.create(null);
    var n = Math.min(removed.length, MAX_ASSETS);
    for (var i = 0; i < n; i++) drop[removed[i]] = true;
    var next = [];
    var limit = Math.min(reg.ids.length, MAX_ASSETS);
    for (var j = 0; j < limit; j++) {
      var cur = reg.ids[j];
      if (drop[cur]) delete reg.byId[cur];
      else next.push(cur);
    }
    reg.ids = next;
  }

  function syncToIds(reg, ids) {
    var keep = Object.create(null);
    var incoming = Array.isArray(ids) ? ids : [];
    var limit = Math.min(incoming.length, MAX_SYNC);
    for (var i = 0; i < limit; i++) keep[String(incoming[i])] = true;
    var removed = [];
    var oldLimit = Math.min(reg.ids.length, MAX_ASSETS);
    for (var j = 0; j < oldLimit; j++) {
      if (!keep[reg.ids[j]]) removed.push(reg.ids[j]);
    }
    if (removed.length) removeMany(reg, removed);
    var added = [];
    for (var k = 0; k < limit; k++) {
      var id = String(incoming[k]);
      if (!reg.byId[id]) added.push(id);
    }
    return { removed: removed, added: added };
  }

  function nextGeneration(state) {
    if (!state) throw new Error("load state is required");
    if (state.abort && typeof state.abort.abort === "function") state.abort.abort();
    state.generation = (state.generation || 0) + 1;
    if (typeof AbortController === "function") {
      state.abort = new AbortController();
    } else {
      state.abort = { aborted: false, signal: { aborted: false }, abort: function () { this.aborted = true; this.signal.aborted = true; } };
    }
    return state.generation;
  }

  function isCurrentGeneration(state, generation) {
    if (!state || state.generation !== generation) return false;
    var signal = state.abort && state.abort.signal;
    return !(signal && signal.aborted);
  }

  function wireVisibilityFor(ids, activeId) {
    var visible = Object.create(null);
    var active = activeId == null ? "" : String(activeId);
    var list = Array.isArray(ids) ? ids : [];
    var limit = Math.min(list.length, MAX_ASSETS);
    for (var i = 0; i < limit; i++) {
      var id = String(list[i]);
      visible[id] = active !== "" && id === active;
    }
    return visible;
  }

  var api = {
    MAX_ASSETS: MAX_ASSETS,
    createRegistry: createRegistry,
    createLoadState: createLoadState,
    countById: countById,
    upsertAsset: upsertAsset,
    moveInPlace: moveInPlace,
    syncToIds: syncToIds,
    nextGeneration: nextGeneration,
    isCurrentGeneration: isCurrentGeneration,
    wireVisibilityFor: wireVisibilityFor,
    sanitizePose: sanitizePose
  };

  if (typeof module !== "undefined" && module.exports) module.exports = api;
  root.StudioAssetRegistry = api;
})(typeof window !== "undefined" ? window : globalThis);
