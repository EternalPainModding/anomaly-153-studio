#!/usr/bin/env python3
"""Adversarial tests for backend/ltx_syntax.py.

The LTX text-syntax checker is pure and must flag every defect that
would make the X-Ray engine abort or silently drop a section:

* a section header declared twice,
* an unclosed ``[`` header (silently dropped by the parser),
* an empty section name (``[]``),
* NUL/control characters that are not valid in a line-based LTX file.

Regression focus: ``str.splitlines()`` splits on vertical tab (U+000B),
form feed (U+000C), file/group/record separators (U+001C-U+001E) in
addition to CR/LF.  The control-character checker must scan the *whole*
text and report those characters, otherwise a crafted LTX smuggles them
past validation as "clean".
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import ltx_syntax


def codes(conflicts):
    return [c["code"] for c in conflicts]


def line_of(conflicts, code, needle=None):
    for c in conflicts:
        if c["code"] == code and (needle is None or needle in c["message"]):
            return c["line_no"]
    return None


class ControlCharacterTests(unittest.TestCase):
    def test_vertical_tab_in_value_is_flagged(self):
        text = "[stalker]\r\nkey = value\x0bwith vt\r\nnext = 1\r\n"
        conflicts = ltx_syntax.syntax_conflicts(text, [])
        self.assertIn("DLTX_CONTROL_CHAR", codes(conflicts))
        self.assertEqual(line_of(conflicts, "DLTX_CONTROL_CHAR", "U+000B"), 2)

    def test_form_feed_in_value_is_flagged(self):
        text = "[stalker]\r\nkey = value\x0cwith ff\r\nnext = 1\r\n"
        conflicts = ltx_syntax.syntax_conflicts(text, [])
        self.assertIn("DLTX_CONTROL_CHAR", codes(conflicts))
        self.assertEqual(line_of(conflicts, "DLTX_CONTROL_CHAR", "U+000C"), 2)

    def test_file_group_record_separators_are_flagged(self):
        # U+001C/U+001D/U+001E are inside the documented C0 range and
        # must be reported even though splitlines() treats them as
        # line boundaries.
        text = "a = 1\x1cb = 2\x1dc = 3\x1ed = 4\r\n"
        conflicts = ltx_syntax.syntax_conflicts(text, [])
        for code_name in ("U+001C", "U+001D", "U+001E"):
            self.assertIn(
                "DLTX_CONTROL_CHAR",
                [c["code"] for c in conflicts if code_name in c["message"]],
                msg=f"{code_name} was not reported",
            )

    def test_control_char_after_valid_header_is_not_a_malformed_header(self):
        # A form feed is NOT a line break for LTX; the header on the same
        # logical line must not be reported as unclosed.
        text = "[stalker]\x0ckey = 1\r\n"
        conflicts = ltx_syntax.syntax_conflicts(text, [])
        self.assertNotIn("DLTX_MALFORMED_SECTION_HEADER", codes(conflicts))
        self.assertIn("DLTX_CONTROL_CHAR", codes(conflicts))

    def test_normal_crlf_file_is_clean(self):
        text = "[stalker]\r\nkey = value\r\n[other]\r\nx = 1\r\n"
        self.assertEqual(ltx_syntax.syntax_conflicts(text, []), [])

    def test_normal_lf_file_is_clean(self):
        text = "[stalker]\nkey = value\n[other]\nx = 1\n"
        self.assertEqual(ltx_syntax.syntax_conflicts(text, []), [])

    def test_nul_is_still_flagged(self):
        text = "key = a\x00b\r\n"
        conflicts = ltx_syntax.syntax_conflicts(text, [])
        self.assertEqual(line_of(conflicts, "DLTX_CONTROL_CHAR", "U+0000"), 1)

    def test_nel_is_flagged(self):
        # U+0085 NEL is one of the characters str.splitlines() treats as a
        # line break.  LTX is CR/LF-based, so it must not be able to hide a
        # section header or value from the scanner.
        text = "[stalker]\x85key = 1\r\n"
        conflicts = ltx_syntax.syntax_conflicts(text, [])
        self.assertIn("DLTX_CONTROL_CHAR", codes(conflicts))
        self.assertEqual(line_of(conflicts, "DLTX_CONTROL_CHAR", "U+0085"), 1)

    def test_c1_controls_are_flagged(self):
        text = "[stalker]\r\nkey = a\x80b\x9fc\r\n"
        conflicts = ltx_syntax.syntax_conflicts(text, [])
        for code_name in ("U+0080", "U+009F"):
            self.assertIn(
                "DLTX_CONTROL_CHAR",
                [c["code"] for c in conflicts if code_name in c["message"]],
                msg=f"{code_name} was not reported",
            )

    def test_unicode_line_separators_are_not_silently_accepted(self):
        for char, name in (("\u2028", "U+2028"), ("\u2029", "U+2029")):
            with self.subTest(char=name):
                text = f"[stalker]{char}key = 1\r\n"
                conflicts = ltx_syntax.syntax_conflicts(text, [])
                self.assertIn("DLTX_CONTROL_CHAR", codes(conflicts))
                self.assertEqual(
                    line_of(conflicts, "DLTX_CONTROL_CHAR", name), 1)


class HeaderAndSectionTests(unittest.TestCase):
    def test_unclosed_header_is_flagged(self):
        text = "[stalker\nkey = 1\r\n"
        conflicts = ltx_syntax.syntax_conflicts(text, [])
        self.assertEqual(
            line_of(conflicts, "DLTX_MALFORMED_SECTION_HEADER"), 1)

    def test_empty_header_is_flagged(self):
        text = "[]\r\nkey = 1\r\n"
        conflicts = ltx_syntax.syntax_conflicts(text, [])
        self.assertEqual(
            line_of(conflicts, "DLTX_EMPTY_SECTION_NAME"), 1)

    def test_duplicate_section_is_flagged(self):
        sections = [
            {"section": "stalker", "line_no": 1, "is_override": False},
            {"section": "stalker", "line_no": 4, "is_override": False},
        ]
        conflicts = ltx_syntax.syntax_conflicts("[stalker]\nx=1\n[stalker]\ny=2\n",
                                               sections)
        dup = [c for c in conflicts
               if c["code"] == "DLTX_DUPLICATE_SECTION_IN_FILE"]
        self.assertEqual(len(dup), 1)
        self.assertEqual(dup[0]["line_no"], 4)

    def test_duplicate_override_and_plain_are_flagged(self):
        sections = [
            {"section": "stalker", "line_no": 1, "is_override": False},
            {"section": "stalker", "line_no": 5, "is_override": True},
        ]
        conflicts = ltx_syntax.syntax_conflicts("", sections)
        self.assertTrue(any(
            c["code"] == "DLTX_DUPLICATE_SECTION_IN_FILE" for c in conflicts))

    def test_bom_is_stripped_before_header_scan(self):
        text = "\ufeff[stalker]\r\nkey = 1\r\n"
        self.assertEqual(ltx_syntax.syntax_conflicts(text, []), [])


if __name__ == "__main__":
    unittest.main()