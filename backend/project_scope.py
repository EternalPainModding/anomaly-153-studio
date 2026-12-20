"""Project scoping for the formerly-global JSON stores (Phase 1.6).

Quest overrides, loadscreen tips, zone-director campaigns, custom
particles and cloned quest items used to live untagged in ``index/``
and therefore landed in *every* project's export.  Entries now carry
a ``_project`` tag naming the project that created them; reads and
exports filter by the active project.

Migration policy (no data loss, backwards compatible): entries
written before scoping have no tag.  On the first scoped save/export
they are assigned to the then-active project -- the best available
guess, since that is the project the user is looking at -- after a
one-time ``<file>.pre-scope.bak`` copy of the original store is kept.
Nothing is deleted; a mis-assigned legacy entry can be re-tagged by
editing the JSON, and the backup preserves the pre-migration state.
"""
from __future__ import annotations

import logging
import shutil
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

logger = logging.getLogger(__name__)

PROJECT_TAG = "_project"


def active_project_id() -> str:
    """Active project from settings (lazy import: no cycles)."""
    try:
        import settings_service
        return str(settings_service.load_settings().get(
            "active_project") or "default")
    except Exception:
        logger.debug("Could not resolve active project", exc_info=True)
        return "default"


def entry_project(entry: Any) -> Optional[str]:
    if isinstance(entry, dict):
        tag = entry.get(PROJECT_TAG)
        if isinstance(tag, str) and tag.strip():
            return tag.strip()
    return None


def belongs_to(entry: Any, project: str, *, legacy: bool = True) -> bool:
    """True iff *entry* is tagged for *project* (or untagged legacy
    and *legacy* allows it)."""
    tag = entry_project(entry)
    if tag is None:
        return legacy
    return tag == project


def tag_entry(entry: Dict[str, Any], project: str) -> Dict[str, Any]:
    entry[PROJECT_TAG] = project
    return entry


def migrate_legacy_entries(entries: Iterable[Any], project: str) -> int:
    """Tag every untagged dict entry with *project*; returns count."""
    migrated = 0
    for entry in entries:
        if isinstance(entry, dict) and entry_project(entry) is None:
            entry[PROJECT_TAG] = project
            migrated += 1
    return migrated


def backup_before_migration(path: Path) -> Optional[Path]:
    """One-time ``<name>.pre-scope.bak`` copy before first migration."""
    backup = path.with_name(path.name + ".pre-scope.bak")
    if backup.exists() or not path.is_file():
        return backup if backup.exists() else None
    try:
        shutil.copy2(path, backup)
        logger.info("Pre-scope backup of %s kept as %s", path, backup)
        return backup
    except Exception:
        logger.error("Could not back up %s before scope migration",
                     path, exc_info=True)
        return None


def scoped_mapping(mapping: Dict[str, Any], project: str) -> Dict[str, Any]:
    """Subset of a {id: entry} store belonging to *project*."""
    return {k: v for k, v in mapping.items() if belongs_to(v, project)}


def scoped_list(items: List[Any], project: str) -> List[Any]:
    return [item for item in items if belongs_to(item, project)]


def check_project_guard(payload: Any, *, active_project: str,
                        generation: int,
                        check_project: bool = True) -> Optional[Dict[str, Any]]:
    """Validate a mutating payload against project switch races.

    Backwards compatible: payloads without ``project``/``project_id``
    or ``project_generation``/``generation`` pass (old frontend).
    When present they must match the active project/generation --
    otherwise the request was composed before a project switch and
    applying it would write one project's edits into another.
    Returns an error dict, or None when the payload may proceed."""
    if not isinstance(payload, dict):
        return None
    claimed_project = payload.get("project_id") or payload.get("project")
    if check_project and isinstance(claimed_project, str) and claimed_project.strip():
        if claimed_project.strip() != active_project:
            return {
                "ok": False, "code": "PROJECT_MISMATCH",
                "error": f"Request is for project '{claimed_project}' but "
                         f"the active project is '{active_project}'; "
                         "refusing to apply it after a project switch",
                "active_project": active_project,
                "project_generation": generation,
            }
    claimed_gen = payload.get("project_generation", payload.get("generation"))
    if claimed_gen is not None:
        try:
            claimed_gen_int = int(claimed_gen)
        except (TypeError, ValueError):
            return {
                "ok": False, "code": "PROJECT_GENERATION_INVALID",
                "error": "'project_generation' must be an integer",
                "active_project": active_project,
                "project_generation": generation,
            }
        if claimed_gen_int != generation:
            return {
                "ok": False, "code": "PROJECT_GENERATION_STALE",
                "error": "Request was composed before the last project "
                         f"switch (generation {claimed_gen_int} != "
                         f"{generation}); reload the project state first",
                "active_project": active_project,
                "project_generation": generation,
            }
    return None
