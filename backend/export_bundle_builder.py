"""Bundle orchestrator: write spawn scripts, quest items and LTX overrides
into a staged gamedata tree and return the export report.  Live
implementation behind ``export_bundle.bundle_into_gamedata`` (the facade
re-exports it for existing callers).
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List

from atomic_io import atomic_copy_file, atomic_write_bytes
from text_encoding import TextEncodingError, write_cp1251_files
from export_db0 import (
    _nonempty_xml_string_text,
    append_string_table_xml_lines,
    is_exportable_string_id,
)
from export_diagnostics import _error, _warn
from ltx_overrides import collect_ltx_overrides
from path_security import PathTraversalError, safe_join
from quest_items import collect_quest_items
from spawn_overrides import collect_spawn_overrides, render_spawn_override_lua


def bundle_into_gamedata(root: Path, project: str,
                         gd_dir: Path) -> Dict[str, Any]:
    """Write spawn-override script + quest items into *gd_dir*.

    Returns a report with counts, warnings, errors and the list of
    written gamedata-relative files.  Errors mean the export gate
    must block (unless force)."""
    root, gd_dir = Path(root), Path(gd_dir)
    warnings: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    written: List[str] = []

    spawns = collect_spawn_overrides(root, project)
    warnings.extend(spawns["warnings"])
    errors.extend(spawns["errors"])
    spawn_count = sum(
        len(d["added"]) + len(d["changed"])
        for d in spawns["levels"].values())
    if spawn_count:
        slug = re.sub(r"[^a-z0-9_]", "_", project.lower()).strip("_") or "default"
        rel = f"scripts/mod_studio_spawn_overrides_{slug}.script"
        target = safe_join(gd_dir, rel)
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            write_cp1251_files(
                {target: render_spawn_override_lua(spawns["levels"], project)},
                context="spawn override Lua")
        except TextEncodingError as exc:
            errors.append(_error("EXPORT_ENCODING_NOT_REPRESENTABLE", str(exc)))
        else:
            written.append(rel)
    quest_items = collect_quest_items(root, project)
    warnings.extend(quest_items["warnings"])
    errors.extend(quest_items["errors"])
    items = quest_items["items"]
    missing_meshes: List[str] = []
    if items:
        import quest_item_cloner_service as cloner
        ltx_blocks, dltx_blocks = [], []
        strings: Dict[str, Dict[str, str]] = {"eng": {}, "rus": {}}
        for item in items:
            try:
                ltx_blocks.append(item.get("ltx_block")
                                  or cloner._render_item_ltx_block(item))
                dltx_blocks.append(item.get("dltx_block")
                                   or cloner._render_item_dltx_block(item))
            except Exception as exc:
                errors.append(_error(
                    "QUEST_ITEM_RENDER_FAILED",
                    f"Quest item '{item.get('section_id')}' could not "
                    f"be rendered ({type(exc).__name__}: {exc})"))
                continue
            for lang, name_key, descr_key in (
                    ("eng", "name_en", "descr_en"),
                    ("rus", "name_ru", "descr_ru")):
                # String ids must be non-blank: an id that is only
                # whitespace would emit a crash-inducing <text> node
                # (the writer's id fallback would reuse the blank id).
                inv_name_id = str(item.get("inv_name") or "").strip()
                if is_exportable_string_id(inv_name_id):
                    strings[lang][inv_name_id] = str(
                        item.get(name_key) or item.get("name_en")
                        or item.get("section_id") or "")
                description_id = str(item.get("description") or "").strip()
                if is_exportable_string_id(description_id):
                    strings[lang][description_id] = str(
                        item.get(descr_key) or item.get("descr_en") or "")
            mesh_rel = str(item.get("mesh_rel_posix")
                           or item.get("visual") or "").replace("\\", "/").lstrip("/")
            if mesh_rel:
                try:
                    src = safe_join(root / ".studio_cache" / "vfs_mount"
                                    / "meshes", mesh_rel)
                    dst = safe_join(gd_dir / "meshes", mesh_rel)
                except PathTraversalError:
                    warnings.append(_warn(
                        "QUEST_ITEM_MESH_TRAVERSAL",
                        f"Quest item '{item.get('section_id')}' mesh "
                        f"path {mesh_rel!r} escapes the meshes dir; skipped"))
                    continue
                if src.is_file():
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    atomic_copy_file(src, dst)
                    written.append(f"meshes/{mesh_rel}")
                else:
                    missing_meshes.append(mesh_rel)
        if missing_meshes:
            warnings.append(_warn(
                "QUEST_ITEM_MESH_NOT_BUNDLED",
                "Quest item mesh(es) not copied (not materialized in "
                "the VFS mount; the vanilla visual from the game "
                "archives is used): " + ", ".join(sorted(set(missing_meshes)))))
        header = ("; Anomaly Studio custom quest items "
                  f"(project: {project})\n\n")
        payloads = {}
        if ltx_blocks:
            payloads["configs/items/items/items_studio_custom.ltx"] = (
                header + "\n\n".join(ltx_blocks) + "\n")
        if dltx_blocks:
            payloads["configs/mod_system_studio_quest_items.ltx"] = (
                header + "\n\n".join(dltx_blocks) + "\n")
        for lang in ("eng", "rus"):
            if not strings[lang]:
                continue
            xml_lines = ['<?xml version="1.0" encoding="windows-1251" ?>',
                         "<string_table>"]
            for sid, text in sorted(strings[lang].items()):
                # Never emit an empty <text> (X-Ray 1.5.3 crash):
                # fall back to the string id when the localized text is blank.
                safe_text = _nonempty_xml_string_text(text, sid)
                append_string_table_xml_lines(xml_lines, sid, safe_text)
            xml_lines.append("</string_table>")
            payloads[f"configs/text/{lang}/st_studio_quest_items.xml"] = \
                "\n".join(xml_lines)
        try:
            write_cp1251_files(
                {safe_join(gd_dir, rel): text
                 for rel, text in payloads.items()},
                context="quest item export")
        except TextEncodingError as exc:
            errors.append(_error("EXPORT_ENCODING_NOT_REPRESENTABLE", str(exc)))
        else:
            written.extend(payloads)
    # LTX-editor overrides (Paket U): the explicit edit ships at its real
    # gamedata path in both export routes (.db0 and MO2 zip share the
    # bundle); it wins over a generated file and the overwrite is a loud
    # warning -- never silent either way.
    ltx = collect_ltx_overrides(root, project)
    warnings.extend(ltx["warnings"])
    errors.extend(ltx["errors"])
    ltx_files: List[str] = []
    if not ltx["errors"]:
        for entry in ltx["files"]:
            rel = f"configs/{entry['path']}"
            target = safe_join(gd_dir, rel)
            data = entry["_src"].read_bytes()
            if target.is_file() and target.read_bytes() != data:
                warnings.append(_warn(
                    "LTX_OVERRIDE_OVERWRITES_GENERATED",
                    f"LTX override '{entry['path']}' overwrites a "
                    f"different generated/existing '{rel}' in the "
                    "export; your LTX-editor version ships. Rename "
                    "or remove the override if that is not intended"))
            target.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_bytes(target, data)
            written.append(rel)
            ltx_files.append(rel)

    return {
        "ltx_override_count": len(ltx_files),
        "ltx_override_files": ltx_files,
        "spawn_override_levels": {
            lvl: {"added": len(d["added"]), "changed": len(d["changed"]),
                  "deleted": len(d["deleted"]), "total": d["total"]}
            for lvl, d in spawns["levels"].items()},
        "spawn_override_count": spawn_count,
        "quest_item_count": len(items),
        "quest_item_sections": [str(i.get("section_id")) for i in items],
        "missing_meshes": sorted(set(missing_meshes)),
        "written_files": written,
        "warnings": warnings,
        "errors": errors,
    }
