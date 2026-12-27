#!/usr/bin/env python3
"""Dialog XML, Lua callback and string-table checks (stages 2-4)."""
from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple, Union

from parser_caps import (
    MAX_INCLUDE_DEPTH,
    glob_capped,
    read_text_capped,
    strip_xml_comments,
)
from xray_typechecker_index import (
    UNPACKED_CONFIGS_DIR,
    UNPACKED_SCRIPTS_DIR,
    _contained,
    _level_short_name,
    _load_vanilla_eng_string_ids,
    _resolve_gamedata_dir,
)
from xray_typechecker_lua_source import (
    _script_has_function,
    _strip_lua_comments,
)
from path_security import sanitize_component

logger = logging.getLogger(__name__)


def _collect_dialogs_from_xml_with_includes(
    xml_path: Path,
    gd_configs: Path,
    visited: Optional[Set[Path]] = None,
    depth: int = 0,
) -> Tuple[Set[str], List[str]]:
    if visited is None:
        visited = set()
    if depth > MAX_INCLUDE_DEPTH:
        return set(), [f"{xml_path.name} -> #include chain deeper than {MAX_INCLUDE_DEPTH} (parser cap)"]
    resolved = xml_path.resolve()
    if resolved in visited or not xml_path.is_file():
        return set(), []
    visited.add(resolved)

    raw = read_text_capped(xml_path, encoding="cp1251")
    if raw is None:
        return set(), [f"{xml_path.name} -> file too large or unreadable (parser cap)"]
    raw_no_comments = strip_xml_comments(raw)

    dialog_ids = set(
        m.strip()
        for m in re.findall(r'<dialog\s+id\s*=\s*["\']([^"\']+)["\']', raw_no_comments)
    )
    missing_includes: List[str] = []

    # Resolve #include "gameplay\..." or #include "gameplay/..."
    for inc in re.findall(r'#include\s+"([^"]+)"', raw_no_comments):
        inc_rel = inc.replace("\\", "/").lstrip("/")
        cand_mod = _contained(gd_configs, inc_rel)
        cand_unpacked = _contained(UNPACKED_CONFIGS_DIR, inc_rel)
        if cand_mod is not None and cand_mod.is_file():
            sub_ids, sub_missing = _collect_dialogs_from_xml_with_includes(cand_mod, gd_configs, visited, depth + 1)
            dialog_ids.update(sub_ids)
            missing_includes.extend(sub_missing)
        elif cand_unpacked is not None and cand_unpacked.is_file():
            sub_ids, sub_missing = _collect_dialogs_from_xml_with_includes(cand_unpacked, gd_configs, visited, depth + 1)
            dialog_ids.update(sub_ids)
            missing_includes.extend(sub_missing)
        else:
            missing_includes.append(f"{xml_path.name} -> #include \"{inc}\" (file does not exist)")

    return dialog_ids, missing_includes


