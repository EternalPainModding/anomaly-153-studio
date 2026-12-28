#!/usr/bin/env python3
"""External config-reference gate for the Promzone mercenary base.

Mirrors the station-base reference check: every generated config text is
indexed and its NPC/section/task/string/dialog/squad/smart/terrain/item
references are resolved against the combined New Levels/station registry.
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, Optional

from promzone_merc_build import _own_config_texts  # noqa: E402
from promzone_merc_data import (  # noqa: E402
    DIALOGS,
    ECOSYSTEM_SIMULATION,
    EXTRA_STRINGS,
    NPC_SECTIONS,
    PLACEMENTS,
    QUESTS,
)

def validate_against_config_index(external_known=None,
                                  external_complete_kinds=None):
    """Mirror of the station-base reference gate for prom_merc ids."""
    import config_index_service
    import v010_core_service
    own = config_index_service.build_index_from_texts(_own_config_texts())
    if external_known is None:
        import spawn_data_service
        combined = spawn_data_service.combined_reference_registry()
        external_known = combined["known_refs"]
        external_complete_kinds = combined["refs_complete_kinds"]
    complete = {str(k) for k in (external_complete_kinds or [])}
    own_known = own["known_refs"]
    by_kind = {k: set(v) for k, v in external_known.items()}
    references, errors, warnings, warned = [], [], [], set()

    def check(ref, kind, source, own_expected):
        if not ref or any(r["ref"] == ref and r["kind"] == kind
                          and r["source"] == source for r in references):
            return
        in_own = ref in own_known.get(kind, []) or (
            kind in ("npc", "target") and ref in own_known.get("section", []))
        in_ext = v010_core_service._ref_resolved(ref, kind, set(), by_kind)
        resolved = "own" if in_own else "external" if in_ext else "unresolved"
        references.append({"ref": ref, "kind": kind, "source": source,
                           "own_expected": own_expected,
                           "resolved_in": resolved,
                           "kind_complete": kind in complete})
        if resolved == "unresolved" and (ref, kind) not in warned:
            warned.add((ref, kind))
            msg = f"{source}: {kind} '{ref}' not found"
            if own_expected or kind in complete:
                errors.append(msg)
            else:
                warnings.append(msg + " (kind not proven complete)")

    for place in PLACEMENTS:
        check(place["section"],
              "npc" if place["category"] == "npc" else "section",
              f"placement {place['name']}",
              place["section"] in NPC_SECTIONS)
    for section, spec in NPC_SECTIONS.items():
        check(spec["parent"], "npc", f"npc {section} parent", False)
        if spec.get("profile"):
            check(spec["profile"], "profile", f"npc {section} profile", True)
    for quest in QUESTS:
        check(quest["giver"], "npc", f"quest {quest['id']} giver", True)
        check(quest["id"], "task", f"quest {quest['id']}", True)
        for suffix in ("_name", "_text"):
            check(quest["id"] + suffix, "string",
                  f"quest {quest['id']} title/descr", True)
        node = {"id": quest["id"]}
        for line in quest["ltx"]:
            if "=" in line:
                k, v = line.split("=", 1)
                node[k.strip()] = v.strip()
        for field in ("job_descr", "fetch_descr", "task_complete_descr"):
            if node.get(field):
                check(node[field], "string",
                      f"quest {quest['id']} {field}", True)
        for ref in v010_core_service.extract_quest_references(node):
            if ref["ref"] == quest["id"]:
                continue
            check(ref["ref"], ref["kind"],
                  f"quest {quest['id']} {ref['field']}",
                  ref["ref"].startswith("prom_merc_"))
    for npc, dialogs in DIALOGS.items():
        for dlg in dialogs:
            check(dlg["id"], "dialog", f"dialogs of {npc}", True)
    for ref in own["dialog_refs"]:
        check(ref, "dialog", "character_desc actor_dialog",
              ref.startswith("prom_merc_"))
    for smart, entries in ECOSYSTEM_SIMULATION.items():
        check(smart, "smart_terrain", "ecosystem simulation", False)
        for entry in entries:
            check(entry.split("=")[0].strip(), "squad",
                  "ecosystem simulation", False)
    check("stalker_terrain", "section", "character_desc terrain", False)
    for item in ("wpn_fort", "ammo_9x18_fmj"):
        check(item, "item", "character_desc supplies", False)
    for sid in EXTRA_STRINGS:
        check(sid, "string", "extra strings", True)
    return {"ok": not errors, "errors": errors, "warnings": warnings,
            "references": references, "reference_count": len(references),
            "resolved_own": sum(1 for r in references
                                if r["resolved_in"] == "own"),
            "resolved_external": sum(1 for r in references
                                     if r["resolved_in"] == "external"),
            "unresolved": [r for r in references
                           if r["resolved_in"] == "unresolved"],
            "own_counts": own["counts"],
            "external_complete_kinds": sorted(complete)}
