"""Zone 3D Director (Eden) campaign validation and LTX compilation.

The Eden editor POSTs a whole campaign (level, entities, links) to
``/api/eden/save``.  The level and every entity/link field are
client-controlled.  Two things used to go wrong:

* a level such as ``../../etc/passwd`` was silently rewritten by a lossy
  sanitiser to ``passwd`` and used as the storage key AND the script
  directory, so different levels could overwrite each other (and the
  compiled LTX used yet another spelling, ``etc_passwd``);
* a malformed entity (e.g. ``pos: ["not-a-number", 0, 0]``) made the
  compiler raise ``ValueError`` while formatting coordinates, which the
  HTTP layer turned into a 500 instead of a structured 400.

This module owns the strict level rule and entity/link validation, and
the compiler refuses to run on malformed input (raising ``ValueError``)
so callers can either reject the save or fail the export honestly.
The compiler is a pure function: it writes nothing.
"""
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional
from eden_zone_ids import reject_duplicate_entity_ids
from path_security import sanitize_component, sanitize_ltx_value

__all__ = [
    "_valid_eden_level",
    "_validate_zone_campaign",
    "compile_zone_director_to_anomaly_files",
    "send_eden_get",
    "send_eden_save",
]

# Zone section names / task ids are built from the level and entity ids.
# Keep them to a conservative character set; anything else would inject
# LTX structure (sections, condlist functions, %=give_task(...)=%).
_ZONE_SAFE_RX = re.compile(r"[^A-Za-z0-9_.\-]+")


def _zone_safe_id(raw: Any, fallback: str) -> str:
    """Reduce an entity/task id to LTX-safe characters (never blank)."""
    cleaned = _ZONE_SAFE_RX.sub("_", str(raw or "")).strip("._-")
    return cleaned or fallback


def _valid_eden_level(level: Any) -> Optional[str]:
    """Return *level* when it is a single, lossless path component.

    Rejects non-strings, empty/`.`/`..`, separators, drive/colon,
    NUL/control characters, overlong names and any value that a lossy
    sanitiser would rewrite (leading/trailing dots/underscores, spaces,
    Unicode, ...).  Returning the same string that was supplied is what
    prevents ``../../etc/passwd`` and ``passwd`` from sharing a key.
    """
    if not isinstance(level, str):
        return None
    if len(level) > 128:
        return None
    sanitized = sanitize_component(level, fallback="")
    if not sanitized or sanitized != level:
        return None
    return sanitized


def _finite_number(value: Any, what: str) -> float:
    """Coerce a finite number, accepting numeric strings from older stores.

    Booleans are rejected (``True`` is not a coordinate) and NaN/inf are
    rejected; malformed strings raise ValueError with the field name.
    """
    if isinstance(value, bool):
        raise ValueError(f"Zone-director field '{what}' must be a number")
    if isinstance(value, (int, float)):
        number = float(value)
    elif isinstance(value, str):
        try:
            number = float(value.strip())
        except (TypeError, ValueError):
            raise ValueError(
                f"Zone-director field '{what}' must be a number") from None
    else:
        raise ValueError(f"Zone-director field '{what}' must be a number")
    if not math.isfinite(number):
        raise ValueError(f"Zone-director field '{what}' must be finite")
    return number


def _zone_int(value: Any, what: str) -> int:
    """Coerce an integer, rejecting booleans/fractions/non-numeric text."""
    if isinstance(value, bool):
        raise ValueError(f"Zone-director field '{what}' must be an integer")
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if not math.isfinite(value) or not value.is_integer():
            raise ValueError(f"Zone-director field '{what}' must be an integer")
        return int(value)
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            raise ValueError(
                f"Zone-director field '{what}' must be an integer") from None
    raise ValueError(f"Zone-director field '{what}' must be an integer")


def _require_list(value: Any, what: str) -> None:
    if not isinstance(value, list):
        raise ValueError(f"Zone-director '{what}' must be a list")


