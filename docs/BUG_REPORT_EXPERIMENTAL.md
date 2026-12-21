# Anomaly Studio — Experimental Branch Bug Report

Branch: `experimental` (EternalPainModding/anomaly-153-studio)  
Review date: 2026-12-21  
Verification: code review plus automated test suite on branch HEAD (this document updated after fixes land on `experimental` via PR).

This report records symptoms, verified root causes on current `experimental` code, and the fixes applied in the `cursor/experimental-bugfixes-7bad` pull request.

---

## 1. Selection Z-fighting / flickering on static level objects

**Symptom:** Selecting a static level mesh makes it flicker (z-fighting).

**Verified root causes**

1. **Coplanar proxy surface (primary):** `selectStaticLevelVisualFromHit()` in `frontend/index.html` built a proxy mesh from the same triangles as the level draw call and added it at the same world pose while the source geometry stayed visible. Cloned materials kept the same `polygonOffset` as the level mesh, so depth separation did not help.

2. **Aggressive dynamic near plane (amplifier):** `animate()` lowered the camera near plane to `0.05` with far `5000`, reducing depth precision when inspecting objects up close.

**Fix (verified)**

- Static level visuals are **inspect-only**: selection shows a wireframe bounding box with `depthTest: false` (no coplanar proxy surface over `cformMeshes[1]`).
- Do not attach `TransformControls` to static level geometry; it is baked `level.geom` and cannot be moved or saved.
- Raise the minimum dynamic near plane from `0.05` to `0.1`.

**Deferred:** `logarithmicDepthBuffer` — not enabled; near/far clamp was sufficient for the reported flicker without a renderer-wide change.

---

## 2. 3D viewer transform / gizmo bugs

### 2.1 Gizmo rollback and lock guard (placed objects)

**Verified:** `syncStudioObjectGizmoLive` updated `placedStudioObjects` on every gizmo `change` event without a drag/lock guard; `commitStudioObjectGizmoTransform` captured `prevTransform` after live sync, so rollback restored the new pose.

**Fix:** `beginStudioObjectGizmoDrag()` captures pre-drag state on `dragging-changed` (drag start), refuses locked/multi selection, and `commitStudioObjectGizmoTransform` rolls back using that snapshot.

### 2.2 Undo/redo disposes spawn OGF models

**Verified:** `spawnSingle3DOgfInMap()` ran `obj.traverse(m => { m.userData = { spawnIndex: index }; })`, overwriting the root `userData` and dropping `visual`, so `refreshSpawn3DOgfSceneAfterHistory()` always treated models as stale.

**Fix:** Merge child `userData` only (`if (m !== obj) m.userData = { ...m.userData, spawnIndex: index }`).

### 2.3 Gizmo re-attach mid-drag when OGF load completes

**Verified:** `transformControl.attach(obj)` ran on late OGF load without checking an active drag.

**Fix:** Defer re-attach via `window._pendingGizmoReattach` while `_transformDragging`; apply on drag end.

### 2.4 Normal alignment (N) lost on save in Move mode

**Verified:** Spawn `change` handler only wrote `sp.rotation` in rotate mode, so normal-align pitch/roll from Move mode was dropped on save.

**Fix:** Always persist `obj.rotation` to `sp.rotation` / `sp.angle` while dragging.

**Placed objects:** Engine placement schema is **yaw-only** (`rot_y`). Surface normal align is skipped for placed objects (`studioObjectId`); document only — no backend field for pitch/roll.

### 2.5 Selection ring and placed-object list stale after drag

**Verified:** Live sync and successful commit did not move `selectionRingMesh` or refresh the placed list.

**Fix:** Update ring in `syncStudioObjectGizmoLive` and call `renderPlaced3DObjectsOnMap()` after a successful commit.

### 2.6 Gizmo `change` without drag; scale axis handling

**Verified:** `change` fired on hover/camera updates and overwrote inspector fields. Placed-object scale read only `scale.x`.

**Fix:** Early-return in `change` when `!_transformDragging`. Uniform scale from averaged axes; for placed objects in scale mode, hide Y/Z gizmo handles; keep spawns on full XYZ scale.

---

## 3. Backend and repository hygiene

| Item | Status |
|------|--------|
| `play_in_engine.py` PortProton `Path.is_dir()` on a string (failing test) | **Fixed** — path built before `.is_dir()` |
| README vs `CHANGELOG` version | **Fixed** — README clarifies latest release `v0.1.1-alpha` vs `experimental` targeting `v0.2.0-alpha` |
| `config/studio_settings.local.json*` | **Verified** — already in `.gitignore`; not tracked |
| Checked-in `fast_cform.dll` / `libfast_cform.so` | **Deferred** — required for offline use and release/test expectations; rebuild documented in `tools/build_fast_cform.py` |
| Z-mirror handedness (`scale.z = -1`) | **Deferred** — display-only flip risks controls, raycasts, and tests; values remain engine-accurate |
| Move tooltip ("LMB across the surface") | **Fixed** — tooltip matches gizmo move |
| Static level visual move/drag UX | **Fixed** — static geometry is view-only (wireframe highlight, read-only inspector); no gizmo, undo, or ground snap |
| DLTX `prom_9` duplicate (New Levels 0.53 + station mod) | **Fixed** — `mod_simulation_prom_station.ltx` uses `![prom_9]`; merc patches use `!` only for sections that already exist in merged `simulation.ltx` / `simulation_objects_props.ltx` (`tests/test_dltx_simulation_override.py`) |

---

## 4. Test verification

Run on branch after fixes:

```bash
python3 -m unittest discover -s tests
node --check syntax on frontend/index.html inline script (via test_audit_frontend / CI patterns)
```

---

## 5. Prioritized checklist (v0.2.0-alpha readiness)

1. [x] Selection flicker — wireframe-only static highlight; no movable proxy; near plane floor 0.1
2. [x] Undo wipes spawn OGFs (2.2)
3. [x] Gizmo rollback + lock guard (2.1)
4. [x] Gizmo re-attach mid-drag (2.3)
5. [x] `change` drag guard + placed scale axes (2.6)
6. [x] Normal-align persistence for spawns (2.4); ring/list refresh (2.5)
7. [x] `play_in_engine.py` test fix; full suite green
8. [x] README version note; config git-ignore verified
9. [x] Tooltip, static-proxy autosave
10. [x] DLTX `![prom_9]` for Promzone station simulation patch (New Levels 0.53)
11. [ ] Remove checked-in native binaries (deferred — breaking for default installs)
12. [ ] Z-mirror display (deferred — user decision)