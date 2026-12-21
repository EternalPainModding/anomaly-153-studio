"""fast_cform.c NULL/NaN guards, compiled and run under ASan/UBSan."""
import pathlib
import shutil
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent


@unittest.skipUnless(shutil.which("gcc") or shutil.which("cc"), "no C compiler")
class TestFastCformGuards(unittest.TestCase):
    def test_null_nan_guards(self):
        cc = shutil.which("gcc") or shutil.which("cc")
        with tempfile.TemporaryDirectory() as td:
            exe = pathlib.Path(td) / "fast_cform_test"
            base = [cc, "-O1", "-Wall",
                    str(ROOT / "backend" / "fast_cform.c"),
                    str(ROOT / "tests" / "fast_cform_test.c"),
                    "-lm", "-o", str(exe)]
            proc = subprocess.run(
                [base[0], "-fsanitize=address,undefined",
                 "-fno-sanitize-recover=all"] + base[1:],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
            if proc.returncode != 0:
                # Sanitizers unavailable (e.g. some Windows toolchains):
                # still compile and run the guard checks plainly.
                proc = subprocess.run(base, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                      timeout=120)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            run = subprocess.run([str(exe)], capture_output=True, text=True, encoding="utf-8", errors="replace",
                                 timeout=60)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertIn("FAST_CFORM_TESTS_PASS", run.stdout)


if __name__ == "__main__":
    unittest.main()
