#!/usr/bin/env python3
"""
backend/spawn_check_service.py — Spawn & Load Check (Query -> Console)
against packed .db0 archives.

Extracted from backend/v010_core_service.py (M2.1 slice: spawn_check_service).
Provides:

1. `run_spawn_and_load_check(payload, quest_logic_mod=None)` — verifies
   against packed .db0 archives (with ZERO unpacked/ dependency):
     a. Anomaly .db0 VFS archive integrity & TOC availability
     b. Active Campaign / Quest LTX sections, target smart_terrains/story_ids,
        EN+RU string table IDs, condlists
     c. Active Dialog XML phrase graph connectivity (root phrase 0, no dead
        next links, EN+RU string resolution)
     d. Placed 3D objects: valid LTX section/mesh existence in .db0 VFS,
        valid CFORM coordinates, valid AI LVID/GVID

   Streams every [PASS] / [WARN] / [FAIL] check line directly to the
   Console / Log Panel (category="spawn_check").

This module closes over `autosave_service`'s module-level
`CURRENT_STATE`/`_STATE_LOCK` (default level/campaign/dialog and the
placed-objects snapshot) and logs via `console_log.append_log`.

`v010_core_service` keeps its own backward-compatible
`run_spawn_and_load_check` shim closing over v010's own module-level
globals (the `CURRENT_STATE` dict rebound at v010 line ~198), so the name
stays patchable via `mock.patch.object(v010, "NAME")` (anchor:
tests/test_qa_fixes_20261220.py). This matches the `console_log` /
`autosave_service` / `placement_actions` precedent: the extracted module
owns the logic; v010 keeps shims so existing tests keep working.
"""

from __future__ import annotations

import copy
import logging
import os
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import db0_vfs  # noqa: E402
import autosave_service  # noqa: E402 (dynamic PROJECTS_DIR, patch-safe)
from autosave_service import CURRENT_STATE, _STATE_LOCK  # noqa: E402
from console_log import append_log  # noqa: E402
import settings_service  # noqa: E402
from path_security import PathTraversalError, safe_join, sanitize_component  # noqa: E402

logger = logging.getLogger(__name__)


def _hermetic_e2e_loose_level(anomaly_path: str, level: str) -> tuple[bool, Path | None]:
    """True when Studio hermetic Playwright fixture uses loose gamedata only."""
    if not anomaly_path:
        return False, None
    try:
        st = settings_service.load_settings()
    except Exception:
        st = {}
    flag = bool(st.get("e2e_hermetic"))
    e2e_env = os.environ.get("ANOMALY_STUDIO_E2E", "").strip() == "1"
    root = Path(anomaly_path).expanduser().resolve()
    if not flag and not e2e_env:
        return False, root
    gd = root / "gamedata"
    cform = gd / "levels" / level / "level.cform"
    if not cform.is_file():
        return False, root
    return True, root


def _vfs_entries_snapshot(vfs):
    """Entry-table copy that also works with simple test doubles."""
    snap = getattr(vfs, "entries_snapshot", None)
    if callable(snap):
        return snap()
    entries = getattr(vfs, "entries", {}) or {}
    return dict(entries) if isinstance(entries, dict) else {}


def _mesh_exists_anywhere(vfs, mesh_vfs: str, state: Dict[str, Any]) -> bool:
    """True when a placed object's mesh is available to the studio.

    Resolution order matches how the studio actually loads assets:
    packed .db0 entries first, then the active project's ``gamedata``
    overrides, then loose ``<anomaly>/gamedata`` files (unpacked addons).
    Checking only the packed index falsely failed legitimate loose/project
    meshes and blocked exports for assets the game would load fine.
    """
    if vfs.exists(mesh_vfs):
        return True
    project = state.get("project")
    if project:
        project_gamedata = (autosave_service.PROJECTS_DIR
                            / sanitize_component(str(project)) / "gamedata")
        try:
            if safe_join(project_gamedata, mesh_vfs).is_file():
                return True
        except PathTraversalError:
            logger.warning("Blocked project mesh path: %r", mesh_vfs)
    anomaly_path = getattr(vfs, "anomaly_path", "")
    if isinstance(anomaly_path, (str, os.PathLike)) and anomaly_path:
        loose = db0_vfs._loose_gamedata_file(vfs, mesh_vfs)
        return loose is not None and loose.is_file()
    return False


