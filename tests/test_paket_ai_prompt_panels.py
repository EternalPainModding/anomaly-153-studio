from pro_tabs_sources import read_pro_tabs_js
"""Paket AI: last window.prompt flows become panels/fields.

Prioritisation (docs/AUDIT.md Paket AI): release blockers still
need Nils' machine; hierarchy/global stores/dialog depth are
concept or need base configs.  The largest solvable remainder
was the pair Paket AH explicitly left open -- the camera
bookmark prompt and the mod-archive prompt (hardcoded
version/author, no filename preview, double-click raced two
exports onto one file, network failure was an unhandled
rejection).  Bookmarks also could never be deleted and a
localStorage failure threw after the in-memory push.

The pure validation cores live in frontend/modules/input_validation.js
(M2.3 strangler slice 3) and are executed under Node from there, and
cross-checked against the backend sanitizers they claim to mirror.
"""
import json
import pathlib
import re
import subprocess
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
sys.path.insert(0, str(ROOT / "backend"))

from path_security import sanitize_component  # noqa: E402


def read(name):
    return (FE / name).read_text(encoding="utf-8")

MODULE = FE / "modules" / "input_validation.js"
# Destructured from the extracted module (M2.3 slice 3); the pure
# validation cores no longer live inline in studio_pro_tabs.js.
MODULE_EXPORTS = (
    "CAM_BOOKMARK_MAX, CAM_BOOKMARK_NAME_MAX, "
    "cameraBookmarkSanitizeList, cameraBookmarkValidateName, "
    "modArchiveSanitizeName, modArchiveSanitizeVersion, "
    "modArchiveValidateInput")


def run_node(body):
    code = (
        f"const m = require({json.dumps(str(MODULE))});\n"
        f"const {{ {MODULE_EXPORTS} }} = m;\n"
        + body
    )
    proc = subprocess.run(
        ["node", "-e", code], capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=30)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return proc.stdout


class TestNoPromptsLeft(unittest.TestCase):
    def test_no_window_prompt_anywhere_in_frontend(self):
        for path in sorted(FE.glob("*.js")) + [FE / "index.html"]:
            text = path.read_text(encoding="utf-8")
            # Comments may name the old flow; calls may not exist.
            self.assertIsNone(
                re.search(r"(?<![\w.])prompt\s*\(", text), path.name)
            self.assertIsNone(
                re.search(r"window\.prompt\(", text), path.name)


class TestModArchiveCore(unittest.TestCase):
    def validate(self, name, version, author):
        out = run_node(
            "console.log(JSON.stringify(modArchiveValidateInput("
            f"{json.dumps(name)}, {json.dumps(version)}, "
            f"{json.dumps(author)})));")
        return json.loads(out)

    def test_preview_filename_matches_backend_sanitizing(self):
        cases = [
            ("Anomaly_153_Custom_Quest_Mod", "1.0.0"),
            ("My Mod! (v2)", "2.0 beta"),
            ("  spaced  name  ", " 1.2.3 "),
            ("a/b\\c:d", "../1.0"),
            ("!!!", "///"),
            ("-keep-dashes_and_underscores-", ".1.0."),
        ]
        for name, version in cases:
            v = self.validate(name, version, "EternalPain")
            self.assertTrue(v["ok"], (name, version, v))
            # Backend: quest_logic_service.build_moddb_addon_zip
            backend_name = name.strip()
            safe = re.sub(r"[^A-Za-z0-9_\-]+", "_",
                          backend_name).strip("_") \
                or "Anomaly_Studio_Addon"
            backend_version = sanitize_component(
                version.strip() or "1.0.0", fallback="1.0.0")
            self.assertEqual(
                v["zipFilename"],
                f"{safe}_v{backend_version}.zip", (name, version))

    def test_sanitized_flag_announces_rewrite(self):
        self.assertFalse(self.validate(
            "Clean_Name", "1.0.0", "A")["sanitized"])
        self.assertTrue(self.validate(
            "My Mod!", "1.0.0", "A")["sanitized"])
        self.assertTrue(self.validate(
            "Clean_Name", "1.0 beta", "A")["sanitized"])

    def test_empty_and_overlong_refused(self):
        for name, version, author in [
                ("", "1.0.0", "A"), ("   ", "1.0.0", "A"),
                ("x" * 129, "1.0.0", "A"),
                ("Ok", "1.0.0", "a" * 4097)]:
            v = self.validate(name, version, author)
            self.assertFalse(v["ok"], (name, v))
            self.assertIn("Nothing was exported", v["error"])

    def test_empty_version_and_author_are_announced_defaults(self):
        v = self.validate("My_Mod", "", "")
        self.assertTrue(v["ok"], v)
        self.assertEqual(v["version"], "1.0.0")
        self.assertTrue(v["authorDefaulted"])