def _validate_zone_campaign(lvl_data: Any) -> None:
    """Validate a campaign before compiling/writing.

    Raises ValueError with a field-oriented message.  All entities must
    be objects with a finite 3-vector ``pos`` and finite ``radius`` /
    integer ``prior`` when present; every link must be an object with
    string/null ``from``/``to``.  This mirrors the values the compiler
    formats arithmetically, so malformed data can no longer escape as a
    500 or a partially written file.
    """
    if not isinstance(lvl_data, dict):
        raise ValueError("campaign must be a JSON object")
    entities = lvl_data.get("entities", [])
    links = lvl_data.get("links", [])
    _require_list(entities, "entities")
    _require_list(links, "links")
    for index, ent in enumerate(entities):
        if not isinstance(ent, dict):
            raise ValueError(f"entities[{index}] must be an object")
        # Entity ids are dict keys and are matched against link endpoints
        # (which are strings); a non-string/unhashable id would otherwise
        # raise a raw TypeError while building the map.  Reject it here
        # with a field-oriented error instead.
        eid = ent.get("id")
        if not isinstance(eid, str) or not eid.strip():
            raise ValueError(
                f"entities[{index}].id must be a non-empty string")
        pos = ent.get("pos", [0, 0, 0])
        if not isinstance(pos, (list, tuple)) or len(pos) < 3:
            raise ValueError(
                f"entities[{index}].pos must be a 3-element list of numbers")
        for axis, value in zip(("x", "y", "z"), pos[:3]):
            _finite_number(value, f"entities[{index}].pos.{axis}")
        if "radius" in ent:
            _finite_number(ent["radius"], f"entities[{index}].radius")
        if "prior" in ent:
            _zone_int(ent["prior"], f"entities[{index}].prior")
    for index, link in enumerate(links):
        if not isinstance(link, dict):
            raise ValueError(f"links[{index}] must be an object")
        for key in ("from", "to"):
            value = link.get(key)
            if value is not None and not isinstance(value, str):
                raise ValueError(
                    f"links[{index}].{key} must be a string or null")


