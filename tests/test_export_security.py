"""Regression tests: export/autosave names must stay inside the studio tree.

Runs the service in a subprocess with ANOMALY_STUDIO_ROOT pointing at a
temp dir, because the service resolves its root at import time.
"""
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


class ExportTraversalTests(unittest.TestCase):
    def test_evil_archive_and_project_names_are_contained(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "studio"
            (root / "config").mkdir(parents=True)
            (root / "projects").mkdir()
            script = textwrap.dedent(
                """
                import json, sys
                sys.path.insert(0, "backend")
                import v010_core_service as v
                v.CURRENT_STATE["quest_edits"] = {
                    "bad]\\n[injected": {"title_text": "x"},
                    "good_quest": {"title_id": 'a"b', "title_text": "<b>hi</b>"},
                }
                # Paket L: a traversal project name sanitises to an
                # unknown project and is refused, not created.
                refused = v.export_project_to_db0({
                    "project": "../../evilproj",
                    "archive_name": "../../evil.db0",
                    "mod_name": "Test Mod",
                })
                # The active project with an evil archive name still
                # exports, contained inside the studio tree.
                res = v.export_project_to_db0({
                    "archive_name": "../../evil.db0",
                    "mod_name": "Test Mod",
                })
                # Autosave with traversal project name
                v.load_autosave_state("../../../evilautosave")
                print(json.dumps({"ok": res["ok"],
                                  "refused_code": refused.get("code"),
                                  "archive": res["archive_name"],
                                  "out": res["output_db0"]}))
                """
            )
            env = dict(os.environ, ANOMALY_STUDIO_ROOT=str(root))
            proc = subprocess.run(
                [sys.executable, "-c", script], cwd=REPO, env=env,
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
            out = json.loads(proc.stdout.strip().splitlines()[-1])
            self.assertTrue(out["ok"])
            self.assertEqual(out["refused_code"], "PROJECT_NOT_FOUND")
            self.assertFalse((root / "projects" / "evilproj").exists())
            self.assertNotIn("/", out["archive"])
            self.assertNotIn("..", out["archive"])
            self.assertTrue(str(Path(out["out"]).resolve()).startswith(str(root.resolve())))
            # Nothing escaped the studio root
            self.assertFalse((Path(tmp) / "evil.db0").exists())
            self.assertFalse((Path(tmp) / "evilproj").exists())
            self.assertFalse((Path(tmp) / "evilautosave").exists())
            # Generated XML escapes attribute quotes; LTX has no injected section
            xmls = list(root.rglob("st_*.xml"))
            self.assertTrue(xmls)
            xml_text = xmls[0].read_bytes().decode("cp1251")
            self.assertIn("&quot;", xml_text)
            self.assertNotIn('id="a"b"', xml_text)
            ltxs = list(root.rglob("tm_*.ltx"))
            self.assertTrue(ltxs)
            ltx_text = ltxs[0].read_bytes().decode("cp1251")
            self.assertNotIn("[injected]", ltx_text)
            self.assertIn("[good_quest]", ltx_text)


if __name__ == "__main__":
    unittest.main()