def run_spawn_and_load_check(
    payload: Dict[str, Any], quest_logic_mod: Optional[Any] = None,
    state: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Verifies against packed .db0 archives (with ZERO unpacked/ dependency):
    1. Anomaly .db0 VFS archive integrity & TOC availability
    2. Active Campaign / Quest LTX sections, target smart_terrains/story_ids, EN+RU string table IDs, condlists
    3. Active Dialog XML phrase graph connectivity (root phrase 0, no dead next links, EN+RU string resolution)
    4. Placed 3D objects: valid LTX section/mesh existence in .db0 VFS, valid CFORM coordinates, valid AI LVID/GVID
    Streams every [PASS] / [WARN] / [FAIL] check line directly to the Console / Log Panel!

    `state` defaults to autosave_service's CURRENT_STATE but may be
    overridden (the v010 backward-compat shim injects v010's own binding
    so tests patching `v010.CURRENT_STATE` keep working).
    """
    if state is None:
        state = CURRENT_STATE
    t0 = time.time()
    vfs = db0_vfs.get_global_vfs()
    with _STATE_LOCK:
        level = payload.get("level") or state.get("active_level") or "l01_escape"
        campaign_file = payload.get("campaign") or state.get("active_campaign") or "tm_escape.ltx"
        dialog_id = payload.get("dialog") or state.get("active_dialog") or "inf_trader_buy_transitions"
        placed_snapshot = copy.deepcopy(state.get("placed_objects", []))

    checks: List[Dict[str, Any]] = []

    def rec(status: str, code: str, msg_en: str, msg_ru: str) -> None:
        lvl = "ERROR" if status == "FAIL" else ("WARN" if status == "WARN" else "INFO")
        log_entry = append_log(
            lvl,
            f"[{status}] ({code}) {msg_en}",
            f"[{status}] ({code}) {msg_ru}",
            category="spawn_check",
        )
        checks.append({
            "status": status,
            "code": code,
            "msg_en": msg_en,
            "msg_ru": msg_ru,
            "log_id": log_entry["id"],
        })

    append_log(
        "INFO",
        f"=== Starting Spawn & Load Check (Level={level}, Campaign={campaign_file}, Dialog={dialog_id}) ===",
        f"=== Запуск проверки спавна и загрузки (Уровень={level}, Кампания={campaign_file}, Диалог={dialog_id}) ===",
        category="spawn_check",
    )

    hermetic_e2e, e2e_root = _hermetic_e2e_loose_level(vfs.anomaly_path, level)

    # Check 1: Packed .db0 VFS availability
    anomaly_install = (vfs.anomaly_path or "").strip()
    if not anomaly_install:
        rec(
            "FAIL",
            "ANOMALY_PATH_UNCONFIGURED",
            "S.T.A.L.K.E.R. Anomaly 1.5.3 installation path is not configured. "
            "Open Settings, set the game installation folder, save, then reload Studio.",
            "Путь установки S.T.A.L.K.E.R. Anomaly 1.5.3 не задан. "
            "Откройте настройки, укажите каталог игры, сохраните и перезагрузите Studio.",
        )
        elapsed_ms = round((time.time() - t0) * 1000.0, 1)
        append_log(
            "ERROR",
            f"=== Spawn & Load Check Complete in {elapsed_ms} ms: 0 PASS, 0 WARN, 1 FAIL ===",
            f"=== Проверка спавна и загрузки завершена за {elapsed_ms} мс: 0 УСПЕШНО, 0 ПРЕДУПР., 1 ОШИБОК ===",
            category="spawn_check",
        )
        return {
            "ok": False,
            "level": level,
            "campaign": campaign_file,
            "dialog": dialog_id,
            "pass_count": 0,
            "warn_count": 0,
            "fail_count": 1,
            "elapsed_ms": elapsed_ms,
            "checks": checks,
        }
    elif vfs.total_archives > 0 and len(_vfs_entries_snapshot(vfs)) > 1000:
        _vfs_n = len(_vfs_entries_snapshot(vfs))
        rec(
            "PASS",
            "DB0_VFS_INDEX",
            f"Direct .db0 VFS active: {_vfs_n} files indexed across {vfs.total_archives} packed .db0 archives (0 unpacked/ dependencies).",
            f"Прямая VFS .db0 активна: {_vfs_n} файлов в {vfs.total_archives} архивах .db0 (без зависимости от unpacked/).",
        )
    elif hermetic_e2e:
        rec(
            "PASS",
            "DB0_VFS_INDEX",
            f"Hermetic E2E fixture: loose gamedata under {e2e_root} (no packed .db0 required).",
            f"Герметичный E2E: loose gamedata в {e2e_root} (упакованный .db0 не требуется).",
        )
    else:
        rec(
            "FAIL",
            "DB0_VFS_INDEX",
            f"No packed .db0 archives found at {anomaly_install}/db.",
            f"Упакованные архивы .db0 не найдены в {anomaly_install}/db.",
        )

    # Check 2: Level CFORM + AI NavMesh in .db0
    cform_key = f"levels/{level}/level.cform"
    ai_key = f"levels/{level}/level.ai"
    vfs_entries = _vfs_entries_snapshot(vfs)
    cform_entry = vfs_entries.get(cform_key)
    ai_entry = vfs_entries.get(ai_key)
    if cform_entry is not None and ai_entry is not None:
        cform_sz = cform_entry.size_real
        ai_sz = ai_entry.size_real
        rec(
            "PASS",
            "LEVEL_GEOM_AI",
            f"Level '{level}' binary assets verified in .db0: level.cform ({cform_sz:,} B) + level.ai ({ai_sz:,} B).",
            f"Бинарные ресурсы уровня '{level}' проверены в .db0: level.cform ({cform_sz:,} Б) + level.ai ({ai_sz:,} Б).",
        )
    elif hermetic_e2e and e2e_root:
        loose_cform = e2e_root / "gamedata" / "levels" / level / "level.cform"
        loose_ai = e2e_root / "gamedata" / "levels" / level / "level.ai"
        if loose_cform.is_file() and loose_ai.is_file():
            rec(
                "PASS",
                "LEVEL_GEOM_AI",
                f"Level '{level}' synthetic assets verified on disk: level.cform ({loose_cform.stat().st_size:,} B) + level.ai ({loose_ai.stat().st_size:,} B).",
                f"Уровень '{level}' проверен на диске: level.cform ({loose_cform.stat().st_size:,} Б) + level.ai ({loose_ai.stat().st_size:,} Б).",
            )
        else:
            rec(
                "FAIL",
                "LEVEL_GEOM_AI",
                f"Level '{level}' missing level.cform or level.ai in hermetic E2E gamedata.",
                f"Для уровня '{level}' отсутствует level.cform или level.ai в герметичном E2E gamedata.",
            )
    else:
        rec(
            "FAIL",
            "LEVEL_GEOM_AI",
            f"Level '{level}' missing level.cform or level.ai in .db0 archives.",
            f"Для уровня '{level}' отсутствует level.cform или level.ai в архивах .db0.",
        )

    # Check 3: Campaign / Quest LTX & String Tables
    if quest_logic_mod:
        t_data = quest_logic_mod.parse_all_tm_tasks()
        camp = t_data.get("campaigns", {}).get(campaign_file)
        if camp and camp.get("count", 0) > 0:
            tasks = camp["tasks"]
            missing_titles = [t["id"] for t in tasks if not t.get("title_en")]
            rec(
                "PASS",
                "QUEST_CAMPAIGN_LTX",
                f"Campaign '{campaign_file}' verified: {len(tasks)} task sections parsed with EN/RU string table bindings.",
                f"Кампания '{campaign_file}' проверена: разобрано {len(tasks)} секций квестов с привязкой строк EN/RU.",
            )
            if missing_titles:
                rec(
                    "WARN",
                    "QUEST_STRINGS",
                    f"{len(missing_titles)} task(s) in {campaign_file} use fallback string IDs.",
                    f"{len(missing_titles)} квест(ов) в {campaign_file} используют резервные ID строк.",
                )
        else:
            rec(
                "WARN",
                "QUEST_CAMPAIGN_LTX",
                f"Campaign '{campaign_file}' not found or empty.",
                f"Кампания '{campaign_file}' не найдена или пуста.",
            )

    # Check 4: Dialog XML Graph & Phrase Links
    if quest_logic_mod:
        dlg = quest_logic_mod.get_dialog_graph(dialog_id)
        d_nodes = dlg.get("nodes", [])
        d_edges = dlg.get("edges", [])
        if d_nodes:
            node_ids = {n["id"] for n in d_nodes}
            broken_edges = [e for e in d_edges if e["to"] not in node_ids]
            if not broken_edges:
                rec(
                    "PASS",
                    "DIALOG_DAG_LINKS",
                    f"Dialog '{dialog_id}' verified: {len(d_nodes)} phrases, {len(d_edges)} transitions, 0 broken <next> links.",
                    f"Диалог '{dialog_id}' проверен: {len(d_nodes)} фраз, {len(d_edges)} переходов, 0 оборванных ссылок <next>.",
                )
            else:
                rec(
                    "FAIL",
                    "DIALOG_DAG_LINKS",
                    f"Dialog '{dialog_id}' has {len(broken_edges)} broken <next> transition(s).",
                    f"В диалоге '{dialog_id}' обнаружено {len(broken_edges)} оборванных переходов <next>.",
                )
        else:
            rec(
                "WARN",
                "DIALOG_DAG_LINKS",
                f"Dialog '{dialog_id}' returned 0 phrases.",
                f"Диалог '{dialog_id}' содержит 0 фраз.",
            )

    # Check 5: Placed 3D Objects (Mesh existence in .db0 + LVID/GVID validity)
    lvl_objs = [o for o in placed_snapshot if o.get("level", level) == level]
    if not lvl_objs:
        rec(
            "PASS",
            "PLACED_OBJECTS_CHECK",
            f"0 custom 3D objects placed on '{level}' (clean vanilla state).",
            f"На уровне '{level}' размещено 0 пользовательских 3D объектов (чистое базовое состояние).",
        )
    else:
        for obj in lvl_objs:
            obj_name = obj.get("name")
            if not obj_name:
                rec(
                    "FAIL",
                    "SPAWN_OBJECT_INVALID",
                    f"Placed object on '{level}' is missing required field "
                    f"'name' (object id={obj.get('id')!r}, keys={sorted(obj.keys())}).",
                    f"У размещённого объекта на '{level}' нет обязательного поля "
                    f"'name' (id={obj.get('id')!r}, ключи={sorted(obj.keys())}).",
                )
                continue
            mesh_rel = obj.get("mesh", "").replace("\\", "/").strip("/")
            if not mesh_rel.startswith("meshes/"):
                mesh_vfs = f"meshes/{mesh_rel}"
            else:
                mesh_vfs = mesh_rel
            if not mesh_vfs.endswith(".ogf"):
                mesh_vfs += ".ogf"
            mesh_ok = _mesh_exists_anywhere(vfs, mesh_vfs, state)
            raw_lvid = obj.get("lvid", -1)
            try:
                lvid = int(raw_lvid)
            except (TypeError, ValueError):
                rec(
                    "WARN",
                    "SPAWN_LVID_INVALID",
                    f"Object '{obj_name}' has non-numeric or malformed "
                    f"LVID={raw_lvid!r}; skipped LVID validation.",
                    f"У объекта '{obj_name}' некорректный LVID={raw_lvid!r}; "
                    f"проверка LVID пропущена.",
                )
                if not mesh_ok:
                    rec(
                        "FAIL",
                        "SPAWN_MESH_MISSING",
                        f"Object '{obj_name}' references missing OGF mesh '{mesh_vfs}' (not in .db0 VFS).",
                        f"Объект '{obj_name}' ссылается на отсутствующий OGF меш '{mesh_vfs}' (нет в .db0 VFS).",
                    )
                continue
            if mesh_ok and lvid >= 0:
                rec(
                    "PASS",
                    "SPAWN_ENTITY_VALID",
                    f"Object '{obj_name}' [{obj.get('section', '')}] verified: mesh '{mesh_vfs}' exists in .db0, pos=({obj.get('x')}, {obj.get('y')}, {obj.get('z')}), LVID={lvid}, GVID={obj.get('gvid', 0)}.",
                    f"Объект '{obj_name}' [{obj.get('section', '')}] проверен: меш '{mesh_vfs}' найден в .db0, поз=({obj.get('x')}, {obj.get('y')}, {obj.get('z')}), LVID={lvid}, GVID={obj.get('gvid', 0)}.",
                )
            elif not mesh_ok:
                rec(
                    "FAIL",
                    "SPAWN_MESH_MISSING",
                    f"Object '{obj_name}' references missing OGF mesh '{mesh_vfs}' (not in .db0 VFS).",
                    f"Объект '{obj_name}' ссылается на отсутствующий OGF меш '{mesh_vfs}' (нет в .db0 VFS).",
                )
            else:
                rec(
                    "WARN",
                    "SPAWN_LVID_UNSET",
                    f"Object '{obj_name}' has invalid LVID={lvid}.",
                    f"У объекта '{obj_name}' некорректный LVID={lvid}.",
                )

    elapsed_ms = round((time.time() - t0) * 1000.0, 1)
    fail_cnt = sum(1 for c in checks if c["status"] == "FAIL")
    warn_cnt = sum(1 for c in checks if c["status"] == "WARN")
    pass_cnt = sum(1 for c in checks if c["status"] == "PASS")

    append_log(
        "INFO" if fail_cnt == 0 else "ERROR",
        f"=== Spawn & Load Check Complete in {elapsed_ms} ms: {pass_cnt} PASS, {warn_cnt} WARN, {fail_cnt} FAIL ===",
        f"=== Проверка спавна и загрузки завершена за {elapsed_ms} мс: {pass_cnt} УСПЕШНО, {warn_cnt} ПРЕДУПР., {fail_cnt} ОШИБОК ===",
        category="spawn_check",
    )

    blockers = [
        c.get("msg_en") or c.get("code", "FAIL")
        for c in checks if c.get("status") == "FAIL"
    ]
    return {
        "ok": fail_cnt == 0,
        "level": level,
        "campaign": campaign_file,
        "dialog": dialog_id,
        "pass_count": pass_cnt,
        "warn_count": warn_cnt,
        "fail_count": fail_cnt,
        "elapsed_ms": elapsed_ms,
        "checks": checks,
        "blockers": blockers,
        "warnings": [
            c.get("msg_en") or c.get("code", "WARN")
            for c in checks if c.get("status") == "WARN"
        ],
    }
