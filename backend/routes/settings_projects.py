"""Settings/projects route group (M2.2).

Owns: GET /api/projects, /api/settings/importable_mods, /api/settings and
POST /api/settings/list_dirs, /api/settings/browse_dir,
/api/settings/import_mod, /api/settings, /api/projects/create,
/api/projects/switch, /api/projects/save,
/api/projects/generate_lua_spawns, /api/projects/simulate_lua_spawns.
"""
from __future__ import annotations

from studio_context import ROOT
import cache_registry
import db0_vfs
import project_scope
import project_service
import settings_service
import studio_context
import v010_core_service


def handle_get(handler, path, qs) -> bool:
    if path == "/api/projects":
        handler.send_json(project_service.list_projects())
        return True

    if path == "/api/settings/importable_mods":
        handler.send_json(settings_service.list_importable_mods())
        return True

    if path == "/api/settings":
        st = settings_service.load_settings()
        val = settings_service.validate_paths(
            st.get("anomaly_path", ""),
            st.get("mo2_path", ""),
            st.get("addons_input_path", ""),
            st.get("mods_output_path", ""),
        )
        vfs = db0_vfs.get_global_vfs()
        handler.send_json({
            "ok": True,
            "settings": st,
            "validation": val,
            "vfs": {
                "native_warnings": list(db0_vfs.NATIVE_WARNINGS),
                "archives": vfs.total_archives,
                "files": len(vfs.entries),
                "scan_ms": vfs.scan_ms,
            },
        })
        return True

    return False


def _send_service(handler, result) -> bool:
    """Send a service result and report that the route was handled.

    ``send_service_json`` writes the response but returns ``None``, so a
    handler must not ``return`` its value directly: the server treats a
    falsy return as "not handled" and appends a spurious 404 after the
    real payload.
    """
    handler.send_service_json(result)
    return True


def handle_post(handler, path, body) -> bool:
    if path == "/api/settings/list_dirs":
        return _send_service(
            handler,
            settings_service.list_filesystem_dirs(body.get("path", "")))

    if path == "/api/settings/browse_dir":
        return _send_service(
            handler,
            settings_service.browse_directory_dialog(
                body.get("title", "Select Directory"),
                body.get("initial_dir", "")))

    if path == "/api/settings/import_mod":
        return _send_service(
            handler,
            settings_service.import_mod_into_project(body))

    if path == "/api/settings":
        res_save = settings_service.save_settings(body)
        saved = res_save.get("settings", {})
        val = res_save.get("validation", {})
        if not res_save.get("ok", True):
            handler.send_json({
                "ok": False,
                "code": res_save.get("code", "SETTINGS_REJECTED"),
                "error": res_save.get("error", "Settings rejected"),
                "settings": saved,
            }, 400)
            return True
        vfs = db0_vfs.reload_global_vfs(
            saved.get("anomaly_path", ""), saved.get("mo2_path", ""))
        cache_registry.flush_pending_invalidate_caches()
        studio_context.refresh_file_indexes()
        v010_core_service.append_log(
            "INFO",
            f"Updated Studio paths: anomaly={saved.get('anomaly_path')} "
            f"({vfs.total_archives} .db0 archives), mo2={saved.get('mo2_path')}",
            f"Обновлены пути Studio: anomaly={saved.get('anomaly_path')} "
            f"({vfs.total_archives} архивов .db0), mo2={saved.get('mo2_path')}",
            category="settings",
        )
        handler.send_json({
            "ok": bool(res_save.get("ok", True)),
            "settings": saved,
            "validation": val,
            "warnings": res_save.get("warnings", []),
            "vfs": {
                "archives": vfs.total_archives,
                "files": len(vfs.entries),
                "scan_ms": vfs.scan_ms,
            },
        })
        return True

    if path == "/api/projects/create":
        return _send_service(
            handler, project_service.create_project(body))

    if path == "/api/projects/switch":
        return _send_service(
            handler, project_service.switch_project(body))

    if path == "/api/projects/save":
        return _send_service(
            handler, project_service.save_project_and_snapshot(body))

    if path == "/api/projects/generate_lua_spawns":
        return _send_service(
            handler,
            project_service.generate_lua_spawn_script(
                body.get("project_id"), write_to_disk=True))

    if path == "/api/projects/simulate_lua_spawns":
        return _send_service(
            handler,
            project_service.simulate_lua_spawn_script(
                body.get("project_id")))

    return False
