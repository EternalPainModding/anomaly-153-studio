"""Pure config-index build/completeness over text corpora (Paket J).

Extracted from ``config_index_service.py``: ``build_index_from_texts``
(parses a {configs-relative path: text} corpus and classifies it) and
``index_summary`` (API view without the large id lists).  The parser
and classification logic lives in ``config_index_builder.py``; the
mounted collection/cache in ``config_index_mount.py``.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from config_index_builder import (
    MAX_CONFIG_FILES,
    MAX_IDS_PER_KIND,
    MAX_SKIPPED_STORED,
    _CORE_ANCHORS,
    _KIND_ANCHORS,
    _KINDS,
    _IndexBuilder,
)

def build_index_from_texts(
        texts: Dict[str, str],
        origins: Optional[Dict[str, str]] = None,
        skipped: Optional[List[str]] = None,
        skipped_total: Optional[int] = None) -> Dict[str, Any]:
    """Pure index build over {configs-relative path: text}.

    ``origins`` maps relpath -> project_override/project/loose/vfs;
    ``skipped`` lists candidate files that could not be read within
    caps (they downgrade completeness, honestly).
    """
    builder = _IndexBuilder()
    skipped_list = [str(x) for x in (skipped or [])]
    builder.skipped_total = (len(skipped_list)
                             if skipped_total is None
                             else max(int(skipped_total),
                                      len(skipped_list)))
    builder.skipped = skipped_list[:MAX_SKIPPED_STORED]
    if not isinstance(texts, dict):
        texts = {}
    # Only usable {str: str} entries; anything else is skipped
    # honestly instead of crashing the index build.
    usable = {}
    for rel, text in texts.items():
        if isinstance(rel, str) and isinstance(text, str):
            usable[rel] = text
        else:
            builder.skipped_total += 1
            if len(builder.skipped) < MAX_SKIPPED_STORED:
                builder.skipped.append(
                    f"{rel!r} (not a text config entry)")
    if len(usable) > MAX_CONFIG_FILES:
        builder.cap_reasons.add("config file cap reached")
        builder.skipped_total += len(usable) - MAX_CONFIG_FILES
        usable = {rel: usable[rel]
                  for rel in sorted(usable)[:MAX_CONFIG_FILES]}
    texts = usable
    present = set(texts)
    for rel in sorted(texts):
        text = texts[rel]
        builder.files_read += 1
        builder.bytes_read += len(text.encode("utf-8", "ignore"))
        origin = (origins or {}).get(rel, "loose")
        builder.origins[origin] = builder.origins.get(origin, 0) + 1
        if rel.endswith(".ltx"):
            builder.parse_ltx(rel, text)
        elif rel.endswith(".xml"):
            builder.parse_xml(rel, text)
        elif rel.endswith(".script"):
            builder._scan_info_and_tasks(text)
    builder.classify()

    core_missing = [a for a in _CORE_ANCHORS if a not in present]
    complete_kinds: List[str] = []
    incomplete: Dict[str, List[str]] = {}
    for kind in _KINDS:
        reasons: List[str] = []
        if core_missing:
            reasons.append(
                "core vanilla configs missing ("
                + ", ".join(core_missing)
                + "); mount is an addon/partial tree, not a full "
                  "installation")
        for anchor in _KIND_ANCHORS.get(kind, ()):
            if anchor not in present:
                reasons.append(f"anchor {anchor} not in mounted data")
        if builder.skipped_total:
            reasons.append(
                f"{builder.skipped_total} config file(s) skipped "
                "(unreadable or over size cap)")
        if len(builder.ids[kind]) >= MAX_IDS_PER_KIND:
            reasons.append(f"{kind} id cap reached")
        for cap_reason in sorted(builder.cap_reasons):
            if cap_reason not in reasons:
                reasons.append(cap_reason)
        if reasons:
            incomplete[kind] = reasons
        else:
            complete_kinds.append(kind)

    known = {kind: sorted(builder.ids[kind]) for kind in _KINDS}
    return {
        "ok": True,
        "available": builder.files_read > 0,
        "source": "mounted configs (LTX overrides > project > loose gamedata > .db0 VFS)",
        "files_read": builder.files_read,
        "bytes_read": builder.bytes_read,
        "origins": builder.origins,
        "skipped_files": builder.skipped[:50],
        "skipped_count": builder.skipped_total,
        "cap_reasons": sorted(builder.cap_reasons),
        "counts": {kind: len(known[kind]) for kind in _KINDS},
        "known_refs": known,
        "refs_complete_kinds": complete_kinds,
        "incomplete_kinds": incomplete,
        "core_anchors_missing": core_missing,
        "info_producers": sorted(builder.info_producers),
        "info_consumers": sorted(builder.info_consumers),
        "give_task_targets": sorted(builder.give_task_targets),
        "dialog_refs": sorted(builder.dialog_refs),
        "simulation_squad_refs": sorted(builder.simulation_squad_refs),
        "simulation_smarts": sorted(builder.simulation_smarts),
    }


def index_summary(index: Dict[str, Any]) -> Dict[str, Any]:
    """Index without the (large) id lists, for API responses."""
    drop = ("known_refs", "info_producers", "info_consumers",
            "give_task_targets", "dialog_refs",
            "simulation_squad_refs", "simulation_smarts")
    summary = {k: v for k, v in index.items() if k not in drop}
    summary["info_producer_count"] = len(index.get("info_producers", []))
    summary["give_task_target_count"] = len(
        index.get("give_task_targets", []))
    return summary
