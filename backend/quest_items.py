"""Cloned quest items collected from the index store for export.

Items already carry rendered ``ltx_block`` / ``dltx_block`` / string XML
in ``index/custom_quest_items.json``; the bundle re-renders from the
stored fields when blocks are missing and copies the mesh from the VFS
mount when present.  A missing mesh copy is a warning: ``visual`` points
at a vanilla mesh the game archives provide.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

import project_scope
from export_diagnostics import _error, _warn, logger


def collect_quest_items(root: Path, project: str) -> Dict[str, Any]:
    """This project's cloned quest items from the index store."""
    root = Path(root)
    warnings: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    store = root / "index" / "custom_quest_items.json"
    items: List[Dict[str, Any]] = []
    if store.is_file():
        try:
            data = json.loads(store.read_text(encoding="utf-8"))
            raw_items = data.get("items") if isinstance(data, dict) else data
            if not isinstance(raw_items, list):
                raise ValueError("custom quest items store has no items list")
        except Exception as exc:
            errors.append(_error(
                "QUEST_ITEMS_CORRUPT",
                f"Custom quest items store is corrupt "
                f"({type(exc).__name__}: {exc}); export blocked so "
                "quest items are not lost silently"))
            return {"items": [], "warnings": warnings, "errors": errors}
        is_active = project == project_scope.active_project_id()
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            if project_scope.belongs_to(item, project, legacy=is_active):
                items.append(item)
            elif project_scope.entry_project(item) is None and not is_active:
                warnings.append(_warn(
                    "QUEST_ITEM_LEGACY_UNCLAIMED",
                    f"Legacy quest item '{item.get('section_id')}' has "
                    "no project claim and was excluded from the "
                    f"non-active project '{project}' export"))
    return {"items": items, "warnings": warnings, "errors": errors}