def compile_zone_director_to_anomaly_files(lvl_data: Dict[str, Any]) -> Dict[str, Any]:
    """Compile a Zone 3D Director campaign into task/logic LTX + strings.

    Raises ValueError (never KeyError/TypeError/ValueError from formatting)
    when the campaign or any entity/link is malformed.  Pure: no I/O.
    """
    if not isinstance(lvl_data, dict):
        raise ValueError("campaign must be a JSON object")
    lvl = _valid_eden_level(lvl_data.get("level", "l01_escape"))
    if lvl is None:
        raise ValueError(
            "level must be a single safe path component "
            "(letters, digits, '_' '.' '-'; no separators, '..', drive or NUL)")
    _validate_zone_campaign(lvl_data)

    entities = lvl_data.get("entities", [])
    links = lvl_data.get("links", [])
    ent_map = {e["id"]: e for e in entities if "id" in e}
    reject_duplicate_entity_ids(entities, _zone_safe_id)
    tm_lines = [
        "; =========================================================================",
        f"; ZONE 3D DIRECTOR CAMPAIGN TASKS FOR LEVEL: {lvl}",
        "; Auto-compiled by Anomaly 1.5.3 Studio (100% Vanilla 1.5.3 Compatible)",
        "; =========================================================================\n",
    ]
    logic_lines = [
        "; =========================================================================",
        f"; ZONE 3D DIRECTOR TRIGGER ZONES & WAYPOINT LOGIC FOR LEVEL: {lvl}",
        "; =========================================================================\n",
    ]
    strings_en: Dict[str, str] = {}
    strings_ru: Dict[str, str] = {}

    for e in entities:
        etype = e.get("type", "waypoint")
        eid = _zone_safe_id(e.get("id", "zd_obj_1"), "zd_obj_1")
        # name only appears in LTX comments: collapse newlines.
        name = sanitize_ltx_value(e.get("name", eid))
        pos = e.get("pos", [0.0, 0.0, 0.0])
        px, py, pz = (_finite_number(pos[0], f"entity '{eid}'.pos.x"),
                      _finite_number(pos[1], f"entity '{eid}'.pos.y"),
                      _finite_number(pos[2], f"entity '{eid}'.pos.z"))
        lvid = e.get("lvid", 1)
        gvid = e.get("gvid", 1)
        radius = _finite_number(e.get("radius", 8.0),
                                f"entity '{eid}'.radius")
        prior = (_zone_int(e.get("prior", 50), f"entity '{eid}'.prior")
                 if "prior" in e else 50)

        # Find linked targets from this entity
        linked_targets = [ent_map[lk["to"]] for lk in links
                          if lk.get("from") == eid and lk.get("to") in ent_map]

        if etype == "task":
            t_id = f"zd_task_{lvl}_{eid}"
            title_k = f"st_{t_id}_title"
            descr_k = f"st_{t_id}_descr"
            strings_en[title_k] = e.get("title_en") or name
            strings_en[descr_k] = (e.get("descr_en")
                                   or f"Complete mission objective at "
                                      f"({px:.1f}, {py:.1f}, {pz:.1f}).")
            strings_ru[title_k] = e.get("title_ru") or strings_en[title_k]
            strings_ru[descr_k] = e.get("descr_ru") or strings_en[descr_k]

            next_tasks = [
                f"%=give_task(zd_task_{lvl}_"
                f"{_zone_safe_id(t['id'], 'zd_obj_1')})%"
                for t in linked_targets if t.get("type") == "task"
            ]
            reward = (e.get("on_complete")
                      or "%=inc_faction_goodwill_to_actor(stalker:50) "
                         "=reward_random_money(2500:5000)%")
            on_comp = " ".join([reward] + next_tasks).strip()

            tm_lines.append(f"[{t_id}]")
            tm_lines.append(
                "icon = "
                f"{sanitize_ltx_value(e.get('icon', 'ui_inGame2_Put_v_pripyat'))}")
            tm_lines.append(
                "storyline = "
                f"{str(bool(e.get('storyline', True))).lower()}")
            tm_lines.append(f"prior = {prior}")
            tm_lines.append(f"title = {title_k}")
            tm_lines.append(f"descr = {descr_k}")
            tm_lines.append(
                "target_functor = "
                f"{sanitize_ltx_value(e.get('target_functor', 'general_fetch_task'))}")
            if e.get("condlist"):
                tm_lines.append(
                    f"condlist_0 = {sanitize_ltx_value(e['condlist'])}")
            tm_lines.append(f"on_complete = {sanitize_ltx_value(on_comp)}\n")

        elif etype == "trigger":
            # Compile to Anomaly sr_idle space_restrictor logic
            trig_tasks = [
                f"%=give_task(zd_task_{lvl}_"
                f"{_zone_safe_id(t['id'], 'zd_obj_1')})%"
                for t in linked_targets if t.get("type") == "task"
            ]
            info_out = sanitize_ltx_value(
                e.get("infoportion") or f"+zd_trig_{lvl}_{eid}")
            action_str = (" " + " ".join(trig_tasks)) if trig_tasks else ""
            logic_lines.append(
                f"; --- Trigger Zone: {name} at "
                f"({px:.2f}, {py:.2f}, {pz:.2f}) "
                f"radius={radius:.1f}m (LVID={lvid}, GVID={gvid}) ---")
            logic_lines.append(f"[logic@zone_{eid}]")
            logic_lines.append(f"active = sr_idle@zone_{eid}\n")
            logic_lines.append(f"[sr_idle@zone_{eid}]")
            # trigger_cond becomes an LTX *key*: only a plain
            # identifier may pass, everything else falls back.
            cond = str(e.get("trigger_cond", "on_actor_inside") or "")
            if not re.fullmatch(r"[A-Za-z0-9_]+", cond):
                # (the route/UI may log the fallback; the safe default
                # keeps the bundle valid)
                cond = "on_actor_inside"
            cond_body = f"{{=actor_alive}} {info_out}"
            if action_str.strip():
                cond_body = f"{cond_body}{action_str}"
            logic_lines.append(f"{cond} = {cond_body}\n")

        elif etype == "waypoint":
            walk_sec = f"zone_{lvl}_{eid}_walk"
            logic_lines.append(
                f"; --- 3D Waypoint: {name} "
                f"({sanitize_ltx_value(e.get('wp_behavior', 'MOVE'))}) "
                f"at ({px:.2f}, {py:.2f}, {pz:.2f}) "
                f"LVID={lvid} GVID={gvid} ---")
            logic_lines.append(f"[{walk_sec}]")
            logic_lines.append(f"pt0 = {px:.3f},{py:.3f},{pz:.3f}")
            next_wps = [t for t in linked_targets
                        if t.get("type") == "waypoint"]
            for wi, wp in enumerate(next_wps[:8], start=1):
                wpos = wp.get("pos", [px, py, pz])
                logic_lines.append(
                    f"pt{wi} = {float(wpos[0]):.3f},"
                    f"{float(wpos[1]):.3f},{float(wpos[2]):.3f}")
            logic_lines.append(f"[walker@zone_{eid}]")
            logic_lines.append(f"path_walk = {walk_sec}")
            logic_lines.append(
                "def_state_moving = "
                f"{sanitize_ltx_value(e.get('move_state', 'patrol'))}\n")

    return {
        "tm_ltx": "\n".join(tm_lines),
        "logic_ltx": "\n".join(logic_lines),
        "strings_en": strings_en,
        "strings_ru": strings_ru,
    }


def send_eden_save(handler, result: Dict[str, Any]) -> bool:
    """Send an Eden save result; any failure is HTTP 400.

    Success is signalled by ``ok: true`` -- not by a specific code -- so a
    new persistence/encoding failure can never fall through as 200 ok.
    """
    if isinstance(result, dict) and result.get("ok"):
        handler.send_json(result, 200)
    else:
        handler.send_json(result, 400)
    return True


def send_eden_get(handler, level: Any, getter) -> bool:
    """Send a campaign for a valid level; invalid levels get HTTP 400."""
    if _valid_eden_level(level) is None:
        handler.send_json({
            "ok": False,
            "code": "INVALID_LEVEL",
            "error": f"Invalid level name: {level!r}",
        }, 400)
        return True
    handler.send_json(getter())
    return True