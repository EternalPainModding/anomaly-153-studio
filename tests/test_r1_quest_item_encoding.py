#!/usr/bin/env python3
"""R1 bug hunt: generated quest-item text must not be silently mangled.

Bug: both the clone-time gamedata bundle and the export bundle wrote
generated LTX/DLTX/string-table XML with cp1251 + errors="replace".  A
character the legacy encoding cannot represent (emoji, CJK, ...) became
"?" while the operation still reported success / empty errors -- the
shipped mod carried a corrupted string id/name and the caller could not
tell.  The /api/save_ltx endpoint was fixed for this class earlier, but
the generated quest-item bundle/export paths still replaced.

These tests fail before the fix (ok=True / errors=[] with "?" in the
output) and pass after: the bundle/export refuses with a typed error and
does not write a generated text file containing the substitution.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

import export_bundle_builder as bundle_builder  # noqa: E402
import project_scope  # noqa: E402
import quest_item_cloner_service as cloner  # noqa: E402
import quest_item_store as store  # noqa: E402

EMOJI = "\U0001F600"


class QuestItemCloneEncodingTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.index = self.root / "index"
        self.index.mkdir()
        self.gamedata = self.root / "projects" / "alpha" / "gamedata"
        self.gamedata.mkdir(parents=True)
        self.meshes = self.root / ".studio_cache" / "vfs_mount" / "meshes"
        self.mesh = (self.meshes / "dynamics" / "equipments" / "quest"
                     / "safe_container.ogf")
        self.mesh.parent.mkdir(parents=True)
        self.mesh.write_bytes(b"OGF" + b"x" * 64)
        patches = [
            mock.patch.object(store, "ROOT", self.root),
            mock.patch.object(store, "UNPACKED_MESHES_DIR", self.meshes),
            mock.patch.object(store, "CUSTOM_QUEST_ITEMS_PATH",
                              self.index / "custom_quest_items.json"),
            mock.patch.object(store, "MIRROR_QUEST_ITEMS_PATH",
                              self.index / "mirror.json"),
            mock.patch.object(store, "TOOLS_RE_INDEX_DIR", self.index),
            mock.patch.object(store, "MAIN_RE_INDEX_DIR", self.index),
            mock.patch.object(store, "INDEX_DIR", self.index),
            mock.patch.object(project_scope, "active_project_id",
                              return_value="alpha"),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def _clone(self, **extra):
        payload = {
            "section_id": "enc_item",
            "template_id": "safe_container",
            "name_en": "Encoded Item",
            "gamedata_dir": str(self.gamedata),
        }
        payload.update(extra)
        return cloner.clone_quest_item_to_ltx(payload)

    def ltx_path(self):
        return (self.gamedata / "configs" / "items" / "items"
                / "items_studio_custom.ltx")

    def dltx_path(self):
        return (self.gamedata / "configs"
                / "mod_system_studio_quest_items.ltx")

    def test_clone_refuses_non_cp1251_string_id_without_writing_ltx(self):
        res = self._clone(inv_name=f"st_emoji_{EMOJI}_name")
        self.assertFalse(res.get("ok"), res)
        bundle = res.get("bundle") or {}
        self.assertFalse(bundle.get("ok"), bundle)
        self.assertEqual(bundle.get("code"),
                         "BUNDLE_ENCODING_NOT_REPRESENTABLE", bundle)
        self.assertIn("cp1251", str(res.get("error") or "").lower())
        # The generated LTX/DLTX must not be written with a "?" substitution.
        for path in (self.ltx_path(), self.dltx_path()):
            self.assertFalse(
                path.exists(),
                f"{path} was written despite the encoding error")
            if path.exists():
                self.assertNotIn("?", path.read_text("cp1251", errors="replace"))


class ExportBundleEncodingTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.index = self.root / "index"
        self.index.mkdir()
        self.gd = self.root / "gamedata"
        self.gd.mkdir()
        self.mesh = (self.root / ".studio_cache" / "vfs_mount" / "meshes"
                     / "dynamics" / "equipments" / "quest"
                     / "safe_container.ogf")
        self.mesh.parent.mkdir(parents=True)
        self.mesh.write_bytes(b"OGF" + b"x" * 64)
        self.item = {
            "_project": "alpha",
            "section_id": "exp_item",
            "template_id": "safe_container",
            "parent_section": "tch_quest",
            "kind": "i_quest",
            "visual": "dynamics/equipments/quest/safe_container.ogf",
            "mesh_rel_posix": "dynamics/equipments/quest/safe_container.ogf",
            "story_id": "exp_item",
            "quest_item": True,
            "can_trade": False,
            "weight": 1.0,
            "cost": 0,
            "inv_grid_width": 1,
            "inv_grid_height": 1,
            "inv_grid_x": 0,
            "inv_grid_y": 0,
            "inv_name": "st_exp_item_name",
            "inv_name_short": "st_exp_item_short",
            "description": "st_exp_item_descr",
            "name_en": f"Export Item {EMOJI}",
            "name_de": "Export Item",
            "name_ru": "Export Item",
            "descr_en": f"Desc {EMOJI}",
            "descr_de": "Desc",
            "descr_ru": "Desc",
        }
        (self.index / "custom_quest_items.json").write_text(
            json.dumps({"items": [self.item]}), encoding="utf-8")
        patches = [mock.patch.object(project_scope, "active_project_id",
                                    return_value="alpha")]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def test_export_does_not_silently_substitute_non_cp1251_text(self):
        res = bundle_builder.bundle_into_gamedata(self.root, "alpha", self.gd)
        codes = {e.get("code") for e in res.get("errors", [])}
        self.assertIn("EXPORT_ENCODING_NOT_REPRESENTABLE", codes, res)
        for rel in (
                "configs/items/items/items_studio_custom.ltx",
                "configs/mod_system_studio_quest_items.ltx",
                "configs/text/eng/st_studio_quest_items.xml",
                "configs/text/rus/st_studio_quest_items.xml",
        ):
            path = self.gd / rel
            if path.exists():
                text = path.read_text("cp1251", errors="replace")
                self.assertNotIn("?", text,
                                 f"{rel} was written with '?' substitution")


if __name__ == "__main__":
    unittest.main()