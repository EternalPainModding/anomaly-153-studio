"""Regression tests for M1.4 — 3D Viewport & Transform Gizmo Bugfixes
(BUG_REPORT_EXPERIMENTAL.md §1–§2).

The 3D viewport and transform-gizmo code lives in browser-dependent
frontend modules (window / document / THREE / DOM) and cannot be executed
under Node. These tests lock in the verified bugfixes as structural
invariants: if a later change removes or weakens a fix, the test
asserting it fails.

Covered:
  §1   Selection Z-fighting / flickering on static level objects
  §2.1 Gizmo rollback + lock guard for placed objects
  §2.2 Undo/redo must not dispose spawn OGF models
  §2.3 Defer gizmo re-attach while a drag is active
  §2.4 Preserve normal alignment (N) / rotation on Move save
  §2.5 Keep selection ring + placed-object list synced after drag
  §2.6 Guard gizmo change against non-drag events; average scale axes
"""

import pathlib
import unittest
from frontend_shell_sources import read_shell_js

from v010_sources import read_v010_alpha_js
ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"


def read(name):
    return (FE / name).read_text(encoding="utf-8")


def section(src, start_marker, end_marker):
    """Return the source slice from start_marker up to (exclusive) end_marker."""
    i = src.index(start_marker)
    j = src.index(end_marker, i)
    return src[i:j]


