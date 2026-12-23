#!/usr/bin/env python3
"""
backend/export_service.py — Facade over export_quest_gate and export_db0 (M2.1 split).

Existing imports and v010 shims keep working; patchable names live on this module.
"""
from __future__ import annotations

from autosave_service import CURRENT_STATE, EXPORTS_DIR, PROJECTS_DIR, _STATE_LOCK
from console_log import append_log  # noqa: F401
from path_security import validate_write_target  # noqa: F401
from spawn_check_service import run_spawn_and_load_check  # noqa: F401

from export_quest_gate import _validate_quest_edits_for_export
from export_db0 import export_project_to_db0
