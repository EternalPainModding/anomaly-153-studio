"""Zone director campaign storage and LTX compilation."""
from __future__ import annotations

import json
import logging
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from eden_zone_validation import (
    _valid_eden_level,
    compile_zone_director_to_anomaly_files,
)
import project_scope  # noqa: E402
from atomic_io import atomic_write_bytes, atomic_write_text
from path_security import safe_join

logger = logging.getLogger(__name__)


def _service():
    """Resolve the live service module for shared paths and the quest store."""
    import quest_logic_service
    return quest_logic_service


def get_zone_director_campaign(level_name: str) -> dict:
    """Returns all Zone 3D Director (3D-Missions- & Wegpunkt-Editor) objects (Waypoints, Triggers, Task Modules, Sync Links) for a level."""
    zd_file = _service().INDEX_DIR / "zone_director_campaigns.json"
    try:
        data = json.loads(zd_file.read_text(encoding="utf-8")) if zd_file.is_file() else {}
    except Exception:
        logger.warning("Zone campaigns %s unreadable", zd_file, exc_info=True)
        data = {}
    if not isinstance(data, dict):
        data = {}
    lvl_data = data.get(level_name)
    if not isinstance(lvl_data, dict) or not project_scope.belongs_to(
            lvl_data, project_scope.active_project_id()):
        # Another project's campaign for this level is not ours to show.
        return {
            "level": level_name,
            "mission_name": f"Operation_{level_name}",
            "entities": [],
            "links": [],
        }
    return lvl_data


def _zone_safe_id(raw, fallback: str) -> str:
    """Reduce a zone-director id/level to an LTX-safe identifier.

    Entity ids and the level name end up in section headers
    ([zd_task_<level>_<id>], [logic@zone_<id>]) and condlist function
    arguments (%=give_task(...)%): anything outside [A-Za-z0-9_.-]
    (newlines, brackets, '%', '=') would inject LTX structure.
    """
    cleaned = re.sub(r"[^A-Za-z0-9_.\-]+", "_", str(raw or "")).strip("._-")
    return cleaned or fallback


# The compiler lives in eden_zone_validation.py (strict level/entity
# validation + pure compilation).  This module keeps the facade name
# and the save path; the implementation is imported above.


def save_zone_director_campaign_locked(payload: dict) -> dict:
    if not isinstance(payload, dict):
        return {"ok": False, "code": "INVALID_INPUT",
                "error": "campaign payload must be an object"}
    level = _valid_eden_level(payload.get("level", "l01_escape"))
    if level is None:
        return {"ok": False, "code": "INVALID_LEVEL",
                "error": "level must be a single safe path component "
                         "(letters, digits, '_' '.' '-'; no separators, "
                         "'..', drive or NUL)"}
    # Compile before writing so malformed entities can never leave a
    # half-written campaign/script behind (and never surface as a 500).
    try:
        compiled = compile_zone_director_to_anomaly_files(
            {**payload, "level": level})
    except (ValueError, TypeError, KeyError, IndexError) as exc:
        return {"ok": False, "code": "INVALID_ENTITY", "level": level,
                "error": f"Invalid zone-director campaign: {exc}"}

    svc = _service()
    zd_file = svc.INDEX_DIR / "zone_director_campaigns.json"

    def _refuse_corrupt(exc: Exception) -> dict:
        # Never silently discard an unreadable/non-object campaign
        # store: keep a backup and refuse so the next save cannot wipe it.
        backup = zd_file.with_name(zd_file.name + ".pre-save.bak")
        try:
            if zd_file.is_file() and not backup.exists():
                backup.write_bytes(zd_file.read_bytes())
        except OSError:
            pass
        return {"ok": False, "code": "ZONE_CAMPAIGNS_CORRUPT",
                "error": f"Zone campaigns {zd_file.name} is unreadable "
                         f"({type(exc).__name__}: {exc}); a backup was "
                         f"kept as {backup.name} if possible; "
                         "nothing was saved"}

    try:
        all_data = (json.loads(zd_file.read_text(encoding="utf-8"))
                    if zd_file.is_file() else {})
    except Exception as exc:
        return _refuse_corrupt(exc)
    if not isinstance(all_data, dict):
        return _refuse_corrupt(
            ValueError("root is not a JSON object"))
    active_project = project_scope.active_project_id()
    if any(isinstance(v, dict) and project_scope.entry_project(v) is None
           for v in all_data.values()):
        project_scope.backup_before_migration(zd_file)
        project_scope.migrate_legacy_entries(all_data.values(), active_project)
    stored_payload = dict(payload)
    stored_payload["level"] = level
    stored_payload[project_scope.PROJECT_TAG] = active_project
    all_data[level] = stored_payload
    atomic_write_text(zd_file, json.dumps(all_data, indent=2,
                                          ensure_ascii=False), backup=True)

    # Save compiled task LTX + strings via the canonical overrides
    # store (quests_custom_overrides.json + st_anomaly_studio_custom.xml)
    svc.save_quest_and_text({
        "quest_id": f"zone_director_campaign_{level}",
        "compiled_ltx": compiled["tm_ltx"],
        "strings_en": compiled["strings_en"],
        "strings_ru": compiled["strings_ru"],
    })

    # Also write logic script file for the level so build_moddb_addon_zip can include it
    zd_scripts_dir = safe_join(svc.INDEX_DIR, "zone_director_scripts", level)
    zd_scripts_dir.mkdir(parents=True, exist_ok=True)
    logic_path = zd_scripts_dir / "zone_mission_logic.ltx"
    atomic_write_bytes(logic_path, compiled["logic_ltx"].encode("cp1251", "replace"))

    return {
        "ok": True,
        "level": level,
        "entities_count": len(payload.get("entities", [])),
        "links_count": len(payload.get("links", [])),
        "tm_ltx": compiled["tm_ltx"],
        "logic_ltx": compiled["logic_ltx"],
    }
