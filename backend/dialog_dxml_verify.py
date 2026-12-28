"""Strict verification of generated dialog bundles.

Verifies fragment purity, `#include` placement, expanded XML well-formedness,
phrase graph integrity (root 0 and resolved `<next>` edges), and that every
referenced string id exists in both the ENG and RUS string tables.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Set, Tuple


def verify_dialog_bundle(
    fragment_xml: str,
    patched_level_xml: str,
    string_table_eng_xml: str,
    string_table_rus_xml: str,
    mod_slug: str,
) -> Dict[str, Any]:
    """
    Perform strict structural and referential verification of the generated dialog bundle:
    1. `fragment_xml` contains ONLY `<dialog>` blocks (no `<game_dialogs>` or `<?xml` header).
    2. `patched_level_xml` contains `#include "gameplay\\dialogs_<mod_slug>.xml"` before `</game_dialogs>`.
    3. Expanding `#include` inside `patched_level_xml` parses as 100% valid XML via ElementTree.
    4. Every `<dialog>` has a root `<phrase id="0">` and all `<next>` targets exist in that dialog.
    5. Every `<text>` ID across all `<phrase>` nodes exists in BOTH `eng` and `rus` string tables.
    """
    errors: List[str] = []

    # 1. Verify fragment XML has no outer wrapper
    stripped_frag = fragment_xml.strip()
    has_xml_decl = "<?xml" in stripped_frag.lower()
    has_game_dialogs_wrapper = "<game_dialogs" in stripped_frag.lower() or "</game_dialogs>" in stripped_frag.lower()
    fragment_is_pure = (not has_xml_decl) and (not has_game_dialogs_wrapper)
    if not fragment_is_pure:
        errors.append("Fragment XML must contain only <dialog>...</dialog> blocks without <?xml> or <game_dialogs>.")

    # Parse fragment wrapped in synthetic <game_dialogs>
    wrapped_frag = f"<game_dialogs>\n{fragment_xml}\n</game_dialogs>"
    referenced_text_ids: List[str] = []
    dialog_ids: List[str] = []
    phrase_graphs_valid = True

    try:
        frag_root = ET.fromstring(wrapped_frag)
        for dlg_el in frag_root.findall("dialog"):
            did = (dlg_el.attrib.get("id") or "").strip()
            if not did:
                errors.append("Found <dialog> without 'id' attribute.")
                phrase_graphs_valid = False
                continue
            dialog_ids.append(did)
            plist = dlg_el.find("phrase_list")
            if plist is None:
                errors.append(f"Dialog '{did}' is missing <phrase_list>.")
                phrase_graphs_valid = False
                continue
            phrases = plist.findall("phrase")
            pids: Set[str] = set()
            next_targets: List[Tuple[str, str]] = []
            for ph_el in phrases:
                pid = (ph_el.attrib.get("id") or "").strip()
                if pid in pids:
                    errors.append(f"Dialog '{did}' has duplicate phrase id='{pid}'.")
                    phrase_graphs_valid = False
                pids.add(pid)
                txt_el = ph_el.find("text")
                if txt_el is not None and (txt_el.text or "").strip():
                    tid = txt_el.text.strip()
                    if tid not in referenced_text_ids:
                        referenced_text_ids.append(tid)
                else:
                    errors.append(f"Dialog '{did}' phrase '{pid}' has empty or missing <text>.")
                    phrase_graphs_valid = False
                for nx_el in ph_el.findall("next"):
                    nx_val = (nx_el.text or "").strip()
                    if nx_val:
                        next_targets.append((pid, nx_val))
            if "0" not in pids:
                errors.append(f"Dialog '{did}' is missing required root phrase id='0'.")
                phrase_graphs_valid = False
            for src_pid, dst_pid in next_targets:
                if dst_pid not in pids:
                    errors.append(f"Dialog '{did}' phrase '{src_pid}' links to non-existent next phrase '{dst_pid}'.")
                    phrase_graphs_valid = False
    except ET.ParseError as exc:
        errors.append(f"Fragment XML parse error: {exc}")
        phrase_graphs_valid = False

    # 2. Verify `#include` position in patched_level_xml
    include_directive = f'#include "gameplay\\dialogs_{mod_slug}.xml"'
    inc_pos = patched_level_xml.find(include_directive)
    close_pos = patched_level_xml.rfind("</game_dialogs>")
    include_before_close = inc_pos != -1 and close_pos != -1 and inc_pos < close_pos
    if not include_before_close:
        errors.append(f"Missing '{include_directive}' before '</game_dialogs>' in patched level XML.")

    # 3. Verify combined XML validity after preprocessor expansion
    combined_xml_valid = False
    try:
        expanded = patched_level_xml.replace(include_directive, fragment_xml)
        # Replace any other X-Ray `#include "..."` directives in base file with XML comments for parser check
        expanded_clean = re.sub(
            r'^\s*#include\s+"([^"]+)"\s*$',
            r"<!-- #include \1 -->",
            expanded,
            flags=re.MULTILINE,
        )
        # Remove encoding attribute from XML declaration when parsing str directly in ElementTree
        expanded_clean = re.sub(
            r'<\?xml\s+version="1\.0"\s+encoding="[^"]+"\s*\?>',
            '<?xml version="1.0"?>',
            expanded_clean,
            count=1,
            flags=re.IGNORECASE,
        )
        combined_root = ET.fromstring(expanded_clean)
        combined_dialog_ids = {
            (el.attrib.get("id") or "").strip() for el in combined_root.findall("dialog")
        }
        if all(d in combined_dialog_ids for d in dialog_ids):
            combined_xml_valid = True
        else:
            errors.append("Not all fragment <dialog> IDs were found in expanded <game_dialogs> XML.")
    except ET.ParseError as exc:
        errors.append(f"Combined dialogs_<level_short>.xml parse error after #include expansion: {exc}")

    # 4. Verify string tables (eng & rus)
    def _extract_st_ids(st_xml: str, label: str) -> Set[str]:
        st_clean = re.sub(
            r'<\?xml\s+version="1\.0"\s+encoding="[^"]+"\s*\?>',
            '<?xml version="1.0"?>',
            st_xml,
            count=1,
            flags=re.IGNORECASE,
        )
        root = ET.fromstring(st_clean)
        ids: Set[str] = set()
        for s_el in root.findall("string"):
            sid = (s_el.attrib.get("id") or "").strip()
            t_el = s_el.find("text")
            if not sid:
                errors.append(f"{label} string table has a <string> without an id.")
                continue
            if sid in ids:
                errors.append(f"{label} string table has duplicate id '{sid}'.")
            text_value = (t_el.text if t_el is not None else None)
            if text_value is None or not text_value.strip():
                # X-Ray CStringTable::Load crashes on empty <text>.
                errors.append(
                    f"{label} string table id '{sid}' has an empty <text>.")
                continue
            ids.add(sid)
        return ids

    eng_ids: Set[str] = set()
    rus_ids: Set[str] = set()
    try:
        eng_ids = _extract_st_ids(string_table_eng_xml, "ENG")
    except ET.ParseError as exc:
        errors.append(f"ENG string table XML parse error: {exc}")
    try:
        rus_ids = _extract_st_ids(string_table_rus_xml, "RUS")
    except ET.ParseError as exc:
        errors.append(f"RUS string table XML parse error: {exc}")

    missing_eng = [tid for tid in referenced_text_ids if tid not in eng_ids]
    missing_rus = [tid for tid in referenced_text_ids if tid not in rus_ids]
    if missing_eng:
        errors.append(f"Missing <text> IDs in ENG string table: {missing_eng}")
    if missing_rus:
        errors.append(f"Missing <text> IDs in RUS string table: {missing_rus}")

    verified = (
        fragment_is_pure
        and include_before_close
        and combined_xml_valid
        and phrase_graphs_valid
        and not missing_eng
        and not missing_rus
        and not errors
    )

    return {
        "verified": verified,
        "fragment_is_pure_dialog_blocks": fragment_is_pure,
        "include_present_before_closing_tag": include_before_close,
        "combined_xml_valid": combined_xml_valid,
        "phrase_graphs_valid": phrase_graphs_valid,
        "all_text_ids_resolved": (len(missing_eng) == 0 and len(missing_rus) == 0),
        "all_text_ids_in_eng": len(missing_eng) == 0,
        "all_text_ids_in_rus": len(missing_rus) == 0,
        "missing_text_ids_eng": missing_eng,
        "missing_text_ids_rus": missing_rus,
        "checked_dialog_count": len(dialog_ids),
        "checked_text_count": len(referenced_text_ids),
        "errors": errors,
    }