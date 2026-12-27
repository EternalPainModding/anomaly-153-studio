#!/usr/bin/env python3
"""GVID, quest-pickup and ALAO Lua checks (stages 1, 6, 7)."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple, Union

from parser_caps import glob_capped, read_text_capped
from xray_typechecker_index import (
    _load_gvid_index,
    _resolve_gamedata_dir,
    _resolve_level_name,
)
from xray_typechecker_lua_source import (
    _strip_lua_comments,
    _strip_lua_comments_and_strings,
)


def gvid_check(gamedata_dir: Union[str, Path], level_name: str = "l01_escape") -> Dict[str, Any]:
    gd_dir = _resolve_gamedata_dir(gamedata_dir)
    idx = _load_gvid_index()
    ranges = idx["by_level_ranges"]
    sets = idx["by_level_sets"]
    gvid_to_level = idx["gvid_to_level"]

    resolved_lvl = _resolve_level_name(level_name, ranges)
    # The bundled index only covers the base-game levels.  For a level
    # it does not know (e.g. New Levels' promzona, GVID 5345-5559 in
    # its all.spawn game graph) the old fallback range 0..65535 made
    # every GVID "valid" -- a fake pass.  Honest behaviour instead:
    # a GVID that belongs to a *known* other level is an error, a
    # GVID unknown to the index is reported as unverifiable (warning),
    # never silently validated.
    level_known = resolved_lvl in sets
    lvl_range = ranges.get(resolved_lvl, (0, 65535))
    valid_set = sets.get(resolved_lvl, set())

    errors: List[str] = []
    warnings: List[str] = []
    checked_gvids: List[Dict[str, Any]] = []
    unverifiable_gvids: Set[int] = set()

    def _classify(gval: int) -> bool:
        if level_known:
            return gval in valid_set
        if gval in gvid_to_level:
            return False
        unverifiable_gvids.add(gval)
        return True

    # 1a. Check gamedata/scripts/*.script
    scripts_dir = gd_dir / "scripts"
    if scripts_dir.is_dir():
        rx_kv_gvid = re.compile(r"\b(?:gvid|game_vertex_id|graph_id)\s*=\s*(\d+)\b", re.I)
        rx_alife_create = re.compile(
            r"(?:alife_create|alife\(\)\s*:\s*create)\s*\(\s*[^,]+,\s*vector\(\)\s*:\s*set\([^)]*\)\s*,\s*\d+\s*,\s*(\d+)\s*\)"
        )
        for sf in glob_capped(scripts_dir, "*.script"):
            raw = (read_text_capped(sf, encoding="utf-8") or "")
            clean = _strip_lua_comments(raw)
            for lineno, line in enumerate(clean.splitlines(), start=1):
                found_in_line: List[int] = []
                for m in rx_kv_gvid.finditer(line):
                    found_in_line.append(int(m.group(1)))
                for m in rx_alife_create.finditer(line):
                    val = int(m.group(1))
                    if val not in found_in_line:
                        found_in_line.append(val)
                for gval in found_in_line:
                    actual_lvl = gvid_to_level.get(gval, "unknown")
                    is_valid = _classify(gval)
                    checked_gvids.append({
                        "file": f"scripts/{sf.name}",
                        "line": lineno,
                        "gvid": gval,
                        "ok": is_valid,
                        "actual_level": actual_lvl,
                    })
                    if not is_valid:
                        errors.append(
                            f"[gvid_check] scripts/{sf.name}:{lineno}: Invalid GVID {gval} "
                            f"(belongs to level '{actual_lvl}', not '{resolved_lvl}')."
                        )

    # 1b. Check gamedata/configs/**/*.ltx
    configs_dir = gd_dir / "configs"
    if configs_dir.is_dir():
        rx_ltx_gvid = re.compile(r"^\s*(?:game_vertex_id|gvid|graph_id)\s*=\s*(\d+)\b", re.I)
        for lf in glob_capped(configs_dir, "*.ltx", recursive=True):
            raw = (read_text_capped(lf, encoding="cp1251") or "")
            rel_path = lf.relative_to(gd_dir)
            for lineno, line in enumerate(raw.splitlines(), start=1):
                code_part = line.split(";", 1)[0]
                m = rx_ltx_gvid.search(code_part)
                if m:
                    gval = int(m.group(1))
                    actual_lvl = gvid_to_level.get(gval, "unknown")
                    is_valid = _classify(gval)
                    checked_gvids.append({
                        "file": str(rel_path),
                        "line": lineno,
                        "gvid": gval,
                        "ok": is_valid,
                        "actual_level": actual_lvl,
                    })
                    if not is_valid:
                        errors.append(
                            f"[gvid_check] {rel_path}:{lineno}: Invalid GVID {gval} "
                            f"(belongs to level '{actual_lvl}', not '{resolved_lvl}')."
                        )

    if unverifiable_gvids:
        warnings.append(
            f"[gvid_check] Level '{resolved_lvl}' is not in the bundled "
            f"game-graph index (base levels only); GVID(s) "
            f"{sorted(unverifiable_gvids)} could not be verified against "
            f"a graph -- check them against the level's all.spawn "
            f"(Paket B parser) instead of trusting this check."
        )
    return {
        "id": "gvid_check",
        "name": "Check 1: Game Graph GVID Range Verification",
        "ok": len(errors) == 0,
        "status": "passed" if not errors else "failed",
        "level": resolved_lvl,
        "level_known": level_known,
        "valid_gvid_range": [lvl_range[0], lvl_range[1]] if level_known else None,
        "checked_count": len(checked_gvids),
        "checked_gvids": checked_gvids,
        "errors": errors,
        "warnings": warnings,
    }


def pickup_callback_check(gamedata_dir: Union[str, Path], level_name: str = "l01_escape") -> Dict[str, Any]:
    gd_dir = _resolve_gamedata_dir(gamedata_dir)
    scripts_dir = gd_dir / "scripts"

    errors: List[str] = []
    warnings: List[str] = []
    script_reports: List[Dict[str, Any]] = []

    has_any_item_take = False
    has_any_story_reg = False
    script_files = glob_capped(scripts_dir, "*.script") if scripts_dir.is_dir() else []

    for sf in script_files:
        clean = _strip_lua_comments((read_text_capped(sf, encoding="utf-8") or ""))
        has_take = "actor_on_item_take" in clean
        has_story_reg = bool(re.search(r"story_objects\s*\.\s*register", clean))
        spawns_entities = bool(re.search(r"\b(?:alife_create|alife\(\)\s*:\s*create)\s*\(", clean))

        if has_take:
            has_any_item_take = True
        if has_story_reg:
            has_any_story_reg = True

        script_reports.append({
            "script": f"scripts/{sf.name}",
            "has_actor_on_item_take": has_take,
            "has_story_objects_register": has_story_reg,
            "spawns_entities": spawns_entities,
        })

    if script_files:
        if not has_any_item_take:
            errors.append(
                "[pickup_callback_check] No script in 'gamedata/scripts/*.script' registers "
                "'actor_on_item_take' (required so quest item pickups advance immediately, "
                "independent of level)."
            )
        if not has_any_story_reg:
            errors.append(
                "[pickup_callback_check] No script in 'gamedata/scripts/*.script' uses "
                "'story_objects.register' (required for reliable story-id registration "
                "of spawned quest objects)."
            )

    return {
        "id": "pickup_callback_check",
        "name": "Check 6: Quest Item Pickup Callback (actor_on_item_take & story_objects.register)",
        "ok": len(errors) == 0,
        "status": "passed" if not errors else "failed",
        "has_actor_on_item_take": has_any_item_take,
        "has_story_objects_register": has_any_story_reg,
        "scripts": script_reports,
        "errors": errors,
        "warnings": warnings,
    }


def alao_lua_check(gamedata_dir: Union[str, Path], level_name: str = "l01_escape") -> Dict[str, Any]:
    gd_dir = _resolve_gamedata_dir(gamedata_dir)
    scripts_dir = gd_dir / "scripts"

    errors: List[str] = []
    warnings: List[str] = []
    file_results: List[Dict[str, Any]] = []

    if scripts_dir.is_dir():
        for sf in glob_capped(scripts_dir, "*.script"):
            raw = (read_text_capped(sf, encoding="utf-8") or "")
            clean_code = _strip_lua_comments(raw)
            structural = _strip_lua_comments_and_strings(raw)

            file_errs: List[str] = []
            file_warns: List[str] = []

            # 7a. Bracket / Parenthesis / Brace balance
            pairs = {")": "(", "}": "{", "]": "["}
            openers = set(pairs.values())
            stack: List[Tuple[str, int]] = []
            for lineno, line in enumerate(structural.splitlines(), start=1):
                for ch in line:
                    if ch in openers:
                        stack.append((ch, lineno))
                    elif ch in pairs:
                        if not stack or stack[-1][0] != pairs[ch]:
                            file_errs.append(
                                f"[alao_lua_check] scripts/{sf.name}:{lineno}: Unbalanced bracket '{ch}'."
                            )
                        else:
                            stack.pop()
            for op_ch, op_line in stack:
                file_errs.append(
                    f"[alao_lua_check] scripts/{sf.name}:{op_line}: Unclosed bracket '{op_ch}'."
                )

            # 7b. Lua block keyword balance (function / if / do / repeat vs end / until)
            # In Lua: `function`, `if ... then`, `do` (standalone or in while/for ... do) each close with `end`;
            # `repeat` closes with `until`.
            tokens = re.findall(r"\b(?:function|if|do|repeat|end|until)\b", structural)
            open_blocks = 0
            repeat_blocks = 0
            for tok in tokens:
                if tok in {"function", "if", "do"}:
                    open_blocks += 1
                elif tok == "end":
                    open_blocks -= 1
                elif tok == "repeat":
                    repeat_blocks += 1
                elif tok == "until":
                    repeat_blocks -= 1

            if open_blocks != 0:
                file_errs.append(
                    f"[alao_lua_check] scripts/{sf.name}: Lua block imbalance "
                    f"(function/if/do vs end difference = {open_blocks:+d})."
                )
            if repeat_blocks != 0:
                file_errs.append(
                    f"[alao_lua_check] scripts/{sf.name}: Lua repeat/until imbalance "
                    f"(difference = {repeat_blocks:+d})."
                )

            # 7c. db.actor caching check
            db_actor_hits = len(re.findall(r"\bdb\.actor\b", clean_code))
            has_local_actor_cache = bool(
                re.search(r"\blocal\s+[A-Za-z_][A-Za-z0-9_]*\s*=\s*db\.actor\b", clean_code)
            )
            if db_actor_hits > 2 and not has_local_actor_cache:
                file_warns.append(
                    f"[alao_lua_check] scripts/{sf.name}: 'db.actor' is used {db_actor_hits} times "
                    "without local caching ('local actor = db.actor') (ALAO performance hint)."
                )

            # 7d. table.insert check
            table_insert_hits = len(re.findall(r"\btable\.insert\s*\(", clean_code))
            if table_insert_hits > 0:
                file_warns.append(
                    f"[alao_lua_check] scripts/{sf.name}: 'table.insert' is used {table_insert_hits} times "
                    "(ALAO recommendation: use 't[#t + 1] = v' for faster LuaJIT access)."
                )

            errors.extend(file_errs)
            warnings.extend(file_warns)
            file_results.append({
                "script": f"scripts/{sf.name}",
                "ok": len(file_errs) == 0,
                "db_actor_count": db_actor_hits,
                "has_local_actor_cache": has_local_actor_cache,
                "table_insert_count": table_insert_hits,
                "errors": file_errs,
                "warnings": file_warns,
            })

    return {
        "id": "alao_lua_check",
        "name": "Check 7: ALAO Static Lua Check (Syntax Balance, db.actor Caching, table.insert)",
        "ok": len(errors) == 0,
        "status": "passed" if not errors else "failed",
        "files": file_results,
        "errors": errors,
        "warnings": warnings,
    }

