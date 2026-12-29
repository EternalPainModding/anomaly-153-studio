"""Gamedata bundling for cloned custom quest items.

Extracted from ``quest_item_cloner_service.py``: writes the combined
LTX/DLTX sections and copies each item's .ogf mesh into the target
gamedata tree.  The monolith facade re-exports this function.
"""
from __future__ import annotations

import logging

from atomic_io import atomic_copy_file, atomic_write_bytes  # noqa: E402
from text_encoding import TextEncodingError, write_cp1251_files  # noqa: E402
from path_security import (  # noqa: E402
    PathTraversalError,
    WriteTargetError,
    safe_join,
    validate_gamedata_target,
)

import quest_item_store as _store  # noqa: E402
import project_scope  # noqa: E402
from quest_item_ltx import _render_item_dltx_block, _render_item_ltx_block  # noqa: E402


logger = logging.getLogger(__name__)


def bundle_quest_items_into_gamedata(gamedata_dir, items: list = None, *,
                                    project_id: str = None) -> dict:
    """Write all cloned items into the LTX/DLTX pair and copy each
    item's .ogf mesh from .studio_cache/vfs_mount/meshes/<rel> to
    <gamedata_dir>/meshes/<rel> (crash-free Base Anomaly 1.5.3 loading).
    """
    active_project = (project_id if project_id is not None
                      else project_scope.active_project_id())
    try:
        gd_path = validate_gamedata_target(
            gamedata_dir, root=_store.ROOT, project=active_project,
            purpose="quest item bundle gamedata_dir")
    except WriteTargetError as exc:
        return {"ok": False, "code": "WRITE_TARGET_REJECTED",
                "error": str(exc), "gamedata_dir": str(gamedata_dir),
                "item_count": 0, "copied_meshes": [], "missing_meshes": []}
    if items is None:
        stored, store_warning, store_corrupt = _store._load_stored_items_status()
        if store_corrupt:
            return {"ok": False, "code": "CUSTOM_QUEST_ITEMS_CORRUPT",
                    "error": store_warning + "; nothing was bundled",
                    "gamedata_dir": str(gd_path), "item_count": 0,
                    "copied_meshes": [], "missing_meshes": []}
        raw_items = stored
    else:
        if isinstance(items, (list, tuple)):
            raw_items = list(items)
        else:
            return {"ok": False, "code": "INVALID_INPUT",
                    "field": "items",
                    "error": "items must be a list",
                    "gamedata_dir": str(gd_path), "item_count": 0,
                    "copied_meshes": [], "missing_meshes": []}
    # Scope to the bundle's project even with an explicit list (M-6):
    # another project's items must never leak into this gamedata tree.
    items = [
        it for it in project_scope.scoped_list(raw_items, active_project)
        if isinstance(it, dict)
    ]

    ltx_dir = gd_path / "configs" / "items" / "items"
    dltx_dir = gd_path / "configs"
    ltx_dir.mkdir(parents=True, exist_ok=True)
    dltx_dir.mkdir(parents=True, exist_ok=True)

    ltx_path = ltx_dir / "items_studio_custom.ltx"
    dltx_path = dltx_dir / "mod_system_studio_quest_items.ltx"

    header_comment = [
        "; =============================================================================",
        "; Anomaly 1.5.3 Studio — Custom Quest Items (Auto-Generated)",
        "; All items inherit from [tch_quest] and bundle their .ogf meshes in gamedata/meshes/",
        "; =============================================================================",
        "",
    ]

    ltx_sections = list(header_comment)
    dltx_sections = list(header_comment)
    copied_meshes = []
    missing_meshes = []

    for item in items:
        ltx_sections.append(item.get("ltx_block") or _render_item_ltx_block(item))
        ltx_sections.append("")
        dltx_sections.append(item.get("dltx_block") or _render_item_dltx_block(item))
        dltx_sections.append("")

        mesh_rel = (item.get("mesh_rel_posix") or item.get("visual", "")).replace("\\", "/").lstrip("/")
        if mesh_rel:
            try:
                src_mesh = safe_join(_store.UNPACKED_MESHES_DIR, mesh_rel)
                dst_mesh = safe_join(gd_path / "meshes", mesh_rel)
            except PathTraversalError:
                logger.warning(
                    "Skipping quest item mesh escaping meshes dir: %r", mesh_rel
                )
                missing_meshes.append({
                    "section_id": item.get("section_id"),
                    "mesh_rel": mesh_rel,
                    "expected_source": "rejected: path traversal",
                })
                continue
            if src_mesh.is_file():
                atomic_copy_file(src_mesh, dst_mesh)
                copied_meshes.append({
                    "section_id": item.get("section_id"),
                    "mesh_rel": mesh_rel,
                    "source": str(src_mesh),
                    "destination": str(dst_mesh),
                    "bytes": dst_mesh.stat().st_size,
                })
            else:
                missing_meshes.append({
                    "section_id": item.get("section_id"),
                    "mesh_rel": mesh_rel,
                    "expected_source": str(src_mesh),
                })

    ltx_content = "\n".join(ltx_sections)
    dltx_content = "\n".join(dltx_sections)
    try:
        write_cp1251_files(
            {ltx_path: ltx_content, dltx_path: dltx_content},
            context="custom quest items")
    except TextEncodingError as exc:
        return {"ok": False, "code": "BUNDLE_ENCODING_NOT_REPRESENTABLE",
                "error": str(exc), "gamedata_dir": str(gd_path),
                "item_count": len(items), "copied_meshes": copied_meshes,
                "missing_meshes": missing_meshes}
    try:
        import config_index_service as _ci
        _ci.clear_cache()
    except Exception:
        logger.warning(
            "Could not clear config index after quest-item bundle",
            exc_info=True)

    return {
        "ok": len(missing_meshes) == 0,
        "gamedata_dir": str(gd_path),
        "ltx_path": str(ltx_path),
        "dltx_path": str(dltx_path),
        "item_count": len(items),
        "copied_meshes": copied_meshes,
        "missing_meshes": missing_meshes,
        "items": items,
    }
