"""Slice 1: placed Studio objects place-then-move and gizmo commit wiring."""
import pathlib
import unittest
from frontend_shell_sources import read_shell_js
from v010_sources import read_v010_alpha_js

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"


def read(name):
    return (FE / name).read_text(encoding="utf-8")


class TestPlacedObjectSlice1Wiring(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = read_shell_js()
        cls.v010 = read_v010_alpha_js()

    def test_read_transform_helper_and_force_sync(self):
        gizmo = read("modules/placement_gizmo.js")
        self.assertIn("function readStudioObjectTransformFromGroup", gizmo)
        self.assertIn("window.readStudioObjectTransformFromGroup", gizmo)
        self.assertIn("opts && opts.force", gizmo)
        self.assertIn("window.readStudioObjectTransformFromGroup(threeGroup, obj)", gizmo)

    def test_commit_avoids_full_rebuild_on_success(self):
        gizmo = read("modules/placement_gizmo.js")
        start = gizmo.index("async function commitStudioObjectGizmoTransform")
        end = gizmo.index("\nexport {", start)
        commit = gizmo[start:end]
        self.assertIn("refreshPlacedObjectUiAfterTransform", commit)
        success = commit.split("res && res.ok && res.changed")[1].split("} else if")[0]
        self.assertNotIn("renderPlaced3DObjectsOnMap()", success)

    def test_place_then_move_unless_shift_rapid_place(self):
        self.assertIn("stayInPlaceMode", read("modules/placement_crud.js"))
        # stayInPlaceMode: e.shiftKey lives in the interaction module.
        self.assertIn('stayInPlaceMode: e.shiftKey',
                      read("modules/map_viewport_interaction.js"))
        self.assertIn("attachTransformControlToPlacedObject", read("modules/placement_gizmo.js"))

    def test_placed_gizmo_commit_before_drag_flag_cleared(self):
        block = self.index[self.index.index("dragging-changed"):]
        block = block[: block.index("transformControl.addEventListener('change'")]
        self.assertIn("commitStudioObjectGizmoTransform(dragObj)", block)
        commit_pos = block.index("commitStudioObjectGizmoTransform(dragObj)")
        false_pos = block.index("window._transformDragging = false", commit_pos)
        self.assertGreater(false_pos, commit_pos)


if __name__ == "__main__":
    unittest.main()
