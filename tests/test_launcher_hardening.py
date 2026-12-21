import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class LauncherHardeningTests(unittest.TestCase):
    def test_shell_launcher_never_kills_foreign_port_process(self):
        text = (ROOT / "launch_anomaly_studio.sh").read_text(encoding="utf-8")
        self.assertNotIn("fuser -k", text)
        self.assertIn("already in use", text)
        self.assertIn("did not become ready", text)

    def test_linux_launcher_propagates_child_exit_and_avoids_system(self):
        text = (ROOT / "tools/native_launcher_linux64.c").read_text(encoding="utf-8")
        self.assertNotIn("system(", text)
        self.assertIn("WEXITSTATUS", text)
        self.assertIn("128 + sig", text)

    def test_windows_launcher_reports_startup_failure(self):
        text = (ROOT / "tools/native_launcher_win64.c").read_text(encoding="utf-8")
        self.assertIn("MessageBoxA", text)
        self.assertIn("STILL_ACTIVE", text)

    def test_batch_launcher_checks_exe_exists(self):
        data = (ROOT / "launch_anomaly_studio.bat").read_bytes()
        self.assertIn(b"if not exist", data)
        self.assertIn(b"\r\n", data)


if __name__ == "__main__":
    unittest.main()
