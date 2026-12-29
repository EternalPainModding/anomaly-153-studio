#!/usr/bin/env python3
"""
backend/export_db0_context.py — Shared pipeline context for the .db0 export.

Extracted from backend/export_db0.py (R1 monolith split).  ``export_project_to_db0``
is an orchestrator: preflight resolves the request, staging builds the pack in a
temporary tree, commit packs/commits/deploys.  The dataclass carries the values
handed between those phases so no phase has to re-derive another's outputs.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set


@dataclass
class ExportContext:
    """Everything one ``export_project_to_db0`` call needs after preflight."""

    payload: Dict[str, Any]
    state: Dict[str, Any]
    projects_dir: Path
    exports_dir: Path
    st: Dict[str, Any]

    # Resolved request (preflight).
    project: str = ""
    mod_name: str = ""
    archive_name: str = ""
    archive_name_truncated: bool = False
    state_project: str = ""
    project_state: Dict[str, Any] = field(default_factory=dict)
    quest_edits_snapshot: Dict[str, Any] = field(default_factory=dict)
    active_level: str = "l01_escape"
    validation: Dict[str, Any] = field(default_factory=dict)
    target_mode: str = "exports"
    deploy_problems: List[str] = field(default_factory=list)

    # Staging inputs (staging).
    manifest_before: Dict[str, Any] = field(default_factory=dict)
    previous_generated: List[str] = field(default_factory=list)
    gd_dir: Optional[Path] = None
    staging_gd: Optional[Path] = None
    generated_files: Set[str] = field(default_factory=set)

    # Build results (staging).
    lua_gen: Dict[str, Any] = field(default_factory=dict)
    bundle_report: Dict[str, Any] = field(default_factory=dict)
    reference: Dict[str, Any] = field(default_factory=dict)
    spawn_check_report: Optional[Dict[str, Any]] = None
    validation_final: Dict[str, Any] = field(default_factory=dict)

    # Pack / commit / deploy results (commit).
    custom_out_dir: Optional[Path] = None
    out_db0: Optional[Path] = None
    pack_res: Dict[str, Any] = field(default_factory=dict)
    toc_entries: List[Any] = field(default_factory=list)
    exports_archive_path: Optional[Path] = None
    deployed_paths: List[str] = field(default_factory=list)
    deploy_failures: List[Dict[str, str]] = field(default_factory=list)