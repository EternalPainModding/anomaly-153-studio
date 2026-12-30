"""R1 bug hunt: placement `update` must re-normalize the category against the
effective section instead of leaving it stale.

Bug (proven before the fix): placing a weapon section with an explicit npc
category stores "weapon" (the section prefix dominates).  A follow-up update
that changes only `category` (or only `section`) normalized against an empty
section, so the stored category contradicted the section -- e.g. a wpn_ object
updated to category "item" became ("wpn_ak74", "item"), and an npc object
moved to an af_ section kept "npc".  The category is what promzone/export
classify objects by, so the mismatch silently mis-classifies the object.
"""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from studio_autosave_testkit import patch_shared_autosave_globals  # noqa: E402

import v010_core_service as v010  # noqa: E402


class UpdateCategoryNormalizationTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)

        def patch_mod(mod, name, value):
            old = getattr(mod, name)
            setattr(mod, name, value)
            self.addCleanup(setattr, mod, name, old)

        patch_shared_autosave_globals(
            patch_mod, root, extra_state={"active_level": "promzona"},
        )

    def place(self, section, category):
        res = v010.handle_placement_action({
            "op": "place", "level": "promzona", "section": section,
            "category": category, "x": 0.0, "y": 0.0, "z": 0.0,
        })
        self.assertTrue(res["ok"], res)
        return res["object"]["id"]

    def update(self, oid, **fields):
        body = {"op": "update", "level": "promzona", "id": oid}
        body.update(fields)
        return v010.handle_placement_action(body)

    def category(self, oid):
        obj = next(o for o in v010.CURRENT_STATE["placed_objects"]
                   if o["id"] == oid)
        return obj["section"], obj["category"]

    def test_category_only_update_keeps_section_dominant_category(self):
        # place() stores "weapon" for wpn_ak74 + npc because the section
        # prefix dominates; a category-only update must not downgrade it.
        oid = self.place("wpn_ak74", "npc")
        self.assertEqual(self.category(oid), ("wpn_ak74", "weapon"))
        res = self.update(oid, category="item")
        self.assertTrue(res["ok"], res)
        self.assertEqual(self.category(oid), ("wpn_ak74", "weapon"))

    def test_section_only_update_renormalizes_stale_category(self):
        # An npc in an npc section moved to an artefact section must not
        # keep the npc category; place() would store "artefact".
        oid = self.place("sim_ecolog", "npc")
        self.assertEqual(self.category(oid), ("sim_ecolog", "npc"))
        res = self.update(oid, section="af_medusa")
        self.assertTrue(res["ok"], res)
        self.assertEqual(self.category(oid), ("af_medusa", "artefact"))

    def test_both_fields_update_uses_effective_pair(self):
        oid = self.place("sim_ecolog", "npc")
        res = self.update(oid, section="wpn_m1910", category="mutant")
        self.assertTrue(res["ok"], res)
        # weapon section dominates the explicit mutant category at
        # place() time, so the update must match that behaviour.
        self.assertEqual(self.category(oid), ("wpn_m1910", "weapon"))

    def test_explicit_category_wins_outside_prefix_sections(self):
        # Established semantics: outside wpn_/af_/ammo_/grenade_ the
        # explicit category wins, so a neutral section keeps it.
        oid = self.place("sim_ecolog", "item")
        self.assertEqual(self.category(oid), ("sim_ecolog", "item"))
        res = self.update(oid, section="sim_ecolog", category="mutant")
        self.assertTrue(res["ok"], res)
        self.assertEqual(self.category(oid), ("sim_ecolog", "mutant"))


if __name__ == "__main__":
    unittest.main()