class TestM14ViewportGizmoBugfixes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = read_shell_js()
        cls.state = read("modules/map_viewport_state.js")
        cls.v010 = read_v010_alpha_js()
        cls.gzmo = read("modules/placement_gizmo.js")
        cls.static_visual = read("modules/static_level_visual.js")

    # ---- §1: Selection Z-fighting / flickering on static level objects ----

    def test_static_level_selection_is_wireframe_with_depth_test_false(self):
        # selectStaticLevelVisualFromHit() must build a wireframe bounding
        # box with depthTest: false (no coplanar proxy surface over
        # cformMeshes[1] that z-fights with the level draw call).
        # The wireframe bounding box (depthTest: false) lives in the extracted
        # static_level_visual module; assert the invariant pieces are present.
        self.assertIn("color: 0x7d8a5f", self.static_visual)
        self.assertIn("wireframe: true", self.static_visual)
        self.assertIn("depthTest: false", self.static_visual)
        self.assertIn("opacity: 0.9", self.static_visual)
        self.assertIn("boxWire.renderOrder = 995;", self.static_visual)
        sel = section(self.static_visual, "function selectStaticLevelVisualFromHit",
                      "  return true;")
        self.assertIn("proxyGroup.add(boxWire);", sel)
        self.assertIn("scene.add(proxyGroup);", sel)

    def test_static_level_selection_detaches_gizmo_read_only_inspector(self):
        # Static geometry is inspect-only: the gizmo is detached and the
        # inspector transform fields are read-only.
        sel = section(self.static_visual, "function selectStaticLevelVisualFromHit",
                      "  return true;")
        self.assertIn("getTransformControl()", sel)
        self.assertIn("if (tc) tc.detach();", sel)
        self.assertIn("applyInspectorTransformFieldsReadOnly(true);", sel)
        self.assertIn("STATIC_LEVEL_GEOM_READ_ONLY_NOTICE", sel)

    def test_dynamic_near_plane_floor_is_zero_point_one(self):
        # animate() must not drop the camera near plane to 0.05 (depth
        # precision loss amplifies z-fighting on close inspection); floor
        # is 0.1.
        self.assertIn(
            "const wantNear = Math.min(1.0, Math.max(0.1, orbitDist / 200));",
            self.index)

    # ---- §2.1: Gizmo rollback + lock guard for placed objects ----

    def test_begin_gizmo_drag_captures_pre_drag_state_and_guards(self):
        # beginStudioObjectGizmoDrag() captures pre-drag state on drag
        # start and refuses locked / multi selection.
        drag = section(self.gzmo, "async function beginStudioObjectGizmoDrag",
                       "window.syncStudioObjectGizmoLive")
        self.assertIn("if (!window.guardSingleUnlockedSelection(\"Transform\")) {", drag)
        self.assertIn("window._studioGizmoDragPrev = {", drag)
        self.assertIn("x: obj.x, y: obj.y, z: obj.z, rot_y: obj.rot_y, "
                      "scale: obj.scale,", drag)

    def test_commit_gizmo_rolls_back_using_drag_start_snapshot(self):
        # commitStudioObjectGizmoTransform() rolls back to the drag-start
        # snapshot (not the post-live-sync pose) when the backend rejects
        # the transform, then clears the snapshot.
        commit = section(self.gzmo, "async function commitStudioObjectGizmoTransform",
                         "window._studioGizmoDragPrev = null;")
        self.assertIn("const prevTransform = window._studioGizmoDragPrev || {", commit)
        self.assertIn('op: "update"', commit)
        self.assertIn("Object.assign(obj, prevTransform);", commit)
        self.assertIn("applyStudioObjectDataToGroup(obj, threeGroup);", commit)

    # ---- §2.2: Undo/redo must not dispose spawn OGF models ----

    def test_spawn_ogf_userdata_merge_preserves_visual(self):
        # spawnSingle3DOgfInMap() must merge child userData only and keep
        # the root userData (esp. `visual`) so
        # refreshSpawn3DOgfSceneAfterHistory() does not treat re-loaded
        # models as stale and dispose them.
        spawn = section(read("modules/map_viewport_render.js"),
                        "async function spawnSingle3DOgfInMap",
                        "async function loadSpawn3DModelsBatch")
        self.assertIn(
            "obj.userData = { ...obj.userData, spawnIndex: index, visual: sp.visual };",
            spawn)
        self.assertIn(
            "obj.traverse(m => {\n    if (m !== obj) m.userData = { ...m.userData, "
            "spawnIndex: index };", spawn)

    # ---- §2.3: Defer gizmo re-attach while a drag is active ----

    def test_ogf_load_defers_gizmo_reattach_while_dragging(self):
        # Late OGF load must not re-attach the gizmo mid-drag; it defers
        # via window._pendingGizmoReattach and applies it on drag end.
        spawn = section(read("modules/map_viewport_render.js"),
                        "async function spawnSingle3DOgfInMap",
                        "async function loadSpawn3DModelsBatch")
        self.assertIn("if (window._transformDragging) {", spawn)
        self.assertIn("window._pendingGizmoReattach = obj;", spawn)
        drag = section(self.index,
                       "transformControl.addEventListener('dragging-changed',",
                       "transformControl.addEventListener('change',")
        self.assertIn("window._pendingGizmoReattach && transformControl && "
                      "window.editorMode !== 'place'", drag)
        self.assertIn("transformControl.attach(pending);", drag)

    # ---- §2.4: Preserve normal alignment (N) / rotation on Move save ----

    def test_change_handler_always_persists_full_spawn_rotation(self):
        # The spawn change handler must persist obj.rotation to
        # sp.rotation / sp.angle on every change while dragging, so
        # normal-align pitch/roll from Move mode is not dropped on save.
        change = section(self.index,
                         "transformControl.addEventListener('change',",
                         "mapScene.add(transformControl);")
        self.assertIn("sp.rotation = sp.angle = [", change)
        self.assertIn("Number(obj.rotation.x.toFixed(3))", change)
        self.assertIn("Number(obj.rotation.y.toFixed(3))", change)
        self.assertIn("Number(obj.rotation.z.toFixed(3))", change)

    # ---- §2.5: Selection ring + placed-object list synced after drag ----

    def test_sync_gizmo_live_moves_selection_ring(self):
        # syncStudioObjectGizmoLive() updates the selection ring position
        # during live drag so the ring follows the object.
        sync = section(self.gzmo, "async function syncStudioObjectGizmoLive",
                       "window.commitStudioObjectGizmoTransform")
        self.assertIn("ring.position.set(obj.x, obj.y + 0.12, obj.z);", sync)
        self.assertIn("ring.visible = true;", sync)

    def test_commit_refreshes_placed_object_list_and_ring(self):
        # A successful gizmo commit re-renders the placed-object list and
        # refreshes the ring via refreshPlacedObjectUiAfterTransform.
        commit = section(self.gzmo, "async function commitStudioObjectGizmoTransform",
                         "window._studioGizmoDragPrev = null;")
        self.assertIn("refreshPlacedObjectUiAfterTransform(obj, { reattachGizmo: true });", commit)
        refresh = section(self.gzmo, "function refreshPlacedObjectUiAfterTransform",
                          "function attachTransformControlToPlacedObject")
        self.assertIn("syncInspectorToStudioObject(obj);", refresh)
        self.assertIn("refreshPlacedEntityListDropdown();", refresh)
        self.assertIn("ring.position.set(obj.x, obj.y + 0.12, obj.z);", refresh)

    # ---- §2.6: Guard change against non-drag events; average scale axes ----

    def test_change_early_returns_when_not_dragging(self):
        # The gizmo change handler must early-return when not dragging so
        # hover / camera updates do not overwrite inspector fields.
        self.assertIn("if (!window._transformDragging) return;", self.index)

    def test_read_transform_averages_all_scale_axes(self):
        # readStudioObjectTransformFromGroup() must compute uniform scale
        # from all three axes (not just scale.x) so non-uniform placed
        # object scales collapse to an honest average.
        fn = section(self.gzmo, "function readStudioObjectTransformFromGroup",
                     "function refreshPlacedObjectUiAfterTransform")
        self.assertIn("const sx = threeGroup.scale.x || 1.0;", fn)
        self.assertIn("const sy = threeGroup.scale.y || 1.0;", fn)
        self.assertIn("const sz = threeGroup.scale.z || 1.0;", fn)
        self.assertIn("const uniform = Number((((sx + sy + sz) / 3) || 1.0).toFixed(2));", fn)
        self.assertIn("obj.scale = uniform;", fn)


if __name__ == "__main__":
    unittest.main()
