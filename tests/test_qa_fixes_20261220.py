"""Regressionstests fuer den QA-Bericht vom 20.12.2026 (Paket A).

Frontend-Module sind Browser-Skripte ohne Harness; wie in
test_audit_frontend.py sichern Struktur-Invarianten die verifizierten
Befunde ab. Backend-Verhalten wird echt getestet.
"""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
BE = ROOT / "backend"


def read_fe(name):
    return (FE / name).read_text(encoding="utf-8")


def read_be(name):
    return (BE / name).read_text(encoding="utf-8")


INDEX = read_fe("index.html")
V010 = read_fe("studio_v010_alpha.js")
PRO = read_fe("studio_pro_tabs.js")
SEG = read_fe("studio_segment_nav.js")
CSS = read_fe("studio_responsive.css")


class TestB08DefaultPlacement(unittest.TestCase):
    def test_topbar_default_is_inspector_preset_not_clone(self):
        sel = INDEX[INDEX.index('id="placePresetSelect"'):]
        sel = sel[: sel.index("</select>")]
        first_option = re.search(r"<option[^>]*>", sel).group(0)
        self.assertIn('value=""', first_option)
        self.assertIn("selected", first_option)
        self.assertIn('value="clone"', sel)  # Clone bleibt waehlbar

    def test_clone_only_when_explicitly_chosen(self):
        fn = V010[V010.index("function getActivePlacementSpec"):]
        fn = fn[: fn.index("async function ensureGhostMeshLoaded")]
        self.assertIn('topKey === "clone"', fn)
        # Fallback ist das rechte Inspector-Preset (Quest Box Default).
        self.assertIn("selPlacePreset", fn)
        self.assertIn("quest_case_01", fn)

    def test_clone_unavailable_message_is_actionable(self):
        self.assertIn("nothing selected to clone — select", V010)
        self.assertIn("pick a preset", V010)


class TestB09B10ImmediateUiSync(unittest.TestCase):
    def test_place_is_optimistic_with_rollback(self):
        fn = V010[V010.index("window.placeStudio3DObject = async"):]
        fn = fn[: fn.index("window.moveSelectedStudio3DObject = async")]
        # Optimistischer Eintrag + Sync VOR dem Fetch, Rollback danach.
        self.assertLess(fn.index("pendingObj"), fn.index('fetch("/api/placement/action"'))
        self.assertIn("syncPlacedObjectUI(pendingObj)", fn)
        self.assertIn("o.id !== pendingObj.id", fn)

    def test_move_and_rotate_sync_before_fetch_and_roll_back(self):
        for name, nxt in (
            ("window.moveSelectedStudio3DObject = async", "window.rotateSelectedStudio3DObject = async"),
            ("window.rotateSelectedStudio3DObject = async", "window.deleteSelectedStudio3DObject = async"),
        ):
            fn = V010[V010.index(name):]
            fn = fn[: fn.index(nxt)]
            self.assertLess(
                fn.index("syncPlacedObjectUI(obj)"),
                fn.index('fetch("/api/placement/action"'),
                name,
            )
            self.assertIn("Object.assign(obj, prev)", fn, name)

    def test_response_object_upserted_despite_level_filter(self):
        self.assertIn("function mergePlacedObjects", V010)
        self.assertGreaterEqual(V010.count("mergePlacedObjects(res.objects, res.object)"), 3)

    def test_undo_redo_syncs_inspector_and_clears_stale_selection(self):
        fn = V010[V010.index("async function backendHistorySteps"):]
        fn = fn[: fn.index("window.recordPlacedObjectHistory")]
        self.assertIn("syncInspectorToStudioObject(sel)", fn)
        self.assertIn("window.selectedStudioObjectId = null", fn)


if __name__ == "__main__":
    unittest.main()
