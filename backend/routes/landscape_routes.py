"""Landscape lab POST routes (M2.2).

Owns unavailable landscape builder endpoints that report honest 503
via the handler's ``_unavailable`` helper.
"""
from __future__ import annotations

_LANDSCAPE_UNAVAILABLE = {
    "/api/landscape/patch_5layers": "level_5layer_patcher",
    "/api/landscape/fetch_opentopomap": "landscape",
    "/api/landscape/import_heightmap": "landscape",
    "/api/landscape/preset": "landscape",
    "/api/landscape/compile_cform": "landscape",
}


def handle_get(handler, path, qs) -> bool:
    return False


def handle_post(handler, path, body) -> bool:
    feature = _LANDSCAPE_UNAVAILABLE.get(path)
    if feature is None:
        return False
    handler._unavailable(feature)
    return True