"""Regression tests: generated Lua must not be breakable by placed-object data."""
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


class LuaInjectionTests(unittest.TestCase):
    def test_malicious_names_stay_inside_string_literals(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "studio"
            (root / "config").mkdir(parents=True)
            (root / "projects").mkdir()
            script = textwrap.dedent(
                """
                import json, sys
                sys.path.insert(0, "backend")
                import project_service, v010_core_service
                v010_core_service.CURRENT_STATE["project"] = "default"
                v010_core_service.CURRENT_STATE["placed_objects"] = [{
                    "id": 'x"}; os.execute("id"); --',
                    "name": "evil\\nname",
                    "section": "stalker",
                    "level": "l01_escape",
                    "x": "not-a-number", "y": 1, "z": 2,
                    "story_id": 'a" .. evil() .. "',
                }]
                res = project_service.generate_lua_spawn_script("default", write_to_disk=False)
                print(json.dumps({"lua": res["lua_code"]}))
                """
            )
            env = dict(os.environ, ANOMALY_STUDIO_ROOT=str(root))
            proc = subprocess.run(
                [sys.executable, "-c", script], cwd=REPO, env=env,
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
            lua = json.loads(proc.stdout.strip().splitlines()[-1])["lua"]
            # The payload must appear only escaped inside a string literal,
            # never as a bare statement.  Since Paket C the spawn id is
            # the (stable) story_id when present, so the malicious
            # story_id is the payload that must stay escaped in both
            # the id and story_id fields; the placement UUID payload
            # no longer reaches the script at all.
            self.assertIn('id = "a\\" .. evil() .. \\""', lua)
            self.assertIn('story_id = "a\\" .. evil() .. \\""', lua)
            self.assertNotIn("os.execute", lua)
            for line in lua.splitlines():
                self.assertFalse(line.strip().startswith("os.execute"), line)
            self.assertIn("x = 0.0", lua)  # non-numeric coordinate coerced


if __name__ == "__main__":
    unittest.main()