def dialog_xml_include_check(gamedata_dir: Union[str, Path], level_name: str = "l01_escape") -> Dict[str, Any]:
    gd_dir = _resolve_gamedata_dir(gamedata_dir)
    scripts_dir = gd_dir / "scripts"
    gd_configs = gd_dir / "configs"
    gp_dir = gd_configs / "gameplay"

    errors: List[str] = []
    warnings: List[str] = []
    registered_dialogs: List[Dict[str, Any]] = []

    # 2a. Extract all dialog_list:add("...") in scripts
    if scripts_dir.is_dir():
        rx_add = re.compile(r'dialog_list\s*:\s*add\s*\(\s*["\']([^"\']+)["\']\s*\)')
        for sf in glob_capped(scripts_dir, "*.script"):
            clean = _strip_lua_comments((read_text_capped(sf, encoding="utf-8") or ""))
            has_hook = "on_specific_character_dialog_list" in clean
            for lineno, line in enumerate(clean.splitlines(), start=1):
                for m in rx_add.finditer(line):
                    registered_dialogs.append({
                        "dialog_id": m.group(1),
                        "script": f"scripts/{sf.name}",
                        "line": lineno,
                        "in_character_dialog_hook": has_hook,
                    })

    short_lvl = _level_short_name(level_name)
    safe_level = sanitize_component(str(level_name), fallback="l01_escape")
    primary_xml_names = [f"dialogs_{short_lvl}.xml"]
    if f"dialogs_{safe_level}.xml" not in primary_xml_names:
        primary_xml_names.append(f"dialogs_{safe_level}.xml")

    reachable_ids: Set[str] = set()
    all_mod_gp_ids: Dict[str, str] = {}

    if gp_dir.is_dir():
        for xf in glob_capped(gp_dir, "*.xml"):
            raw_nc = strip_xml_comments((read_text_capped(xf, encoding="cp1251") or ""))
            for did in re.findall(r'<dialog\s+id\s*=\s*["\']([^"\']+)["\']', raw_nc):
                all_mod_gp_ids[did.strip()] = xf.name

        # Collect only from official engine entrypoints: dialogs_<short_lvl>.xml, dialogs_<level_name>.xml, dialogs.xml
        found_primary = False
        for px_name in primary_xml_names + ["dialogs.xml"]:
            px_mod = gp_dir / px_name
            if px_mod.is_file():
                if px_name in primary_xml_names:
                    found_primary = True
                ids, miss_inc = _collect_dialogs_from_xml_with_includes(px_mod, gd_configs)
                reachable_ids.update(ids)
                for mi in miss_inc:
                    errors.append(f"[dialog_xml_include_check] Missing #include file in {mi}")

        if not found_primary and registered_dialogs:
            errors.append(
                f"[dialog_xml_include_check] '{primary_xml_names[0]}' is missing in "
                f"'gamedata/configs/gameplay/' "
                f"(CXML_IdToIndex<CPhraseDialog>::GetById requires dialogs_{short_lvl}.xml "
                "including #include chain)."
            )

    # Also collect vanilla unpacked dialog IDs for dialogs_<short_lvl>.xml
    vanilla_ids: Set[str] = set()
    if UNPACKED_CONFIGS_DIR.is_dir():
        unp_gp = UNPACKED_CONFIGS_DIR / "gameplay"
        if unp_gp.is_dir():
            for xf in glob_capped(unp_gp, "dialogs*.xml"):
                raw_nc = strip_xml_comments((read_text_capped(xf, encoding="cp1251") or ""))
                for did in re.findall(r'<dialog\s+id\s*=\s*["\']([^"\']+)["\']', raw_nc):
                    vanilla_ids.add(did.strip())

    for reg in registered_dialogs:
        did = reg["dialog_id"]
        if did in reachable_ids or did in vanilla_ids:
            reg["ok"] = True
        elif did in all_mod_gp_ids:
            reg["ok"] = False
            errors.append(
                f"[dialog_xml_include_check] Dialog '{did}' (from {reg['script']}:{reg['line']}) "
                f"is defined in '{all_mod_gp_ids[did]}' but is NOT reachable via "
                f"'gamedata/configs/gameplay/{primary_xml_names[0]}' (or #include) -> "
                "engine crash in CXML_IdToIndex<CPhraseDialog>::GetById!"
            )
        else:
            reg["ok"] = False
            errors.append(
                f"[dialog_xml_include_check] Dialog '{did}' (registered in "
                f"{reg['script']}:{reg['line']}) was not found in any "
                f"gamedata/configs/gameplay/dialogs_{short_lvl}.xml -> "
                "engine crash in CXML_IdToIndex<CPhraseDialog>::GetById!"
            )

    return {
        "id": "dialog_xml_include_check",
        "name": "Check 2: Dialog XML & #include Reachability (CXML_IdToIndex<CPhraseDialog>::GetById)",
        "ok": len(errors) == 0,
        "status": "passed" if not errors else "failed",
        "expected_dialog_xml": f"gamedata/configs/gameplay/{primary_xml_names[0]}",
        "registered_dialogs": registered_dialogs,
        "reachable_dialog_ids": sorted(reachable_ids),
        "errors": errors,
        "warnings": warnings,
    }


