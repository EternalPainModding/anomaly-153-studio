"""Quest/node and string-table persistence (R1 split).

Extracted from quest_logic_service.py: the dual-schema save payload
validation, override-store merging, project scoping, custom string-table
XML writes and cache invalidation.  The facade owns the patchable paths,
caches and write/invalidate helpers, resolved through ``_facade()`` at
call time so tests that patch ``quest_logic_service.*`` keep working.
``save_quest_and_text`` (with the lock) stays on the facade.
"""
from __future__ import annotations

import json
import logging
from typing import Any

import project_scope  # noqa: E402
import quest_pin_schema  # noqa: E402
from export_db0 import (  # noqa: E402
    _nonempty_xml_string_text,
    append_string_table_xml_lines,
    is_exportable_string_id,
)
from path_security import safe_join  # noqa: E402

logger = logging.getLogger("quest_logic_service")


def _facade():
    """Return the quest_logic_service facade (patchable paths/caches)."""
    import quest_logic_service
    return quest_logic_service


def _clean_override_string_value(value: Any) -> Any:
    """Return *value* unless it is a blank string (which means deletion).

    X-Ray 1.5.3 hard-crashes on empty/whitespace-only <text> nodes, so
    the override store must never retain a value that would render that
    way.  Non-string values pass through untouched (the JSON store is
    not assumed to be type-clean).
    """
    if isinstance(value, str) and not value.strip():
        return None
    return value


