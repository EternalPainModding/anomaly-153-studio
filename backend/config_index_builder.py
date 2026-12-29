"""Pure LTX/XML/config text index builder (Paket J).

Extracted from ``config_index_service.py``: the size caps, the
section/id regexes, ``_clean_id`` and the ``_IndexBuilder`` parser /
classifier.  Text-corpus orchestration lives in
``config_index_texts.py``; mounted-data collection and the cache live
in ``config_index_mount.py``.  This module owns no I/O and no cache.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

import parser_caps

# Caps: generous for a full Anomaly install (a few thousand config
# files, tens of MB of text) while bounding crafted mounts.
MAX_CONFIG_FILES = 20_000
MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_TOTAL_BYTES = 256 * 1024 * 1024
MAX_IDS_PER_KIND = 500_000
MAX_SECTION_KEYS = 512  # keys inspected per LTX section
# Paket N fuzz caps: crafted mounts must not grow the index
# without bound (reference sets, section tables, skipped list).
# Hitting any cap downgrades completeness with a stated reason.
MAX_SECTIONS = 500_000
MAX_REF_IDS = 500_000  # per reference set (info/dialog/squad refs)
MAX_PARENTS_PER_SECTION = 64
MAX_SKIPPED_STORED = 1_000  # stored names; the count stays exact
# Paket R audit: ids/section names had no length cap, so one
# crafted 8 MB config line became an 8 MB index id (and summary
# payload).  Real Anomaly ids are far below this.
MAX_ID_CHARS = 256

_KINDS = ("section", "npc", "profile", "item", "squad", "task",
          "dialog", "string")

# Core vanilla anchors: without these the mount is an addon/partial
# tree and cannot prove a namespace complete.  Paths are relative to
# configs/.  ``system.ltx`` + ``game.ltx`` gate everything (a real
# Anomaly install always has both, loose or packed).
_CORE_ANCHORS = ("system.ltx", "game.ltx")
_KIND_ANCHORS: Dict[str, Tuple[str, ...]] = {
    "npc": ("gameplay/character_desc_general.xml",),
    "profile": ("gameplay/npc_profiles.xml",),
    "item": ("items/items.ltx",),
    "squad": ("misc/squad_descr/squad_descr.ltx",),
    "task": ("misc/task/tm_general.ltx",),
    "dialog": ("gameplay/dialogs.xml",),
    "string": ("text/eng/st_general.xml",),
    "section": ("system.ltx",),
}

# Engine root classes (section parents that classify a child even
# when the root itself is not in the mounted configs).
_NPC_ROOTS = {"stalker", "stalker_strong", "actor", "monster",
              "mutant", "online_offline_group_member"}
_SQUAD_ROOTS = {"online_offline_group"}
_ITEM_ROOTS = {
    "tch_quest", "identity_immunities", "wpn_base", "weapon",
    "ammo_base", "outfit_base", "helmet_base", "artefact",
    "device_base", "food_base", "drug_base", "itm_base",
}
# Parent-name fragments that mark item inheritance in Anomaly LTX
# (wpn_ak74 -> wpn_ak74_base style chains stay inside weapons/).
_ITEM_PARENT_HINTS = ("wpn_", "ammo_", "outfit", "helmet",
                      "artefact", "device", "tch_")

_SECTION_RE = re.compile(
    r"^\s*\[([A-Za-z0-9_@.\-]+)\]\s*(?::([^\s;]+))?\s*(?:;.*)?$")
_KEY_RE = re.compile(r"^\s*([A-Za-z0-9_$]+)\s*=\s*([^;]*?)\s*(?:;.*)?$")
_DIALOG_RE = re.compile(r"<dialog\s+id=\"([^\"]+)\"")
_SPECIFIC_RE = re.compile(r"<specific_character\s+id=\"([^\"]+)\"")
_CHARACTER_RE = re.compile(r"<character\s+id=\"([^\"]+)\"")
_STRING_RE = re.compile(r"<string\s+id=\"([^\"]+)\"")
_ACTOR_DIALOG_RE = re.compile(r"<actor_dialog>([^<]+)</actor_dialog>")
_GIVE_INFO_RE = re.compile(r"<give_info>([^<]+)</give_info>")
_HAS_INFO_RE = re.compile(r"<(?:has_info|dont_has_info)>([^<]+)</")
_GIVE_TASK_RE = re.compile(
    r"give_task\s*\(\s*[\"']?([A-Za-z0-9_]+)[\"']?\s*\)")
_INFO_TOKEN_RE = re.compile(r"([+\-])([A-Za-z][A-Za-z0-9_]*)")
_ID_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.\-]*$")


def _clean_id(raw: str) -> Optional[str]:
    value = str(raw or "").strip().strip("\"'")
    if len(value) > MAX_ID_CHARS:
        return None
    return value if _ID_RE.match(value) else None


class _IndexBuilder:
    def __init__(self) -> None:
        self.ids: Dict[str, set] = {k: set() for k in _KINDS}
        self.section_parents: Dict[str, List[str]] = {}
        self.section_keys: Dict[str, Dict[str, str]] = {}
        self.section_files: Dict[str, List[str]] = {}
        self.info_producers: set = set()
        self.info_consumers: set = set()
        self.give_task_targets: set = set()
        self.dialog_refs: set = set()
        self.simulation_squad_refs: set = set()
        self.simulation_smarts: set = set()
        self.files_read = 0
        self.bytes_read = 0
        self.skipped: List[str] = []
        self.skipped_total = 0
        self.cap_reasons: set = set()
        self.origins: Dict[str, int] = {}

    def add(self, kind: str, raw: str) -> None:
        value = _clean_id(raw)
        if value is None:
            return
        bucket = self.ids[kind]
        if len(bucket) < MAX_IDS_PER_KIND:
            bucket.add(value)
        elif value not in bucket:
            self.cap_reasons.add(f"{kind} id cap reached")

    def add_ref(self, bucket: set, value: Any, label: str) -> None:
        if not isinstance(value, str) or not value:
            return
        if len(value) > MAX_ID_CHARS:
            self.cap_reasons.add(f"{label} reference over "
                                 f"{MAX_ID_CHARS} chars skipped")
            return
        if len(bucket) < MAX_REF_IDS:
            bucket.add(value)
        elif value not in bucket:
            self.cap_reasons.add(f"{label} reference cap reached")

    # -- LTX ---------------------------------------------------------
    def parse_ltx(self, rel: str, text: str) -> None:
        current: Optional[str] = None
        keys: Dict[str, str] = {}
        base = rel.rsplit("/", 1)[-1]
        # simulation.ltx / mod_simulation_*.ltx map smart -> squads;
        # simulation_objects* map smart -> faction availability and
        # must not be read as squad references.
        is_simulation = base.startswith(("simulation.",
                                         "mod_simulation_")) and \
            "objects" not in base

        def flush() -> None:
            if current is None:
                return
            merged = self.section_keys.setdefault(current, {})
            for key, value in keys.items():
                if len(merged) >= MAX_SECTION_KEYS \
                        and key not in merged:
                    self.cap_reasons.add("section key cap reached")
                    break
                merged[key] = value
            if is_simulation:
                # [smart] sections whose keys are squad sections.
                self.add_ref(self.simulation_smarts, current,
                             "simulation smart")
                for key in keys:
                    if key not in ("max_population", "respawn_params"):
                        ref = _clean_id(key)
                        if ref:
                            self.add_ref(
                                self.simulation_squad_refs, ref,
                                "simulation squad")

        for line in text.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith(";"):
                continue
            if stripped.startswith("!["):
                # DLTX merge header (![dialogs] >files = ...): not a
                # section definition.
                flush()
                current, keys = None, {}
                continue
            match = _SECTION_RE.match(line)
            if match:
                flush()
                current = match.group(1)
                keys = {}
                if len(current) > MAX_ID_CHARS:
                    self.cap_reasons.add(
                        f"section name over {MAX_ID_CHARS} chars "
                        "skipped")
                    current = None
                    continue
                if current not in self.section_files \
                        and len(self.section_files) >= MAX_SECTIONS:
                    self.cap_reasons.add("section cap reached")
                    current = None
                    continue
                self.add("section", current)
                files = self.section_files.setdefault(current, [])
                if rel not in files and len(files) < 64:
                    files.append(rel)
                parents = [p.strip() for p in
                           (match.group(2) or "").split(",") if p.strip()]
                if len(parents) > MAX_PARENTS_PER_SECTION:
                    self.cap_reasons.add(
                        "section parent cap reached")
                    parents = parents[:MAX_PARENTS_PER_SECTION]
                if parents:
                    self.section_parents.setdefault(current, parents)
                continue
            if current is None or len(keys) >= MAX_SECTION_KEYS:
                continue
            kmatch = _KEY_RE.match(line)
            if kmatch:
                keys[kmatch.group(1)] = kmatch.group(2)
            elif is_simulation and _ID_RE.match(stripped):
                # Bare squad name line in a simulation section.
                keys.setdefault(stripped, "")
        flush()
        self._scan_info_and_tasks(text)

    def _scan_info_and_tasks(self, text: str) -> None:
        for match in _GIVE_TASK_RE.finditer(text):
            self.add_ref(self.give_task_targets, match.group(1),
                         "give_task")
        # %+info% / %-info% action tokens and {+info} gates.  Only
        # inside %...% / {...} groups so arithmetic text cannot leak.
        for action, gate in re.findall(
                r"%([^%]*)%|\{([^}]*)\}", text):
            if action:
                # %+info% grants, %-info% disables: both prove the
                # info-portion exists in the mounted data.
                for _sign, info in _INFO_TOKEN_RE.findall(action):
                    self.add_ref(self.info_producers, info, "info producer")
            else:
                for _sign, info in _INFO_TOKEN_RE.findall(gate):
                    self.add_ref(self.info_consumers, info, "info consumer")
        # tm_*.ltx style: on_complete = %=...% +info_done -info_old
        # (bare tokens outside %...%).  Underscore required so
        # arithmetic/comparisons cannot leak in as info-portions.
        for info in re.findall(
                r"(?<![A-Za-z0-9_])[+\-]([A-Za-z][A-Za-z0-9]*"
                r"(?:_[A-Za-z0-9]+)+)(?![A-Za-z0-9_])", text):
            self.add_ref(self.info_producers, info, "info producer")

    # -- XML ---------------------------------------------------------
    def parse_xml(self, rel: str, text: str) -> None:
        text = parser_caps.strip_xml_comments(text)
        for match in _DIALOG_RE.finditer(text):
            self.add("dialog", match.group(1))
        for match in _SPECIFIC_RE.finditer(text):
            self.add("npc", match.group(1))
        if "npc_profile" in rel:
            for match in _CHARACTER_RE.finditer(text):
                self.add("profile", match.group(1))
        if "/text/" in rel or "<string_table" in text:
            for match in _STRING_RE.finditer(text):
                self.add("string", match.group(1))
        for match in _ACTOR_DIALOG_RE.finditer(text):
            ref = _clean_id(match.group(1))
            if ref:
                self.add_ref(self.dialog_refs, ref, "dialog")
        for match in _GIVE_INFO_RE.finditer(text):
            ref = _clean_id(match.group(1))
            if ref:
                self.add_ref(self.info_producers, ref, "info producer")
        for match in _HAS_INFO_RE.finditer(text):
            ref = _clean_id(match.group(1))
            if ref:
                self.add_ref(self.info_consumers, ref, "info consumer")
        self._scan_info_and_tasks(text)

    # -- classification ----------------------------------------------
    def _ancestors(self, section: str) -> set:
        seen: set = set()
        stack = list(self.section_parents.get(section, []))
        while stack and len(seen) < 256:
            parent = stack.pop()
            if parent in seen:
                continue
            seen.add(parent)
            stack.extend(self.section_parents.get(parent, []))
        return seen

    def classify(self) -> None:
        for section, rels in self.section_files.items():
            rel = rels[0]
            keys = self.section_keys.get(section, {})
            ancestors = self._ancestors(section)
            parents = self.section_parents.get(section, [])
            if "character_profile" in keys:
                self.add("profile", keys["character_profile"])
                self.add("npc", section)
            if keys.get("community") and keys.get("spec_rank"):
                self.add("npc", section)
            if ancestors & _NPC_ROOTS or \
                    any(p.startswith(("sim_default_", "stalker"))
                        for p in parents):
                self.add("npc", section)
            if ancestors & _SQUAD_ROOTS or \
                    any("/squad_descr/" in r for r in rels) or \
                    ("npc" in keys and "target_smart" in keys):
                self.add("squad", section)
            if any("/misc/task/" in r for r in rels) or \
                    rel.rsplit("/", 1)[-1].startswith("tm_") and (
                        "target_functor" in keys
                        or "status_functor" in keys
                        or "job_descr" in keys):
                self.add("task", section)
            if any(r.startswith(("items/", "weapons/")) or
                   "/items/" in r or "/weapons/" in r
                   for r in rels) or \
                    ancestors & _ITEM_ROOTS or \
                    "inv_name" in keys or \
                    str(keys.get("kind", "")).startswith("i_") or \
                    any(hint in p for p in parents
                        for hint in _ITEM_PARENT_HINTS):
                self.add("item", section)
            story_id = _clean_id(keys.get("story_id", ""))
            if story_id and section in self.ids["npc"]:
                self.add("npc", story_id)

