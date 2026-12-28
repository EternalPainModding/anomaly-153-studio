#!/usr/bin/env python3
"""R1 refactor guard: quest_item_cloner_service.py is a thin delegating facade.

The 852-line monolith was split into focused store/templates/validation/
ltx/bundle modules.  This test locks the public surface (historical names
importable from the facade), proves the facade owns no implementation, and
proves facade outputs equal their owning modules.
"""
from __future__ import annotations

import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

import quest_item_bundle as bundle  # noqa: E402
import quest_item_cloner_service as facade  # noqa: E402
import quest_item_ltx as ltx  # noqa: E402
import quest_item_store as store  # noqa: E402
import quest_item_templates as templates  # noqa: E402
import quest_item_validation as validation  # noqa: E402
import project_scope  # noqa: E402


class TestQuestItemClonerSplitFacade(unittest.TestCase):
    def test_historical_names_are_owned_by_focused_modules(self):
        pairs = [
            (facade.ROOT, store.ROOT),
            (facade.UNPACKED_DIR, store.UNPACKED_DIR),
            (facade.UNPACKED_MESHES_DIR, store.UNPACKED_MESHES_DIR),
            (facade.INDEX_DIR, store.INDEX_DIR),
            (facade.TOOLS_RE_INDEX_DIR, store.TOOLS_RE_INDEX_DIR),
            (facade.MAIN_RE_INDEX_DIR, store.MAIN_RE_INDEX_DIR),
            (facade.CUSTOM_QUEST_ITEMS_PATH, store.CUSTOM_QUEST_ITEMS_PATH),
            (facade.MIRROR_QUEST_ITEMS_PATH, store.MIRROR_QUEST_ITEMS_PATH),
            (facade._ITEMS_LOCK, store._ITEMS_LOCK),
            (facade._load_stored_items_status, store._load_stored_items_status),
            (facade._load_stored_items, store._load_stored_items),
            (facade._save_stored_items, store._save_stored_items),
            (facade.list_custom_quest_items, store.list_custom_quest_items),
            (facade.delete_custom_quest_item, store.delete_custom_quest_item),
            (facade.VANILLA_QUEST_ITEM_TEMPLATES,
             templates.VANILLA_QUEST_ITEM_TEMPLATES),
            (facade.get_vanilla_quest_item_templates,
             templates.get_vanilla_quest_item_templates),
            (facade._PayloadError, validation._PayloadError),
            (facade._sanitize_section_id, validation._sanitize_section_id),
            (facade._pick_field, validation._pick_field),
            (facade._coerce_text, validation._coerce_text),
            (facade._coerce_bool, validation._coerce_bool),
            (facade._coerce_float, validation._coerce_float),
            (facade._coerce_int, validation._coerce_int),
            (facade._render_item_ltx_block, ltx._render_item_ltx_block),
            (facade._render_item_dltx_block, ltx._render_item_dltx_block),
            (facade._render_item_string_xml, ltx._render_item_string_xml),
            (facade.clone_quest_item_to_ltx, ltx.clone_quest_item_to_ltx),
            (facade.bundle_quest_items_into_gamedata,
             bundle.bundle_quest_items_into_gamedata),
            (facade.project_scope, project_scope),
        ]
        for got, expected in pairs:
            self.assertIs(got, expected)

    def test_facade_is_a_pure_re_export_shell(self):
        src = (BACKEND / "quest_item_cloner_service.py").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"^def ", src, re.M),
                        "facade must not define functions")
        self.assertIsNone(re.search(r"^class ", src, re.M),
                        "facade must not define classes")
        self.assertLess(len(src.splitlines()), 250)
        # The data table and logic must live in the owning modules.
        self.assertNotIn("VANILLA_QUEST_ITEM_TEMPLATES = [", src)
        self.assertNotIn("def clone_quest_item_to_ltx", src)
        self.assertNotIn("def bundle_quest_items_into_gamedata", src)
        # New modules stay within the ~450-line new-file cap.
        for name in (
            "quest_item_store.py",
            "quest_item_templates.py",
            "quest_item_validation.py",
            "quest_item_ltx.py",
            "quest_item_bundle.py",
        ):
            self.assertLessEqual(
                len((BACKEND / name).read_text(encoding="utf-8").splitlines()),
                450, name)

    def test_facade_delegates_clone_bundle_list_delete(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            index = root / "index"
            index.mkdir()
            meshes = index / "meshes"
            (root / "projects/default/gamedata").mkdir(parents=True)
            mesh = meshes / "dynamics/equipments/quest/safe_container.ogf"
            mesh.parent.mkdir(parents=True, exist_ok=True)
            mesh.write_bytes(b"OGF" + b"x" * 64)
            payload = {
                "section_id": "split_item",
                "template_id": "safe_container",
                "name_en": "Split Item",
                "cost": 77,
                "gamedata_dir": str(root / "projects/default/gamedata"),
            }
            with mock.patch.multiple(
                store,
                ROOT=root,
                UNPACKED_MESHES_DIR=meshes,
                CUSTOM_QUEST_ITEMS_PATH=index / "custom_quest_items.json",
                MIRROR_QUEST_ITEMS_PATH=index / "mirror.json",
                TOOLS_RE_INDEX_DIR=index,
                MAIN_RE_INDEX_DIR=index,
                INDEX_DIR=index,
            ), mock.patch.object(project_scope, "active_project_id",
                                return_value="default"):
                via_facade = facade.clone_quest_item_to_ltx(dict(payload))
                self.assertTrue(via_facade["ok"], via_facade)
                self.assertFalse(via_facade["replaced"])
                ltx_out = root / "projects/default/gamedata/configs/items/items/items_studio_custom.ltx"
                self.assertTrue(ltx_out.is_file())
                self.assertIn("[split_item]", ltx_out.read_text(encoding="cp1251"))

                listed_facade = facade.list_custom_quest_items()
                listed_owner = store.list_custom_quest_items()
                self.assertEqual(listed_facade["count"], listed_owner["count"])
                self.assertEqual(listed_facade["items"], listed_owner["items"])

                # Re-run the owning function from a clean store: the facade
                # must be a pure delegate with identical output.
                store._save_stored_items([])
                via_owner = ltx.clone_quest_item_to_ltx(dict(payload))
                facade_item = dict(via_facade["item"])
                owner_item = dict(via_owner["item"])
                facade_item.pop("created_at", None)
                owner_item.pop("created_at", None)
                self.assertEqual(facade_item, owner_item)
                self.assertEqual(via_facade["ltx_block"], via_owner["ltx_block"])
                self.assertEqual(via_facade["dltx_block"], via_owner["dltx_block"])
                self.assertEqual(via_facade["string_xml_en"], via_owner["string_xml_en"])
                self.assertEqual(via_facade["string_xml_ru"], via_owner["string_xml_ru"])

                deleted = facade.delete_custom_quest_item("split_item")
                self.assertTrue(deleted["deleted"])
                self.assertEqual(facade.list_custom_quest_items()["count"], 0)

    def test_renderers_and_templates_match_owners(self):
        item = {
            "section_id": "Rendered", "parent_section": "tch_quest",
            "visual": "dynamics\\equipments\\quest\\safe_container.ogf",
            "kind": "i_quest", "story_id": "rendered", "quest_item": True,
            "can_trade": False, "weight": 1.5, "cost": 42,
            "inv_grid_width": 2, "inv_grid_height": 2, "inv_grid_x": 0,
            "inv_grid_y": 0, "inv_name": "st_rendered_name",
            "inv_name_short": "Short", "description": "st_rendered_descr",
            "name_en": "Rendered", "name_de": "Rendered DE",
            "name_ru": "Rendered RU", "descr_en": "Desc", "descr_de": "Desc DE",
            "descr_ru": "Desc RU",
        }
        self.assertEqual(facade._render_item_ltx_block(item),
                         ltx._render_item_ltx_block(item))
        self.assertEqual(facade._render_item_dltx_block(item),
                         ltx._render_item_dltx_block(item))
        self.assertEqual(facade._render_item_string_xml(item, "eng"),
                         ltx._render_item_string_xml(item, "eng"))
        self.assertEqual(
            facade.get_vanilla_quest_item_templates()["count"],
            len(templates.VANILLA_QUEST_ITEM_TEMPLATES))


if __name__ == "__main__":
    unittest.main()