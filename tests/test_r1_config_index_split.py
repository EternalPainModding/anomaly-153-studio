"""R1 split guard: config_index_service.py is a thin facade.

The 744-line monolith is split into:
  * config_index_builder.py  - caps, regexes, _clean_id, _IndexBuilder
  * config_index_texts.py    - build_index_from_texts / index_summary
  * config_index_mount.py    - cache, VFS/loose collection, config_index

These tests pin the shape (facade has no implementation, new modules are
within the 450-line cap, one owner per group) and the wiring (facade
re-exports the owning objects by identity, not copies).
"""
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import config_index_builder as builder  # noqa: E402
import config_index_mount as mount  # noqa: E402
import config_index_service as facade  # noqa: E402
import config_index_texts as texts  # noqa: E402

FACADE = ROOT / "backend" / "config_index_service.py"
BUILDER = ROOT / "backend" / "config_index_builder.py"
TEXTS = ROOT / "backend" / "config_index_texts.py"
MOUNT = ROOT / "backend" / "config_index_mount.py"

NEW_FILE_CAP = 450


def _lines(path):
    return len(path.read_text(encoding="utf-8").splitlines())


class TestConfigIndexSplitShape(unittest.TestCase):
    def test_facade_is_thin_pure_reexport_shell(self):
        source = FACADE.read_text(encoding="utf-8")
        self.assertLess(_lines(FACADE), 450)
        # No implementation definitions: only imports/re-exports and the
        # cache-registry wiring.
        self.assertNotIn("def ", source)
        self.assertNotIn("class ", source)
        # The moved implementation must not be copied into the facade.
        for token in (
            "def parse_ltx",
            "def _scan_info_and_tasks",
            "def parse_xml",
            "def classify",
            "def build_index_from_texts",
            "def index_summary",
            "def config_index",
            "def _collect_loose",
            "def _collect_vfs",
            "def _vfs_entries_snapshot",
            "MAX_ID_CHARS =",
        ):
            self.assertNotIn(token, source)

    def test_new_modules_exist_and_are_within_cap(self):
        for path in (BUILDER, TEXTS, MOUNT):
            self.assertTrue(path.is_file(), path)
            self.assertLessEqual(_lines(path), NEW_FILE_CAP, path)
        self.assertGreater(_lines(BUILDER), 150)
        self.assertGreater(_lines(TEXTS), 80)
        self.assertGreater(_lines(MOUNT), 150)

    def test_facade_reexports_owning_objects_by_identity(self):
        self.assertIs(facade.build_index_from_texts,
                      texts.build_index_from_texts)
        self.assertIs(facade.index_summary, texts.index_summary)
        self.assertIs(facade.config_index, mount.config_index)
        self.assertIs(facade.clear_cache, mount.clear_cache)
        self.assertIs(facade._CACHE, mount._CACHE)
        self.assertIs(facade._CACHE_LOCK, mount._CACHE_LOCK)
        self.assertIs(facade._BUILD_LOCK, mount._BUILD_LOCK)
        self.assertIs(facade._IndexBuilder, builder._IndexBuilder)
        self.assertIs(facade._clean_id, builder._clean_id)
        self.assertIs(facade.MAX_ID_CHARS, builder.MAX_ID_CHARS)
        self.assertIs(facade._active_project_dir,
                      mount._active_project_dir)
        self.assertIs(facade._collect_vfs, mount._collect_vfs)

    def test_single_owner_for_every_moved_group(self):
        builder_src = BUILDER.read_text(encoding="utf-8")
        texts_src = TEXTS.read_text(encoding="utf-8")
        mount_src = MOUNT.read_text(encoding="utf-8")
        # Parser/classifier group lives only in the builder.
        for token in ("def parse_ltx", "def parse_xml", "def classify",
                      "def _scan_info_and_tasks", "_SECTION_RE =",
                      "_ID_RE =", "def _clean_id"):
            self.assertIn(token, builder_src)
            self.assertNotIn(token, texts_src)
            self.assertNotIn(token, mount_src)
        # Text-corpus build/completeness group lives only in the texts
        # module (the builder must not build the public result).
        for token in ("def build_index_from_texts", "def index_summary",
                      "refs_complete_kinds"):
            self.assertIn(token, texts_src)
            self.assertNotIn(token, builder_src)
            self.assertNotIn(token, mount_src)
        # Mounted collection/cache group lives only in the mount module.
        for token in ("def config_index", "def _collect_loose",
                      "def _collect_vfs", "def _vfs_entries_snapshot",
                      "_CACHE:", "_BUILD_LOCK ="):
            self.assertIn(token, mount_src)
            self.assertNotIn(token, builder_src)
            self.assertNotIn(token, texts_src)

    def test_facade_behaviour_matches_owners_on_a_corpus(self):
        corpus = {
            "system.ltx": "[system]\nx = 1\n",
            "game.ltx": "[game]\ny = 2\n",
            "items/items.ltx": (
                "[medkit]:tch_quest\nkind = i_medkit\ninv_name = medkit\n"),
            "gameplay/dialogs.xml": (
                '<game_dialogs><dialog id="d1">'
                "<give_info>done1</give_info></dialog></game_dialogs>"),
            "misc/mod_simulation_addon.ltx": "[smart1]\nsquad_a = 1\n",
        }
        via_facade = facade.build_index_from_texts(corpus)
        via_texts = texts.build_index_from_texts(corpus)
        self.assertEqual(via_facade, via_texts)
        self.assertEqual(facade.index_summary(via_facade),
                         texts.index_summary(via_texts))
        self.assertIn("medkit", via_facade["known_refs"]["item"])
        self.assertIn("d1", via_facade["known_refs"]["dialog"])
        self.assertIn("squad_a", via_facade["simulation_squad_refs"])
        self.assertIn("system", via_facade["known_refs"]["section"])


if __name__ == "__main__":
    unittest.main()