#!/usr/bin/env python3
"""
backend/export_db0.py — Pack and deploy project .db0 archives.

Thin shell (R1 monolith split): the request is validated by
export_db0_preflight, the export is built and gated in
export_db0_staging, and the pack/commit/deploy lives in
export_db0_commit.  Historical helper names are re-exported so callers and
tests keep working against this module.
"""
from __future__ import annotations

import logging
import tempfile
from pathlib import Path
from typing import Any, Dict, Optional

import export_access as exa
import settings_service
from atomic_io import atomic_copy_file, atomic_write_bytes, backup_existing_file
# atomic_copy_file is handed to commit so tests patching it still win;
# atomic_write_bytes/backup_existing_file are re-exported for the historical
# module namespace (commit imports its own bindings).
from export_db0_commit import commit_and_deploy
from export_db0_context import ExportContext
from export_db0_preflight import build_request
from export_db0_staging import build_staging
from export_db0_string_table import (
    _EMPTY_TEXT_RE,
    _nonempty_xml_string_text,
    append_string_table_xml_lines,
    is_exportable_string_id,
    quest_string_table_entries,
    string_table_xml_has_empty_text_nodes,
)

logger = logging.getLogger(__name__)


def export_project_to_db0(
    payload: Dict[str, Any],
    state: Optional[Dict[str, Any]] = None,
    projects_dir: Optional[Path] = None,
    exports_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Compiles active project quests, string tables, and placed 3D objects into
    `projects/<project>/gamedata/` and packs a valid Anomaly 1.5.3 `.db0`
    archive:
    - Always writes `exports/<archive_name>.db0`
    - Optionally deploys directly to `<anomaly_path>/mods/<archive_name>.db0` or
      `<mo2_path>/mods/<mod_name>/db/<archive_name>.db0`
    - Verifies the packed `.db0` by reading back its TOC via `db0_vfs.read_db0_toc`!

    `state`, `projects_dir` and `exports_dir` default to autosave_service's
    module bindings but may be overridden (the v010 backward-compat shim
    injects v010's own bindings so tests patching `v010.<name>` keep working).
    """
    if state is None:
        state = exa.CURRENT_STATE
    if projects_dir is None:
        projects_dir = exa.PROJECTS_DIR
    if exports_dir is None:
        exports_dir = exa.EXPORTS_DIR

    st = settings_service.load_settings()
    ctx, error = build_request(
        payload, state, Path(projects_dir), Path(exports_dir), st)
    if error is not None:
        return error

    # The staging tree must survive until commit/deploy, so the
    # orchestrator owns its lifetime and always cleans it up.
    stage_tmp = tempfile.TemporaryDirectory(prefix="anomaly_export_stage_")
    try:
        ctx.staging_gd = Path(stage_tmp.name) / "gamedata"
        ctx, error = build_staging(ctx)
        if error is not None:
            return error
        return commit_and_deploy(ctx, copy_file=atomic_copy_file)
    finally:
        stage_tmp.cleanup()