def lua_callback_check(gamedata_dir: Union[str, Path], level_name: str = "l01_escape") -> Dict[str, Any]:
    gd_dir = _resolve_gamedata_dir(gamedata_dir)
    gp_dir = gd_dir / "configs" / "gameplay"
    scripts_dir = gd_dir / "scripts"

    errors: List[str] = []
    warnings: List[str] = []
    checked_callbacks: List[Dict[str, Any]] = []

    if gp_dir.is_dir():
        rx_tag = re.compile(r"<(action|precondition)>\s*([^<]+?)\s*</\1>", re.I)
        for xf in glob_capped(gp_dir, "*.xml", recursive=True):
            raw_nc = strip_xml_comments((read_text_capped(xf, encoding="cp1251") or ""))
            rel_xml = xf.relative_to(gd_dir)
            for m in rx_tag.finditer(raw_nc):
                tag_type = m.group(1).lower()
                raw_refs = [r.strip() for r in m.group(2).split(";") if r.strip()]
                for ref in raw_refs:
                    if "." not in ref:
                        continue
                    mod_name, func_name = ref.split(".", 1)
                    mod_name = mod_name.strip()
                    func_name = func_name.strip()
                    if not mod_name or not func_name:
                        continue

                    mod_script = _contained(scripts_dir, f"{mod_name}.script")
                    unp_script = _contained(UNPACKED_SCRIPTS_DIR, f"{mod_name}.script")

                    found_in_mod = (
                        _script_has_function(mod_script, func_name, mod_name)
                        if mod_script is not None else False
                    )
                    found_in_vanilla = (
                        False if found_in_mod or unp_script is None
                        else _script_has_function(unp_script, func_name, mod_name)
                    )
                    ok = found_in_mod or found_in_vanilla

                    checked_callbacks.append({
                        "xml": str(rel_xml),
                        "tag": tag_type,
                        "reference": f"{mod_name}.{func_name}",
                        "found_in_mod": found_in_mod,
                        "found_in_vanilla": found_in_vanilla,
                        "ok": ok,
                    })

                    if not ok:
                        if not (mod_script and mod_script.is_file()) and not (unp_script and unp_script.is_file()):
                            errors.append(
                                f"[lua_callback_check] {rel_xml}: <{tag_type}>{mod_name}.{func_name}</{tag_type}> "
                                f"references missing script 'gamedata/scripts/{mod_name}.script'."
                            )
                        else:
                            errors.append(
                                f"[lua_callback_check] {rel_xml}: <{tag_type}>{mod_name}.{func_name}</{tag_type}> "
                                f"references missing function 'function {func_name}(' in '{mod_name}.script'."
                            )

    return {
        "id": "lua_callback_check",
        "name": "Check 3: Dialog XML <action> & <precondition> Lua Callback Verification",
        "ok": len(errors) == 0,
        "status": "passed" if not errors else "failed",
        "checked_count": len(checked_callbacks),
        "checked_callbacks": checked_callbacks,
        "errors": errors,
        "warnings": warnings,
    }


def _extract_ltx_string_ids(raw_val: str) -> List[str]:
    """Extracts candidate string-table IDs from an LTX value (stripping `{...}` condlists)."""
    val = re.sub(r"\{[^}]*\}", " ", raw_val)
    val = re.sub(r"%[^%]*%", " ", val)
    tokens: List[str] = []
    for part in val.split(","):
        tok = part.strip().strip('"').strip("'")
        if not tok:
            continue
        if tok.lower() in {"nil", "none", "true", "false"}:
            continue
        if re.fullmatch(r"[-+]?\d+(?:\.\d+)?", tok):
            continue
        # Only treat single-token identifiers (no spaces) as string table IDs
        if re.fullmatch(r"[A-Za-z0-9_.\-]+", tok):
            tokens.append(tok)
    return tokens


