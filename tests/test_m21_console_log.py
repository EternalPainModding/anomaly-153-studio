"""Unit tests for backend/console_log.py (M2.1 slice 2: log ring buffer + make_error_response).

Tests the extracted module directly, and verifies that all names remain on
the v010_core_service namespace and are patchable via
mock.patch.object(v010, "NAME") (used by tests/test_qa_fixes_20261220.py).
"""
import pathlib
import sys
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import console_log as cl  # noqa: E402
import v010_core_service as v010  # noqa: E402


class TestConsoleLogModule(unittest.TestCase):
    """Direct tests of the extracted console_log module (own globals)."""

    def setUp(self):
        cl.CONSOLE_LOGS.clear()
        cl._LOG_SEQ = 0

    def test_append_log_fields_and_sequencing(self):
        entry = cl.append_log("INFO", "hello", "привет", category="system", details={"k": 1})
        self.assertEqual(entry["id"], 1)
        self.assertEqual(entry["level"], "INFO")
        self.assertEqual(entry["category"], "system")
        self.assertEqual(entry["msg_en"], "hello")
        self.assertEqual(entry["msg_ru"], "привет")
        self.assertEqual(entry["details"], {"k": 1})
        self.assertRegex(entry["ts"], r"^\d{2}:\d{2}:\d{2}\.\d{3}$")
        entry2 = cl.append_log("WARN", "world", "мир")
        self.assertEqual(entry2["id"], 2)

    def test_append_log_defaults_msg_ru_to_msg_en(self):
        entry = cl.append_log("ERROR", "boom")
        self.assertEqual(entry["msg_ru"], "boom")

    def test_get_logs_since_id(self):
        cl.append_log("INFO", "a")
        cl.append_log("WARN", "b")
        cl.append_log("ERROR", "c")
        res = cl.get_logs(since_id=1)
        self.assertEqual([e["id"] for e in res["logs"]], [2, 3])
        self.assertEqual(res["latest_id"], 3)
        self.assertEqual(res["total_buffered"], 3)

    def test_get_logs_level_filter(self):
        cl.append_log("INFO", "info1")
        cl.append_log("ERROR", "err1")
        cl.append_log("ERROR", "err2")
        res = cl.get_logs(level_filter="ERROR")
        self.assertEqual(len(res["logs"]), 2)
        self.assertTrue(all(e["level"] == "ERROR" for e in res["logs"]))

    def test_get_logs_spawn_check_category(self):
        cl.append_log("INFO", "sc", category="spawn_check")
        cl.append_log("INFO", "regular")
        res = cl.get_logs(level_filter="SPAWN_CHECK")
        self.assertEqual(len(res["logs"]), 1)
        self.assertEqual(res["logs"][0]["category"], "spawn_check")

    def test_clear_logs_resets_and_logs_info(self):
        cl.append_log("INFO", "before")
        res = cl.clear_logs()
        self.assertTrue(res["ok"])
        # clear_logs clears then appends an INFO entry, so logs holds it.
        self.assertEqual(len(res["logs"]), 1)
        self.assertEqual(res["logs"][0]["msg_en"], "Console log cleared.")
        self.assertEqual(res["latest_id"], 2)  # before(1) + cleared(2)
        self.assertEqual(len(cl.CONSOLE_LOGS), 1)
        self.assertEqual(cl.CONSOLE_LOGS[0]["level"], "INFO")

    def test_ring_buffer_truncates_at_500(self):
        for i in range(510):
            cl.append_log("INFO", f"msg {i}")
        self.assertEqual(len(cl.CONSOLE_LOGS), 500)
        self.assertEqual(cl.CONSOLE_LOGS[0]["id"], 11)
        self.assertEqual(cl.CONSOLE_LOGS[-1]["id"], 510)

    def test_make_error_response_structure(self):
        res = cl.make_error_response(
            "TEST_CODE", "en msg", "ru msg",
            hint_en="hint en", hint_ru="подсказка",
        )
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "TEST_CODE")
        self.assertEqual(res["error"], "en msg")
        self.assertEqual(res["message_en"], "en msg")
        self.assertEqual(res["message_ru"], "ru msg")
        self.assertEqual(res["hint_en"], "hint en")
        self.assertEqual(res["hint_ru"], "подсказка")
        self.assertEqual(len(cl.CONSOLE_LOGS), 1)
        self.assertEqual(cl.CONSOLE_LOGS[0]["level"], "ERROR")
        self.assertIn("[TEST_CODE] en msg", cl.CONSOLE_LOGS[0]["msg_en"])

    def test_make_error_response_with_exception(self):
        try:
            raise ValueError("bad")
        except ValueError as exc:
            res = cl.make_error_response("X", "m", "м", exc=exc)
        self.assertIn("ValueError: bad", res["error"])
        self.assertEqual(cl.CONSOLE_LOGS[0]["category"], "error")


class TestConsoleLogOnV010Namespace(unittest.TestCase):
    """All console_log names must remain on v010 and behave patchably."""

    def setUp(self):
        v010.CONSOLE_LOGS.clear()
        v010._LOG_SEQ = 0

    def test_names_present_on_v010(self):
        for name in ("CONSOLE_LOGS", "_LOG_SEQ", "_LOG_LOCK", "append_log",
                     "get_logs", "clear_logs", "make_error_response"):
            self.assertTrue(hasattr(v010, name), name)

    def test_v010_append_log_writes_to_v010_console_logs(self):
        entry = v010.append_log("INFO", "via v010", "через v010")
        self.assertEqual(entry["id"], 1)
        self.assertEqual(v010.CONSOLE_LOGS[0]["msg_en"], "via v010")
        self.assertEqual(v010.CONSOLE_LOGS[0]["msg_ru"], "через v010")

    def test_v010_make_error_response_writes_error_log(self):
        res = v010.make_error_response("C", "e", "э")
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "C")
        self.assertEqual(len(v010.CONSOLE_LOGS), 1)
        self.assertEqual(v010.CONSOLE_LOGS[0]["level"], "ERROR")

    def test_patchable_via_mock_patch_object(self):
        # Mirrors tests/test_qa_fixes_20261220.py usage: rebind v010's
        # CONSOLE_LOGS/_LOG_SEQ and confirm append_log uses the patched state.
        with mock.patch.object(v010, "CONSOLE_LOGS", []), \
                mock.patch.object(v010, "_LOG_SEQ", 0):
            v010.append_log("INFO", "patched", "запатчено")
            self.assertEqual(len(v010.CONSOLE_LOGS), 1)
            self.assertEqual(v010.CONSOLE_LOGS[0]["msg_en"], "patched")
            self.assertEqual(v010.CONSOLE_LOGS[0]["id"], 1)


if __name__ == "__main__":
    unittest.main()