def _is_blank_override_value(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    return not value


def _save_quest_and_text_locked(payload: dict):
    """Persist a quest-node save in either payload schema (B02).

    Legacy/internal schema: task_id + title_id/descr_id +
    title_text/descr_text/title_ru/descr_ru.
    Frontend save_node / zone-director schema: quest_id +
    compiled_ltx + strings_en/strings_ru dicts.

    Both land in index/quests_custom_overrides.json
    ({"tasks": {id: {..., "compiled_ltx": ...}}, "strings": {...}} --
    the file build_moddb_addon_zip reads) and in the custom string
    tables configs/text/{eng,rus}/st_anomaly_studio_custom.xml.
    A payload that stores nothing is an error, never ok:true.
    """
    svc = _facade()
    if not isinstance(payload, dict):
        return {"ok": False, "code": "BAD_REQUEST",
                "error": "Quest save payload must be an object"}
    strings_en = payload.get("strings_en")
    strings_ru = payload.get("strings_ru")
    for field, val in (("strings_en", strings_en), ("strings_ru", strings_ru)):
        if val is not None and not isinstance(val, dict):
            return {"ok": False, "code": "BAD_REQUEST",
                    "error": f"'{field}' must be an object of string-id -> text"}
    compiled_ltx = payload.get("compiled_ltx")
    if compiled_ltx is not None and not isinstance(compiled_ltx, str):
        return {"ok": False, "code": "BAD_REQUEST",
                "error": "'compiled_ltx' must be a string"}

    task_id = str(payload.get("task_id") or payload.get("quest_id") or "").strip()

    # Paket K: Condition/Action authoring nodes persist as
    # node_kind + canonical expression in the overrides store, but
    # never as a compiled_ltx task section -- their tokens already
    # compiled into neighbouring quest cond_0/on_complete/on_init,
    # and a task section would surface as a fake PDA quest.
    node_kind = str(payload.get("node_kind") or "").strip()
    kind_ltx_dropped = False
    if node_kind and node_kind not in quest_pin_schema.NODE_KINDS:
        return {"ok": False, "code": "BAD_REQUEST",
                "error": f"Unknown node_kind {node_kind!r}; known: "
                         f"{sorted(quest_pin_schema.NODE_KINDS)}"}
    if node_kind in quest_pin_schema.KIND_NODE_KINDS:
        if not task_id:
            return {"ok": False, "code": "BAD_REQUEST",
                    "error": f"{node_kind} node save needs a "
                             f"quest_id to store it under"}
        expr_field = quest_pin_schema.NODE_KINDS[node_kind]["expr_field"]
        normalize = (quest_pin_schema.normalize_condition_expr
                     if node_kind == "condition"
                     else quest_pin_schema.normalize_action_expr)
        canonical, expr_error = normalize(payload.get(expr_field))
        if canonical is None:
            return {"ok": False, "code": "INVALID_NODE_EXPR",
                    "error": f"{node_kind} node '{task_id}': "
                             f"{expr_error}"}
        payload = dict(payload)
        payload[expr_field] = canonical
        kind_ltx_dropped = bool(compiled_ltx)
        payload.pop("compiled_ltx", None)
        compiled_ltx = None

    # Collect string updates AND deletions from both schemas before
    # touching disk.  Audit fix: an explicitly empty string means
    # "delete this text" -- previously empty strings were dropped on
    # the floor, so a text could never be cleared again.
    # string_updates[sid][lang] = new text, or None = delete that lang.
    string_updates: dict = {}

    def _set_string(sid, lang, txt):
        sid = str(sid or "").strip()
        if not is_exportable_string_id(sid):
            # Blank/control-containing ids cannot be exported and would
            # produce corrupt XML; skip them instead of storing them.
            return
        entry = string_updates.setdefault(sid, {})
        if txt is None:
            entry[lang] = None
        else:
            entry[lang] = _clean_override_string_value(str(txt))

    # Legacy schema: only fields actually present in the payload act;
    # an absent title_ru still falls back to the English text for a
    # brand-new string (merged below), a present-but-empty one deletes.
    for id_field, eng_field, ru_field in (
            ("title_id", "title_text", "title_ru"),
            ("descr_id", "descr_text", "descr_ru")):
        sid = payload.get(id_field)
        if not sid:
            continue
        if eng_field in payload:
            _set_string(sid, "eng", payload.get(eng_field))
        if ru_field in payload:
            _set_string(sid, "rus", payload.get(ru_field))
        elif eng_field in payload and str(payload.get(eng_field) or "").strip():
            # Historic fallback: no Russian text supplied at all.
            entry = string_updates.setdefault(str(sid).strip(), {})
            entry.setdefault(
                "rus_fallback",
                _clean_override_string_value(str(payload.get(eng_field))))
    for sid, txt in (strings_en or {}).items():
        _set_string(sid, "eng", txt)
    for sid, txt in (strings_ru or {}).items():
        _set_string(sid, "rus", txt)

    warnings = []
    if kind_ltx_dropped:
        warnings.append(
            f"compiled_ltx dropped: {node_kind} nodes compile into "
            f"neighbouring quest fields, not a task section")
    if compiled_ltx and not task_id:
        warnings.append("compiled_ltx dropped: no task_id/quest_id to store it under")
    if not task_id and not string_updates:
        return {"ok": False, "code": "NOTHING_SAVED",
                "error": "Nothing to save: payload has no task_id/quest_id "
                         "and no string texts (title_text/descr_text/"
                         "strings_en/strings_ru)"}

    custom_file = svc.INDEX_DIR / "quests_custom_overrides.json"
    overrides = {"tasks": {}, "strings": {}, "string_projects": {}}
    if custom_file.is_file():
        try:
            loaded = json.loads(custom_file.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                overrides["tasks"] = loaded.get("tasks") if isinstance(loaded.get("tasks"), dict) else {}
                overrides["strings"] = loaded.get("strings") if isinstance(loaded.get("strings"), dict) else {}
                overrides["string_projects"] = loaded.get("string_projects") if isinstance(loaded.get("string_projects"), dict) else {}
            else:
                raise ValueError("overrides file is not a JSON object")
        except Exception:
            # atomic_write_text(backup=True) below keeps the corrupt
            # original as .bak instead of silently discarding it.
            logger.warning(
                "Custom quest overrides %s unreadable, starting fresh "
                "(original kept as backup)", custom_file, exc_info=True,
            )
            warnings.append(f"Existing {custom_file.name} was unreadable; "
                            "previous content kept in the .bak backup")

    # Project scope (Phase 1.6): legacy untagged entries are assigned
    # to the active project once, with a pre-scope backup kept.
    active_project = project_scope.active_project_id()
    legacy_tasks = [t for t in overrides["tasks"].values()
                    if isinstance(t, dict)
                    and project_scope.entry_project(t) is None]
    legacy_strings = [sid for sid in overrides["strings"]
                      if sid not in overrides["string_projects"]]
    if legacy_tasks or legacy_strings:
        project_scope.backup_before_migration(custom_file)
        project_scope.migrate_legacy_entries(legacy_tasks, active_project)
        for sid in legacy_strings:
            overrides["string_projects"][sid] = active_project
        warnings.append(
            f"{len(legacy_tasks) + len(legacy_strings)} legacy quest "
            f"entr(ies) assigned to project '{active_project}' "
            "(pre-scope backup kept)")

    if task_id:
        # Merge into the existing entry (audit fix: replacing it
        # wholesale lost previously saved fields such as compiled_ltx
        # whenever a later save only touched e.g. the title).
        prev_task = overrides["tasks"].get(task_id)
        stored = dict(prev_task) if isinstance(prev_task, dict) else {}
        for key, value in payload.items():
            if value is None or (isinstance(value, str) and value == ""):
                # Explicitly empty = delete the stored field.
                stored.pop(key, None)
            else:
                stored[key] = value
        # Normalise both id spellings so every reader finds the entry.
        if node_kind in quest_pin_schema.KIND_NODE_KINDS:
            # Re-saving a former quest entry as a kind node must
            # not leave its old task section behind.
            stored.pop("compiled_ltx", None)
        stored["task_id"] = task_id
        stored["quest_id"] = task_id
        stored[project_scope.PROJECT_TAG] = active_project
        overrides["tasks"][task_id] = stored

    deleted_string_ids = []
    for sid, entry in string_updates.items():
        prev = overrides["strings"].get(sid)
        merged = dict(prev) if isinstance(prev, dict) else {}
        fallback_ru = entry.pop("rus_fallback", None)
        for lang, txt in entry.items():
            if txt is None:
                merged.pop(lang, None)
            else:
                merged[lang] = txt
        if fallback_ru and "rus" not in merged and "rus" not in entry:
            merged["rus"] = fallback_ru
        # A brand-new string saved in only one language falls back to
        # that language for the other, so the XML never contains an
        # empty <text> -- but an explicit deletion is honoured.  Blank
        # strings are deletions (X-Ray 1.5.3 crashes on empty nodes).
        if not isinstance(prev, dict):
            if "eng" in merged and "rus" not in merged and "rus" not in entry:
                merged["rus"] = merged["eng"]
            if "rus" in merged and "eng" not in merged and "eng" not in entry:
                merged["eng"] = merged["rus"]
        merged = {k: v for k, v in merged.items()
                  if not _is_blank_override_value(v)}
        if merged:
            overrides["strings"][sid] = merged
            overrides["string_projects"][sid] = active_project
        else:
            overrides["strings"].pop(sid, None)
            overrides["string_projects"].pop(sid, None)
            deleted_string_ids.append(sid)

    svc.atomic_write_text(custom_file, json.dumps(overrides, indent=2, ensure_ascii=False), backup=True)

    # Project-scoped string tables only (never mutate VFS mount cache).
    xml_paths = {}
    try:
        import project_service as _ps
        proj_gd = safe_join(_ps.PROJECTS_DIR, active_project, "gamedata")
        for lang in ("eng", "rus"):
            st_out = safe_join(proj_gd, "configs", "text", lang,
                               "st_anomaly_studio_custom.xml")
            st_out.parent.mkdir(parents=True, exist_ok=True)
            xml_lines = ['<?xml version="1.0" encoding="windows-1251" ?>', '<string_table>']
            for sid, svals in overrides["strings"].items():
                if not isinstance(svals, dict):
                    continue
                if not is_exportable_string_id(sid):
                    continue
                if overrides["string_projects"].get(sid, active_project) != active_project:
                    continue
                # Same X-Ray empty-text invariant as the export paths:
                # fall back across languages and to the string id.
                other_lang = "rus" if lang == "eng" else "eng"
                text = _nonempty_xml_string_text(
                    svals.get(lang), svals.get(other_lang), sid)
                append_string_table_xml_lines(xml_lines, sid, text)
            xml_lines.append('</string_table>')
            svc.atomic_write_bytes(st_out, "\n".join(xml_lines).encode("cp1251", "replace"))
            xml_paths[lang] = str(st_out)
    except Exception:
        logger.warning("Could not write project string tables for %s",
                       active_project, exc_info=True)
    if xml_paths:
        svc._invalidate_config_index_cache("string table save")

    # Caches are updated only AFTER the disk writes succeeded (audit
    # fix: STRING_CACHE used to be mutated before the write, so a
    # failed write left cache and disk disagreeing), and the parsed
    # campaign cache is invalidated so the save becomes visible.
    for sid in string_updates:
        current = overrides["strings"].get(sid)
        for lang in ("eng", "rus"):
            if not svc.STRING_CACHE.get(lang):
                # Cache not loaded yet: leave it empty so the next
                # load_string_tables() reads the full tables from
                # disk instead of only the just-saved strings.
                continue
            if isinstance(current, dict) and current.get(lang):
                svc.STRING_CACHE[lang][sid] = current[lang]
            else:
                svc.STRING_CACHE[lang].pop(sid, None)
    svc.invalidate_tasks_cache()

    result = {
        "ok": True,
        "task_id": task_id,
        "quest_id": task_id,
        "compiled_ltx_saved": bool(task_id and compiled_ltx),
        "node_kind": node_kind or "quest",
        "saved_string_ids": sorted(
            sid for sid in string_updates if sid not in deleted_string_ids),
        "deleted_string_ids": sorted(deleted_string_ids),
        "saved_strings": len(overrides["strings"]),
        "project": active_project,
        "overrides_path": str(custom_file),
        "xml_path": xml_paths["eng"],
        "xml_path_ru": xml_paths["rus"],
    }
    if warnings:
        result["warnings"] = warnings
    return result


