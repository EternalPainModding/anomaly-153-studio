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
from path_security import PathTraversalError, safe_join
from text_encoding import TextEncodingError, cp1251_bytes

logger = logging.getLogger(__name__)


def _service():
    """Resolve the live service module for shared paths and the quest store."""
    import quest_logic_service
    return quest_logic_service


def get_zone_director_campaign(level_name: str) -> dict:
    """Returns all Zone 3D Director (3D Mission & Waypoint Editor) objects (Waypoints, Triggers, Task Modules, Sync Links) for a level."""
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

    # The compiled artifacts are persisted as cp1251 (LTX/XML).  Encode
    # them strictly BEFORE any write: errors="replace" used to silently
    # turn unencodable text into "?" in the logic script, and a task
    # string that failed the string-table write used to be ignored so the
    # endpoint still returned ok:true with the overrides/string tables
    # missing.  Refuse up front with a structured error instead.
    try:
        cp1251_bytes(compiled["tm_ltx"],
                     context=f"zone-director tasks {level}")
        logic_bytes = cp1251_bytes(compiled["logic_ltx"],
                                  context=f"zone-director logic {level}")
    except TextEncodingError as exc:
        return {"ok": False, "code": "STRING_ENCODING_NOT_REPRESENTABLE",
                "level": level, "error": str(exc)}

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
    encoded_campaign = json.dumps(all_data, indent=2, ensure_ascii=False)

    try:
        logic_path = (safe_join(svc.INDEX_DIR, "zone_director_scripts", level)
                      / "zone_mission_logic.ltx")
    except PathTraversalError:
        return {"ok": False, "code": "INVALID_ENTITY", "level": level,
                "error": "zone-director script path is not safe"}

    # Snapshot the files we are about to replace so a failure in a later
    # step restores the whole save (campaign JSON + logic script + quest
    # overrides/string tables are one logical commit).
    try:
        campaign_original = zd_file.read_bytes() if zd_file.is_file() else None
        logic_original = (logic_path.read_bytes()
                          if logic_path.is_file() else None)
    except OSError as exc:
        return {"ok": False, "code": "ZONE_CAMPAIGNS_CORRUPT",
                "level": level,
                "error": (f"Could not read the current zone-director "
                          f"files: {type(exc).__name__}: {exc}")}

    def _restore() -> None:
        for path, original in ((zd_file, campaign_original),
                              (logic_path, logic_original)):
            try:
                if original is None:
                    path.unlink(missing_ok=True)
                else:
                    path.write_bytes(original)
            except OSError:
                logger.exception("Could not roll back %s", path)

    try:
        atomic_write_text(zd_file, encoded_campaign, backup=True)
        logic_path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_bytes(logic_path, logic_bytes)
    except OSError as exc:
        _restore()
        return {"ok": False, "code": "ZONE_CAMPAIGNS_WRITE_FAILED",
                "level": level,
                "error": (f"Could not write the zone-director files: "
                          f"{type(exc).__name__}: {exc}")}

    # Save compiled task LTX + strings via the canonical overrides
    # store (quests_custom_overrides.json + st_anomaly_studio_custom.xml).
    # Its result is authoritative: if it fails, roll the campaign and
    # logic file back so ok:true is never returned without persistence.
    save_result = svc.save_quest_and_text({
        "quest_id": f"zone_director_campaign_{level}",
        "compiled_ltx": compiled["tm_ltx"],
        "strings_en": compiled["strings_en"],
        "strings_ru": compiled["strings_ru"],
    })
    if not isinstance(save_result, dict) or not save_result.get("ok"):
        _restore()
        if not isinstance(save_result, dict):
            save_result = {"ok": False, "code": "QUEST_SAVE_FAILED",
                           "error": "quest persistence failed"}
        save_result.setdefault("level", level)
        return save_result

    return {
        "ok": True,
        "level": level,
        "entities_count": len(payload.get("entities", [])),
        "links_count": len(payload.get("links", [])),
        "tm_ltx": compiled["tm_ltx"],
        "logic_ltx": compiled["logic_ltx"],
    }