class TestCameraBookmarkCore(unittest.TestCase):
    def test_validate_name(self):
        out = run_node("""
const existing = ["View 1", "Bahnhof"];
const results = [
  cameraBookmarkValidateName("  Neue   Ansicht ", existing),
  cameraBookmarkValidateName("", existing),
  cameraBookmarkValidateName("   ", existing),
  cameraBookmarkValidateName("bahnhof", existing),
  cameraBookmarkValidateName("x".repeat(81), existing),
  cameraBookmarkValidateName("Ok",
    Array.from({length: CAM_BOOKMARK_MAX}, (_, i) => "V" + i)),
];
console.log(JSON.stringify(results));
""")
        ok, empty, blank, dup, long, full = json.loads(out)
        self.assertEqual(ok, {"ok": True, "name": "Neue Ansicht"})
        for refused in (empty, blank, dup, long, full):
            self.assertFalse(refused["ok"], refused)
        self.assertIn("already exists", dup["error"])
        self.assertIn("Nothing was overwritten", dup["error"])

    def test_sanitize_list_drops_junk_dupes_and_caps(self):
        out = run_node("""
const good = (name) => ({name, pos: [1, 2, 3], target: [0, 0, 0]});
const many = Array.from({length: 150}, (_, i) => good("V" + i));
const list = cameraBookmarkSanitizeList([
  good("  Bahnhof  "), good("bahnhof"), good(""),
  {name: "NoPos", pos: [1, 2], target: [0, 0, 0]},
  {name: "NaN", pos: [1, NaN, 3], target: [0, 0, 0]},
  {name: 42, pos: [1, 2, 3], target: [0, 0, 0]},
  null, "junk",
  good("x".repeat(81)),
  ...many,
]);
console.log(JSON.stringify({
  first: list[0], count: list.length,
  names: list.slice(0, 3).map((b) => b.name),
  notArray: cameraBookmarkSanitizeList({}),
}));
""")
        data = json.loads(out)
        self.assertEqual(data["first"]["name"], "Bahnhof")
        self.assertEqual(data["names"], ["Bahnhof", "V0", "V1"])
        self.assertEqual(data["count"], 100)
        self.assertEqual(data["notArray"], [])


