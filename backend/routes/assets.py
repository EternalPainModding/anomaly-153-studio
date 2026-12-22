"""Assets route group (M2.2).

Owns: OGF .ogf import_custom write route and the "unavailable lab panel"
503 stubs (ogf/patch_binary, textures/generate_thm, navmesh/edit,
map/place_static_prop, map/patch_hom, sdk07/compile_ppe,
landscape/*, navmesh/verify_region, lua/optimize).
"""
from __future__ import annotations

import base64

from pathlib import Path

from studio_context import STUDIO_DIR, UNPACKED_DIR
from path_security import PathTraversalError, safe_join
import v010_core_service


def handle_get(handler, path, qs) -> bool:
    return False


def handle_post(handler, path, body) -> bool:
    if path == "/api/ogf/import_custom":
        rel_name = (
            body.get("rel_path") or body.get("filename")
            or "dynamics/equipments/quest/custom_item.ogf"
        ).replace("\\", "/").strip("/")
        if not rel_name.lower().endswith(".ogf"):
            rel_name += ".ogf"
        b64_data = body.get("base64_data", "")
        try:
            raw_bytes = base64.b64decode(b64_data, validate=True) if b64_data else b""
        except Exception:
            handler.send_json({"ok": False, "error": "Invalid base64 payload"}, 400)
            return True
        if len(raw_bytes) < 24:
            handler.send_json(
                {"ok": False, "error": "Invalid or empty .ogf file payload"}, 400
            )
            return True
        try:
            dst_vfs = safe_join(UNPACKED_DIR / "meshes", rel_name)
            dst_cust = safe_join(STUDIO_DIR / "exports" / "custom_meshes", rel_name)
        except PathTraversalError:
            handler.send_json({"ok": False, "error": "Invalid rel_path"}, 400)
            return True
        dst_vfs.parent.mkdir(parents=True, exist_ok=True)
        v010_core_service.atomic_write_bytes(dst_vfs, raw_bytes, backup=True)
        dst_cust.parent.mkdir(parents=True, exist_ok=True)
        v010_core_service.atomic_write_bytes(dst_cust, raw_bytes, backup=True)
        import server as _server  # noqa: PLC0415  (OGF_FILES lives in server)

        if rel_name not in _server.OGF_FILES:
            _server.OGF_FILES.insert(0, rel_name)
        from ogf_geometry import load_ogf_mesh

        mesh_info = load_ogf_mesh(rel_name)
        handler.send_json(
            {
                "ok": "error" not in mesh_info,
                "rel_path": rel_name,
                "size_bytes": len(raw_bytes),
                "vertex_count": mesh_info.get("vertex_count", 0),
                "face_count": mesh_info.get("face_count", 0),
                "textures": mesh_info.get("textures", []),
            }
        )
        return True

    if path == "/api/ogf/patch_binary":
        handler._unavailable("ogf_actor_editor")
        return True

    if path == "/api/textures/generate_thm":
        handler._unavailable("dds_thm_pipeline")
        return True

    if path == "/api/navmesh/edit":
        handler._unavailable("xrai_navmesh")
        return True

    if path == "/api/map/place_static_prop":
        handler._unavailable("static_prop_placer")
        return True

    if path == "/api/map/patch_hom":
        handler._unavailable("hom_snd_env")
        return True

    if path == "/api/sdk07/compile_ppe":
        handler._unavailable("xr_binary_compiler")
        return True

    if path == "/api/navmesh/verify_region":
        handler._unavailable("navmesh_cform_sync")
        return True

    if path == "/api/lua/optimize":
        handler._unavailable("alao_lua_optimizer")
        return True

    return False
