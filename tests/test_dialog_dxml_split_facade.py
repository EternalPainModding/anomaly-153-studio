"""Regression guards for the dialog-DXML monolith split (R1).

The facade must remain a live thin shell: historical names stay importable,
the public builder delegates to the owning service, and facade/service output
is identical for the same payload.
"""
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import dialog_dxml_linker_service as linker  # noqa: E402
import dialog_dxml_service as service  # noqa: E402
import dialog_dxml_verify as verify_mod  # noqa: E402


def _payload(root_dir: str):
    return {
        "root_dir": root_dir,
        "level_name": "l01_escape",
        "npc_character_id": "esc_2_12_stalker_wolf",
        "mod_slug": "split_facade",
        "write_files": False,
        "strings": {"st_shared": {"eng": "Shared", "rus": "Общий"}},
        "dialogs": [{
            "id": "dlg_split_start",
            "has_info": ["started"],
            "phrases": [
                {"id": "0", "text_en": "Hello <friend>", "text_ru": "Привет",
                 "next": ["1"]},
                {"id": "1", "text_en": "Bye", "give_info": ["done"]},
            ],
        }],
    }


class TestDialogSplitFacade(unittest.TestCase):
    def test_historical_names_stay_importable(self):
        for name in (
            "LEVEL_TO_SHORT_MAP",
            "LEVEL_SHORT_FALLBACKS",
            "_IDENTIFIER_RX",
            "_SLUG_CLEAN_RX",
            "_LEVEL_PREFIX_RX",
            "_STRING_ID_MAX",
            "_xml_escape",
            "_xml_attr_escape",
            "_nonempty_text",
            "_valid_string_id",
            "_as_str_list",
            "sanitize_mod_slug",
            "resolve_level_short",
            "_looks_like_string_id",
            "_load_base_string_table_lookup",
            "_normalize_phrases",
            "_render_dialog_block_xml",
            "_render_fragment_dialogs_xml",
            "_patch_level_dialogs_xml",
            "_render_string_table_xml",
            "_render_dxml_npc_linker_script",
            "verify_dialog_bundle",
            "DEFAULT_ROOT",
            "build_safe_dialog_bundle",
        ):
            self.assertTrue(hasattr(linker, name), name)

    def test_facade_delegates_to_service_with_facade_verifier(self):
        with tempfile.TemporaryDirectory() as td:
            payload = _payload(td)
            real = service.build_safe_dialog_bundle
            seen = {}

            def spy(payload_arg, verifier=None):
                seen["payload"] = payload_arg
                seen["verifier"] = verifier
                return real(payload_arg, verifier)

            with mock.patch.object(service, "build_safe_dialog_bundle", side_effect=spy):
                res = linker.build_safe_dialog_bundle(payload)
            self.assertEqual(seen["payload"], payload)
            self.assertIs(seen["verifier"], linker.verify_dialog_bundle)
            self.assertTrue(res["ok"], res["verification"])

    def test_facade_and_service_outputs_identical(self):
        with tempfile.TemporaryDirectory() as td:
            payload = _payload(td)
            via_facade = linker.build_safe_dialog_bundle(payload)
            via_service = service.build_safe_dialog_bundle(
                payload, verify_mod.verify_dialog_bundle)
            self.assertEqual(via_facade, via_service)


if __name__ == "__main__":
    unittest.main()