class TestWiring(unittest.TestCase):
    def test_mod_panel_wiring(self):
        module = read("modules/mod_archive_panel.js")
        evt = read("modules/quest_graph_events.js")
        # The panel DOM, validation-wired preview, export fetch,
        # button disable/enable and status handling now live in the
        # extracted module (frontend/modules/mod_archive_panel.js).
        # Enable is re-derived from validation via refreshPreview()
        # (not a bare "= false") so the button cannot be left disabled
        # after a failed export; behavioural enable/disable itself is
        # asserted by the m23 node test.
        for needle in (
                'panel.id = "modArchivePanel"',
                'id="inpModArchiveName"',
                'id="inpModArchiveVersion"',
                'id="inpModArchiveAuthor"',
                'id="lblModArchivePreview"',
                'id="lblModArchiveStatus"',
                "if (els.exportBtn) els.exportBtn.disabled = true;",
                "if (els.exportBtn) els.exportBtn.disabled = !v.ok;",
                "refreshPreview();",
                "out.warnings",
                "Mod archive export failed",
                "Nothing was downloaded."):
            self.assertTrue(needle in module, needle)
        # The call-time delegates / call sites live in the events module
        # (the monolith only delegates to them); the opener + singleton
        # live in mod_archive_panel.js.
        self.assertIn("openModArchivePanel();", evt)
        self.assertIn("window.studioModArchivePanel", module)
        self.assertIn("window.openSingleQuestExportPanel", module)
        # Raw fetch + .json().catch() fallback lives in the events module.
        self.assertIn("res.json().catch(() => ({}))", evt)

    def test_single_quest_export_fails_honestly(self):
        # Paket AI find: ok:false returned silently, network/JSON
        # errors threw unhandled -- a failed export looked like a
        # successful one that had not downloaded yet. The failure
        # handling now lives in frontend/modules/mod_archive_panel.js.
        module = read("modules/mod_archive_panel.js")
        for needle in ("Mod archive export failed", "Nothing was downloaded."):
            self.assertTrue(needle in module, needle)

    def test_bookmark_wiring(self):
        # The camera-bookmark DOM, ruler wiring and CRUD now live
        # entirely in frontend/modules/pro_toolbar.js (M2.3 slice 14),
        # which delegates measurement to ruler_tool.js and bookmark
        # state/CRUD/persistence to camera_bookmarks.js. The monolith
        # keeps only a thin call-time delegate.
        pro = read_pro_tabs_js()
        module = read("modules/pro_toolbar.js")
        cb = read("modules/camera_bookmarks.js")
        for needle in (
                'BOOKMARK_NAME_INPUT_ID = "inpCamBookmarkName"',
                'BTN_DELETE_ID = "btnDeleteCamBookmark"',
                "camBookmarks.save(",
                "camBookmarks.deleteSelected()",
                "camBookmarks.applySelected()",
                "handleCanvasClick(ev)",
                "Ruler: ",
                "Camera bookmarks...",
                "Save view",
                "Delete view",
                "Click point 2..."):
            self.assertTrue(needle in module, needle)
        # The monolith builds the module instance at call time and
        # mounts it; no inline toolbar DOM or ruler/bookmark logic remains.
        self.assertIn("window.createStudioPro3DToolbar({", pro)
        self.assertIn("getCamera: get3DCamera,", pro)
        self.assertIn("getScene: get3DScene,", pro)
        self.assertIn("getControls: get3DControls,", pro)
        self.assertIn("window.studioPro3DToolbar?.inject()", pro)
        self.assertNotIn("window.createStudioRulerTool", pro)
        self.assertNotIn("window.createStudioCameraBookmarks", pro)
        self.assertNotIn("window.studioRulerTool = rulerTool", pro)
        self.assertNotIn("window.studioCameraBookmarks = camBookmarks", pro)
        self.assertNotIn("wrap.innerHTML = `", pro)
        # The old inline wrappers and unguarded localStorage write are gone.
        self.assertNotIn("function loadCameraBookmarks()", pro)
        self.assertNotIn("function persistCameraBookmarks()", pro)
        self.assertNotIn("cameraBookmarkLoad(localStorage)", pro)
        self.assertNotIn("cameraBookmarkSave(localStorage, cameraBookmarks)", pro)
        self.assertNotIn(
            'localStorage.setItem("anomaly_cam_bookmarks_v1", '
            "JSON.stringify(cameraBookmarks));\n"
            "      refreshBookmarkDropdown();",
            pro)
        # Bookmark CRUD, the storage key and the honest session-only
        # toast strings now live in the extracted camera_bookmarks module.
        for needle in (
                "export function createStudioCameraBookmarks",
                "anomaly_cam_bookmarks_v1",
                "cameraBookmarkValidateName(",
                "kept for this session only",
                "may reappear after a reload",
                "function save(nameRaw) {",
                "function deleteSelected() {",
                "function applySelected() {",
                "function refreshDropdown() {"):
            self.assertTrue(needle in cb, needle)
        self.assertIn("window.createStudioCameraBookmarks = createStudioCameraBookmarks;", cb)

    def test_panel_buttons_exist(self):
        # Handbook removed 2026-12-21; pin the real buttons instead.
        pro = read_pro_tabs_js()
        self.assertIn("Export All Custom (.zip)", pro)
        module = read("modules/pro_toolbar.js")
        for needle in ('saveBtn.textContent = "Save view"', 'deleteBtn.textContent = "Delete view"'):
            self.assertTrue(needle in module, needle)


if __name__ == "__main__":
    unittest.main()