def string_table_check(gamedata_dir: Union[str, Path], level_name: str = "l01_escape") -> Dict[str, Any]:
    gd_dir = _resolve_gamedata_dir(gamedata_dir)
    configs_dir = gd_dir / "configs"
    eng_dir = configs_dir / "text" / "eng"
    gp_dir = configs_dir / "gameplay"

    errors: List[str] = []
    warnings: List[str] = []

    mod_string_ids: Set[str] = set()
    rx_str_id = re.compile(r'<string\s+id\s*=\s*["\']([^"\']+)["\']')
    if eng_dir.is_dir():
        for xf in glob_capped(eng_dir, "*.xml"):
            raw_nc = strip_xml_comments((read_text_capped(xf, encoding="cp1251") or ""))
            mod_string_ids.update(m.strip() for m in rx_str_id.findall(raw_nc))

    vanilla_string_ids = _load_vanilla_eng_string_ids()

    referenced_ids: List[Dict[str, Any]] = []

    # 4a. Collect <text>...</text> in Dialog XMLs (gamedata/configs/gameplay/**/*.xml)
    if gp_dir.is_dir():
        rx_text = re.compile(r"<text>\s*([^<]+?)\s*</text>", re.I)
        for xf in glob_capped(gp_dir, "*.xml", recursive=True):
            raw_nc = strip_xml_comments((read_text_capped(xf, encoding="cp1251") or ""))
            rel_xml = xf.relative_to(gd_dir)
            for m in rx_text.finditer(raw_nc):
                tid = m.group(1).strip()
                if not tid:
                    continue
                in_mod = tid in mod_string_ids
                in_vanilla = tid in vanilla_string_ids
                ok = in_mod or in_vanilla
                referenced_ids.append({
                    "source": str(rel_xml),
                    "kind": "dialog_text",
                    "string_id": tid,
                    "in_mod_eng": in_mod,
                    "in_vanilla_eng": in_vanilla,
                    "ok": ok,
                })
                if not ok:
                    errors.append(
                        f"[string_table_check] {rel_xml}: <text>{tid}</text> is missing from "
                        f"'gamedata/configs/text/eng/*.xml'."
                    )

    # 4b. Collect title, descr, inv_name, inv_name_short, description in gamedata/configs/**/*.ltx
    if configs_dir.is_dir():
        rx_ltx_key = re.compile(r"^\s*(title|descr|inv_name|inv_name_short|description)\s*=\s*(.+)$", re.I)
        for lf in glob_capped(configs_dir, "*.ltx", recursive=True):
            raw = (read_text_capped(lf, encoding="cp1251") or "")
            rel_ltx = lf.relative_to(gd_dir)
            for lineno, line in enumerate(raw.splitlines(), start=1):
                code_part = line.split(";", 1)[0].strip()
                m = rx_ltx_key.match(code_part)
                if not m:
                    continue
                key_name = m.group(1).lower()
                for sid in _extract_ltx_string_ids(m.group(2)):
                    in_mod = sid in mod_string_ids
                    in_vanilla = sid in vanilla_string_ids
                    ok = in_mod or in_vanilla
                    referenced_ids.append({
                        "source": f"{rel_ltx}:{lineno}",
                        "kind": f"ltx_{key_name}",
                        "string_id": sid,
                        "in_mod_eng": in_mod,
                        "in_vanilla_eng": in_vanilla,
                        "ok": ok,
                    })
                    if not ok:
                        errors.append(
                            f"[string_table_check] {rel_ltx}:{lineno} ({key_name} = {sid}): "
                            f"String-ID '{sid}' is missing from 'gamedata/configs/text/eng/*.xml'."
                        )

    return {
        "id": "string_table_check",
        "name": "Check 4: String Table ID Verification (Dialog XMLs & LTX -> text/eng/*.xml)",
        "ok": len(errors) == 0,
        "status": "passed" if not errors else "failed",
        "mod_eng_string_count": len(mod_string_ids),
        "referenced_count": len(referenced_ids),
        "referenced_ids": referenced_ids,
        "errors": errors,
        "warnings": warnings,
    }

