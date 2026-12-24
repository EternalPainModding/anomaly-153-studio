"""Paket S: Gesamt-QA-Endabnahme (QA-01..QA-18) -- Regressionstests
fuer die beiden kleinen Funde der Endabnahme vom 20.12.2026.

1. QA-05: OGF-Tab oeffnen toastete einen Fehler fuer das Default-Modell
   (AK-74) bei Addon-only-Daten, und die Modell-Liste blieb ohne jede
   Erklaerung leer (B-05-Rest). Jetzt: stiller Default-Load (Inspector
   zeigt den Leerzustand) + ehrlicher Leerzustand in der Liste.
2. QA-06: Spawn & Load Check aus dem Pack-Tab liess dessen Ergebnis-Log
   auf "Ready..." stehen; Ergebnis stand nur in Toast/Konsole. Jetzt
   schreibt der Check seine Zeilen auch ins Pack-Log.

Frontend-Module sind Browser-Skripte ohne Harness; wie in
test_qa_fixes_20261220.py sichern Struktur-Invarianten die Funde ab.
Die Browser-Belege stehen in docs/AUDIT.md (Paket S).
"""
import pathlib
import unittest
from frontend_shell_sources import read_shell_js

from v010_sources import read_v010_alpha_js
ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"


def read_fe(name):
    return (FE / name).read_text(encoding="utf-8")


INDEX = read_shell_js()
INDEX_HTML = read_fe("index.html")
V010 = read_v010_alpha_js()
UI = read_fe("modules/map_viewport_ui.js")


class TestQa05OgfEmptyState(unittest.TestCase):
    def test_tab_open_loads_default_model_silently(self):
        fn = UI[UI.index("export function switchTab(tab)"):]
        fn = fn[: fn.index("window.switchTab = switchTab;")]
        self.assertIn("{ silent: true }", fn)
        # Explizites Laden (Listen-Klick) bleibt laut: loadOgfModel
        # toastet weiterhin, wenn nicht silent.
        self.assertIn("if (!opts || !opts.silent)", INDEX)

    def test_empty_model_list_explains_itself(self):
        fn = INDEX[INDEX.index("async function searchOgfList()"):]
        fn = fn[: fn.index("function reloadCurrentOgf()")]
        self.assertIn("matches.length === 0", fn)
        self.assertIn("No OGF models in the mounted data", fn)
        self.assertIn("No OGF models match", fn)

    def test_empty_state_does_not_block_research_on_tab_reopen(self):
        # Der Leerzustand ist ein Kind von #ogfList; der Tab-Wechsel
        # darf die Suche deshalb nicht als "schon geladen" werten,
        # sonst bliebe die Liste nach Settings-Wechsel leer.
        fn = UI[UI.index("export function switchTab(tab)"):]
        fn = fn[: fn.index("window.switchTab = switchTab;")]
        self.assertIn("querySelector('.list-item')", fn)
        self.assertNotIn("ogfListEl.children.length === 0", fn)


class TestQa06SpawnCheckPackLog(unittest.TestCase):
    def test_spawn_check_writes_pack_result_log(self):
        MOD = read_fe("modules/spawn_load_check.js")
        # Single implementation: factory + singleton + the /api endpoint live
        # in the module, not in the monolith (M2.3 slice 21).
        self.assertIn("export function createStudioSpawnLoadCheck", MOD)
        self.assertIn("window.studioSpawnLoadCheck", MOD)
        self.assertIn("/api/spawn_load_check", MOD)
        self.assertIn('document.getElementById("packResultLog")', MOD)
        # Echte Backend-Felder (rec() in run_spawn_and_load_check).
        self.assertIn("c.code", MOD)
        self.assertIn("c.msg_en", MOD)
        # Toast bleibt bestehen.
        self.assertIn("showStudioToast", MOD)
        self.assertIn(".run()", MOD)
        # The shell loads the module before the monoliths.
        self.assertIn('/modules/spawn_load_check.js', INDEX_HTML)
        # v010 keeps only a thin call-time delegate; the inline fetch/toast
        # body is gone (zero dead inline copy).
        self.assertRegex(
            V010,
            r"window\.runStudioSpawnLoadCheck[\s\S]{0,160}window\.studioSpawnLoadCheck\?\.run\(\)",
        )
        self.assertNotIn("pass_count", V010)
        self.assertNotIn("Spawn & Load Check complete:", V010)
        self.assertNotIn('fetch("/api/spawn_load_check"', V010)


if __name__ == "__main__":
    unittest.main()


class TestPromzoneMo2Zip(unittest.TestCase):
    """Paket S: Promzone-Basis als MO2-Zip verpackbar (deterministisch,
    kein Spieldaten-Versand, blockierter Baum wird nicht verpackt)."""

    def _tree(self, td):
        import sys
        sys.path.insert(0, str(ROOT / "backend"))
        import promzone_base_service as base

        root = pathlib.Path(td) / "export"
        (root / "gamedata/configs/misc/task").mkdir(parents=True)
        (root / "gamedata/configs/misc/task/tm_prom_station.ltx") \
            .write_text("[prom_station_trader_task_1]\n", encoding="cp1251")
        (root / "gamedata/scripts").mkdir(parents=True)
        (root / "gamedata/scripts/mod_prom_station.script") \
            .write_text("-- spawn lua\n", encoding="cp1251")
        return base, root

    def test_zip_layout_meta_and_determinism(self):
        import tempfile
        import zipfile

        with tempfile.TemporaryDirectory() as td:
            base, root = self._tree(td)
            z1 = pathlib.Path(td) / "a" / "prom_station_base.zip"
            z2 = pathlib.Path(td) / "b" / "prom_station_base.zip"
            r1 = base.write_mo2_zip(root, z1)
            r2 = base.write_mo2_zip(root, z2)
            self.assertTrue(r1["ok"], r1)
            self.assertEqual(r1["sha256"], r2["sha256"])
            self.assertEqual(r1["entries"][0], "meta.ini")
            with zipfile.ZipFile(z1) as zf:
                self.assertIsNone(zf.testzip())
                names = zf.namelist()
                self.assertIn(
                    "gamedata/configs/misc/task/tm_prom_station.ltx", names)
                meta = zf.read("meta.ini").decode("utf-8")
            self.assertIn("gameName=stalkeranomaly", meta)
            self.assertIn("installationFile=prom_station_base.zip", meta)

    def test_zip_refuses_game_data_and_missing_tree(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            base, root = self._tree(td)
            (root / "gamedata/meshes").mkdir(parents=True)
            (root / "gamedata/meshes/evil.ogf").write_bytes(b"x")
            res = base.write_mo2_zip(root, pathlib.Path(td) / "x.zip")
            self.assertFalse(res["ok"])
            self.assertIn("evil.ogf", res["error"])
            self.assertFalse((pathlib.Path(td) / "x.zip").exists())
            res = base.write_mo2_zip(pathlib.Path(td) / "nope",
                                     pathlib.Path(td) / "y.zip")
            self.assertFalse(res["ok"])
            self.assertFalse((pathlib.Path(td) / "y.zip").exists())
