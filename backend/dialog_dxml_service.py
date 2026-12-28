"""Dialog bundle generation/service layer.

Thin service that turns a normalized payload into the five generated gamedata
files (fragment dialog XML, patched level XML, ENG/RUS string tables, and the
DXML NPC linker script) and writes them only after verification passes.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any, Dict, List, Set

sys.path.insert(0, str(Path(__file__).resolve().parent))

from atomic_io import atomic_write_bytes  # noqa: E402
from parser_caps import read_text_capped  # noqa: E402
from path_security import (  # noqa: E402
    WriteTargetError,
    safe_join,
    validate_write_target,
    xml_safe_text,
)
from studio_root import get_studio_root  # noqa: E402

from dialog_dxml_constants import _IDENTIFIER_RX, _SLUG_CLEAN_RX  # noqa: E402
from dialog_dxml_parsing import (  # noqa: E402
    _as_str_list,
    _load_base_string_table_lookup,
    _nonempty_text,
    _normalize_phrases,
    _valid_string_id,
    resolve_level_short,
    sanitize_mod_slug,
)
from dialog_dxml_rendering import (  # noqa: E402
    _render_dxml_npc_linker_script,
    _render_fragment_dialogs_xml,
    _patch_level_dialogs_xml,
    _render_string_table_xml,
)
from dialog_dxml_verify import verify_dialog_bundle  # noqa: E402

logger = logging.getLogger(__name__)

DEFAULT_ROOT = get_studio_root()


def build_safe_dialog_bundle(
    payload: dict,
    verifier=verify_dialog_bundle,
) -> dict:
    """
    Crash-proof Dialog-XML & String-Table Generator/Linker for S.T.A.L.K.E.R. Anomaly 1.5.3.

    Parameters (`payload` keys):
    - `level_name` (or `level`): e.g. `"l01_escape"`
    - `npc_character_id` (or `character_id` / `npc_id`): e.g. `"esc_2_12_stalker_wolf"`
    - `dialogs`: list of Start/Turn-In dialog definitions, each supporting:
        * `id` (or `dialog_id`)
        * `has_info`, `dont_has_info`, `precondition`, `action`, `give_info`, `init_func`, `priority`
        * `phrases`: list of phrase dicts with `id`, `text` / `text_id`, `text_en` / `eng`,
          `text_ru` / `rus`, `next`, `has_info`, `dont_has_info`, `give_info`, `precondition`, `action`
    - Optional:
        * `mod_slug` (or `mod_name` / `slug` / `quest_id`): slug for `dialogs_<mod_slug>.xml`
        * `level_short`: explicit short level name (otherwise auto-resolved from `level_name`)
        * `strings_en` / `strings_ru` / `strings`: additional string table entries
        * `root_dir` / `workspace_root`: base Anomaly Studio root directory
        * `output_dir` / `write_files`: optional directory to write the generated `gamedata/...` files
    """
    if not isinstance(payload, dict):
        raise TypeError("payload must be a dict")

    root_dir = Path(payload.get("root_dir") or payload.get("workspace_root") or DEFAULT_ROOT)
    level_name = str(payload.get("level_name") or payload.get("level") or "l01_escape").strip()
    npc_character_id = str(
        payload.get("npc_character_id")
        or payload.get("character_id")
        or payload.get("npc_id")
        or "esc_2_12_stalker_wolf"
    ).strip()

    # Locate unpacked gameplay directory if present
    unpacked_gp_candidates = [
        root_dir / ".studio_cache" / "vfs_mount" / "configs" / "gameplay",
        root_dir / "gamedata" / "configs" / "gameplay",
    ]
    unpacked_gp_dir = next((d for d in unpacked_gp_candidates if d.is_dir()), unpacked_gp_candidates[0])

    level_short = resolve_level_short(
        level_name=level_name,
        unpacked_gameplay_dir=unpacked_gp_dir,
        explicit_level_short=payload.get("level_short"),
    )

    raw_slug = (
        payload.get("mod_slug")
        or payload.get("slug")
        or payload.get("mod_name")
        or payload.get("quest_id")
        or payload.get("campaign_id")
    )
    if not raw_slug:
        # Derive a deterministic slug from the first dialog ID or NPC + level_short
        raw_dialogs_preview = payload.get("dialogs") or []
        if isinstance(raw_dialogs_preview, list) and raw_dialogs_preview and isinstance(raw_dialogs_preview[0], dict):
            first_did = str(raw_dialogs_preview[0].get("id") or raw_dialogs_preview[0].get("dialog_id") or "").strip()
            raw_slug = first_did or f"{level_short}_{npc_character_id}"
        else:
            raw_slug = f"{level_short}_{npc_character_id}"
    mod_slug = sanitize_mod_slug(str(raw_slug))

    # Initialize string table maps with any caller-provided strings
    strings_en: Dict[str, str] = {}
    strings_ru: Dict[str, str] = {}

    def add_string(table: Dict[str, str], raw_id: object, value: object) -> None:
        sid = _valid_string_id(raw_id)
        table[sid] = _nonempty_text(value, sid)

    if isinstance(payload.get("strings"), dict):
        for sid, sval in payload["strings"].items():
            if not xml_safe_text(sid).strip():
                continue
            if isinstance(sval, dict):
                eng = sval.get("eng") or sval.get("en")
                rus = sval.get("rus") or sval.get("ru")
                if eng is not None:
                    add_string(strings_en, sid, eng)
                if rus is not None:
                    add_string(strings_ru, sid, rus)
            elif sval is not None:
                add_string(strings_en, sid, sval)
                add_string(strings_ru, sid, sval)

    if isinstance(payload.get("strings_en"), dict):
        for sid, sval in payload["strings_en"].items():
            if xml_safe_text(sid).strip():
                add_string(strings_en, sid, sval)
    if isinstance(payload.get("strings_ru"), dict):
        for sid, sval in payload["strings_ru"].items():
            if xml_safe_text(sid).strip():
                add_string(strings_ru, sid, sval)

    base_lookup = _load_base_string_table_lookup(root_dir)

    raw_dialogs = payload.get("dialogs")
    if not isinstance(raw_dialogs, list) or not raw_dialogs:
        # Build default Start & Turn-In dialog pair if none provided
        raw_dialogs = [
            {
                "id": f"dlg_{mod_slug}_start",
                "dont_has_info": [f"{mod_slug}_started"],
                "phrases": [
                    {
                        "id": "0",
                        "text_id": f"st_{mod_slug}_start_0",
                        "text_en": "Do you have any work for me?",
                        "text_ru": "Есть какая-нибудь работа для меня?",
                        "next": ["1"],
                    },
                    {
                        "id": "1",
                        "text_id": f"st_{mod_slug}_start_1",
                        "text_en": "Yes, check the coordinates on your PDA.",
                        "text_ru": "Да, проверь координаты в своём КПК.",
                        "give_info": [f"{mod_slug}_started"],
                    },
                ],
            },
            {
                "id": f"dlg_{mod_slug}_turn_in",
                "has_info": [f"{mod_slug}_started"],
                "dont_has_info": [f"{mod_slug}_completed"],
                "phrases": [
                    {
                        "id": "0",
                        "text_id": f"st_{mod_slug}_turn_in_0",
                        "text_en": "The job is done.",
                        "text_ru": "Работа выполнена.",
                        "next": ["1"],
                    },
                    {
                        "id": "1",
                        "text_id": f"st_{mod_slug}_turn_in_1",
                        "text_en": "Good work, stalker. Here is your reward.",
                        "text_ru": "Отличная работа, сталкер. Вот твоя награда.",
                        "give_info": [f"{mod_slug}_completed"],
                    },
                ],
            },
        ]

    normalized_dialogs: List[Dict[str, Any]] = []
    seen_dialog_ids: Set[str] = set()

    for idx, raw_d in enumerate(raw_dialogs):
        if not isinstance(raw_d, dict):
            continue
        raw_did = str(raw_d.get("id") or raw_d.get("dialog_id") or f"dlg_{mod_slug}_{idx + 1}").strip()
        did = _SLUG_CLEAN_RX.sub("_", raw_did.lower()).strip("_") or f"dlg_{mod_slug}_{idx + 1}"
        # Preserve original case if valid identifier
        if _IDENTIFIER_RX.match(raw_did):
            did = raw_did
        if did in seen_dialog_ids:
            did = f"{did}_{idx + 1}"
        seen_dialog_ids.add(did)

        dlg_has_info = _as_str_list(raw_d.get("has_info"))
        dlg_dont_has_info = _as_str_list(raw_d.get("dont_has_info"))
        dlg_precondition = _as_str_list(raw_d.get("precondition"))
        dlg_init_func = _as_str_list(raw_d.get("init_func"))
        dlg_action = _as_str_list(raw_d.get("action"))
        dlg_give_info = _as_str_list(raw_d.get("give_info"))

        phrases = _normalize_phrases(
            dialog_id=did,
            raw_phrases=raw_d.get("phrases"),
            dialog_level_action=dlg_action,
            dialog_level_give_info=dlg_give_info,
            strings_en=strings_en,
            strings_ru=strings_ru,
            base_lookup=base_lookup,
        )

        normalized_dialogs.append(
            {
                "id": did,
                "priority": raw_d.get("priority"),
                "init_func": dlg_init_func,
                "precondition": dlg_precondition,
                "has_info": dlg_has_info,
                "dont_has_info": dlg_dont_has_info,
                "action": dlg_action,
                "give_info": dlg_give_info,
                "phrases": phrases,
            }
        )

    # Ensure every single phrase `<text>` ID is guaranteed in both strings_en and strings_ru
    all_text_ids: List[str] = []
    for dlg in normalized_dialogs:
        for ph in dlg["phrases"]:
            tid = ph["text"]
            if tid not in all_text_ids:
                all_text_ids.append(tid)
            if not strings_en.get(tid):
                strings_en[tid] = _nonempty_text(
                    ph.get("text_en"), tid)
            if not strings_ru.get(tid):
                strings_ru[tid] = _nonempty_text(
                    ph.get("text_ru"), strings_en[tid], tid)
            else:
                strings_en[tid] = _nonempty_text(strings_en[tid], tid)
                strings_ru[tid] = _nonempty_text(strings_ru[tid], tid)

    # a) Generate Fragment-XML `gamedata/configs/gameplay/dialogs_<mod_slug>.xml`
    fragment_rel_path = f"gamedata/configs/gameplay/dialogs_{mod_slug}.xml"
    fragment_xml = _render_fragment_dialogs_xml(
        mod_slug=mod_slug,
        npc_character_id=npc_character_id,
        level_name=level_name,
        normalized_dialogs=normalized_dialogs,
    )

    # b) Generate patched `gamedata/configs/gameplay/dialogs_<level_short>.xml`
    level_dialogs_rel_path = f"gamedata/configs/gameplay/dialogs_{level_short}.xml"
    source_level_xml_path = safe_join(unpacked_gp_dir, f"dialogs_{level_short}.xml")
    base_level_xml = payload.get("base_level_xml")
    if base_level_xml is not None and not isinstance(base_level_xml, str):
        logger.warning("Ignoring non-text base_level_xml in dialog bundle payload")
        base_level_xml = None
    if not base_level_xml and source_level_xml_path.is_file():
        try:
            base_level_xml = read_text_capped(source_level_xml_path)
        except Exception:
            logger.warning(
                "Could not read base level dialogs %s, synthesizing one",
                source_level_xml_path, exc_info=True,
            )
            base_level_xml = None

    patched_level_xml, include_directive = _patch_level_dialogs_xml(
        base_xml_content=base_level_xml or "",
        mod_slug=mod_slug,
        level_short=level_short,
    )

    # c) Generate String-Table XMLs (`eng` and `rus`)
    st_eng_rel_path = f"gamedata/configs/text/eng/st_dialogs_{mod_slug}.xml"
    st_rus_rel_path = f"gamedata/configs/text/rus/st_dialogs_{mod_slug}.xml"
    string_table_eng_xml = _render_string_table_xml(strings_en)
    string_table_rus_xml = _render_string_table_xml(strings_ru)

    # d) Generate DXML NPC character linker script
    dxml_rel_path = f"gamedata/scripts/modxml_dialogs_{mod_slug}.script"
    dialog_ids = [d["id"] for d in normalized_dialogs]
    dxml_script = _render_dxml_npc_linker_script(
        mod_slug=mod_slug,
        level_short=level_short,
        npc_character_id=npc_character_id,
        dialog_ids=dialog_ids,
    )

    # Verify the generated bundle
    verification = verifier(
        fragment_xml=fragment_xml,
        patched_level_xml=patched_level_xml,
        string_table_eng_xml=string_table_eng_xml,
        string_table_rus_xml=string_table_rus_xml,
        mod_slug=mod_slug,
    )

    files_map: Dict[str, str] = {
        fragment_rel_path: fragment_xml,
        level_dialogs_rel_path: patched_level_xml,
        st_eng_rel_path: string_table_eng_xml,
        st_rus_rel_path: string_table_rus_xml,
        dxml_rel_path: dxml_script,
    }

    written_files: List[str] = []
    output_dir = payload.get("output_dir")
    write_files = payload.get("write_files", bool(output_dir))
    if write_files and not verification["verified"]:
        # Never leave an unverified (possibly X-Ray-crashing) dialog
        # bundle on disk just because the caller asked to write files.
        return {
            "ok": False,
            "verified": False,
            "code": "DIALOG_BUNDLE_UNVERIFIED",
            "error": "Generated dialog bundle failed verification; "
                     "nothing was written.",
            "verification": verification,
            "written_files": [],
        }
    if write_files:
        try:
            target_root = validate_write_target(
                output_dir or root_dir, allowed_roots=[DEFAULT_ROOT],
                purpose="dialog bundle output_dir")
        except WriteTargetError as exc:
            return {"ok": False, "verified": False, "code": "WRITE_TARGET_REJECTED",
                    "error": str(exc), "written_files": []}
        for rel_path, content in files_map.items():
            # rel_path is built from sanitized slugs, but contain it
            # anyway: a symlink inside target_root must not redirect
            # the write outside the chosen output directory.
            full_path = safe_join(target_root, rel_path)
            encoding = "utf-8" if rel_path.endswith(".script") else "cp1251"
            atomic_write_bytes(full_path, content.encode(encoding, errors="replace"))
            written_files.append(str(full_path))

    return {
        "ok": verification["verified"],
        "verified": verification["verified"],
        "level_name": level_name,
        "level_short": level_short,
        "mod_slug": mod_slug,
        "npc_character_id": npc_character_id,
        "dialog_ids": dialog_ids,
        "dialogs": normalized_dialogs,
        "text_ids": all_text_ids,
        "include_directive": include_directive,
        "fragment_xml_path": fragment_rel_path,
        "fragment_xml": fragment_xml,
        "patched_level_xml_path": level_dialogs_rel_path,
        "patched_level_xml": patched_level_xml,
        "source_level_xml_path": str(source_level_xml_path),
        "string_table_eng_path": st_eng_rel_path,
        "string_table_eng_xml": string_table_eng_xml,
        "st_eng_xml": string_table_eng_xml,
        "string_table_rus_path": st_rus_rel_path,
        "string_table_rus_xml": string_table_rus_xml,
        "st_rus_xml": string_table_rus_xml,
        "dxml_script_path": dxml_rel_path,
        "dxml_script": dxml_script,
        "strings": {
            "eng": strings_en,
            "rus": strings_ru,
        },
        "files": files_map,
        "written_files": written_files,
        "verification": verification,
    }