#!/usr/bin/env python3
"""Shared hermetic setup for the B3 adversarial edge-case tests.

Redirects every project/settings/global that points into the studio
tree to a temporary directory.  No game files, real projects, exports
or Zona/Anomaly paths are touched.
"""
from __future__ import annotations

import json
import pathlib
import tempfile
import unittest

import project_service
import settings_service
from studio_autosave_testkit import patch_shared_autosave_globals


class IsolatedProjectTestCase(unittest.TestCase):
    """Patch project/settings/autosave globals into a temp root."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = pathlib.Path(self._tmp.name)

        def patch(module, name, value):
            old = getattr(module, name)
            setattr(module, name, value)
            self.addCleanup(setattr, module, name, old)

        self.patch = patch
        patch(project_service, "PROJECTS_DIR", self.root / "projects")
        patch_shared_autosave_globals(patch, self.root)
        patch(settings_service, "SETTINGS_FILE",
              self.root / "config" / "studio_settings.local.json")
        patch(settings_service, "SETTINGS_TEMPLATE_FILE",
              self.root / "config" / "studio_settings.json")
        patch(settings_service, "ADDONS_INPUT_DIR", self.root / "addons_input")
        patch(settings_service, "EXPORTS_DIR", self.root / "exports")
        patch(settings_service, "ensure_dirs", lambda: None)
        patch(settings_service, "auto_detect_paths", lambda: {
            "anomaly_path": "", "mo2_path": "",
            "addons_input_path": "", "mods_output_path": "",
        })
        defaults = dict(settings_service.DEFAULT_SETTINGS)
        defaults["addons_input_path"] = str(self.root / "addons_input")
        defaults["mods_output_path"] = str(self.root / "exports")
        patch(settings_service, "DEFAULT_SETTINGS", defaults)

    def write_settings(self, data):
        settings_service.SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        settings_service.SETTINGS_FILE.write_text(
            json.dumps(data), encoding="utf-8")