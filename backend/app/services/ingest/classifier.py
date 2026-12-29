"""File classification and column aliases for project ingestion.

The classifier only inspects file names, workbook/text headers and JSON keys.
It never calls a model or the network.
"""

from __future__ import annotations

import io
import json
import re
import zipfile
from pathlib import Path

from app.services import document_intelligence as docs

# ------------------------------------------------------------------ aliases

CHARACTER_ALIASES = {
    "id": ["id", "character id", "char id", "character code", "code"],
    "name": ["name", "character", "character name", "cast", "cast member", "who"],
    "appearance": [
        "appearance",
        "physical description",
        "description",
        "looks",
        "look",
        "visual description",
    ],
    "outfit": ["outfit", "costume", "wardrobe", "clothing", "dress"],
    "prompt": [
        "prompt",
        "character prompt",
        "image prompt",
        "generation prompt",
        "production prompt",
    ],
    "links": [
        "links",
        "link",
        "url",
        "urls",
        "reference",
        "references",
        "ref",
        "refs",
        "reference image",
        "reference images",
        "image link",
        "image url",
    ],
}

ENVIRONMENT_ALIASES = {
    "id": ["id", "environment id", "env id", "environment code", "location id", "set id"],
    "name": [
        "name",
        "environment",
        "environment name",
        "location",
        "location name",
        "set",
        "place",
    ],
    "layout": ["layout", "set layout", "geography", "spatial layout", "space"],
    "lighting": ["lighting", "light", "lighting description"],
    "prompt": [
        "prompt",
        "environment prompt",
        "image prompt",
        "generation prompt",
        "production prompt",
    ],
    "links": [
        "links",
        "link",
        "url",
        "urls",
        "reference",
        "references",
        "ref",
        "refs",
        "reference image",
        "reference images",
        "image link",
        "image url",
    ],
}

SCENE_ALIASES = {
    "scene": [
        "scene",
        "scene id",
        "scene no",
        "scene number",
        "scene key",
        "scene index",
        "scene_index",
        "scene code",
        "sc",
    ],
    "heading": ["heading", "scene heading", "slugline", "slug", "heading text"],
    "location": ["location", "place", "set", "setting"],
    "time": ["time", "time of day", "tod", "day night", "day/night"],
    "characters": ["characters", "character", "cast", "who", "subjects"],
}

MASTER_SHOT_ALIASES = {
    "id": [
        "id",
        "shot id",
        "master shot id",
        "mastershot id",
        "master shot key",
        "master shot code",
        "ms id",
        "shot key",
        "shot code",
        "shot no",
        "shot number",
    ],
    "scene": [
        "scene",
        "scene id",
        "scene no",
        "scene number",
        "scene key",
        "scene index",
        "scene code",
        "sc",
        "s.no",
        "s no",
        "sno",
    ],
    "prompt": [
        "prompt",
        "production prompt",
        "image prompt",
        "shot prompt",
        "prompt text",
        "prompt_text",
        "unified master prompt (16:9)",
        "unified master prompt",
        "master prompt",
    ],
    "links": [
        "links",
        "link",
        "url",
        "urls",
        "reference",
        "references",
        "ref",
        "refs",
        "reference image",
        "reference images",
        "image link",
        "image url",
        "environment url",
        "env url",
        "char 1 url",
        "char 2 url",
        "char 3 url",
        "char 4 url",
        "char 5 url",
        "char 6 url",
    ],
}

PRODUCTION_SHOT_ALIASES = {
    "scene": [
        "scene",
        "scene id",
        "scene no",
        "scene number",
        "scene key",
        "scene index",
        "scene code",
        "sc",
    ],
    "shot": [
        "shot",
        "shot #",
        "shot id",
        "production shot id",
        "shot key",
        "shot code",
        "shot no",
        "shot number",
    ],
    "take": ["take", "take no", "take number", "take id"],
    "type": ["type", "shot category", "beat type"],
    "reuse_of": ["banked ref", "banked_ref", "reuse", "reuse ref", "reuse of"],
    "master_shot_ref": [
        "master shot ref",
        "mastershot ref",
        "master shot id",
        "mastershot id",
        "master shot",
        "mastershot",
        "ms id",
        "master id",
    ],
    "characters": [
        "characters",
        "character",
        "script characters",
        "script character",
        "cast",
        "subjects",
        "who",
    ],
    "line": [
        "dialogue / audio",
        "dialogue/audio",
        "dialogue",
        "audio",
        "line",
        "dialogue line",
        "script line",
    ],
    "camera_prompt": [
        "vision-analyzed camera prompt",
        "vision analyzed camera prompt",
        "camera prompt",
    ],
    "environment": ["environment", "environment name", "env", "location", "set", "place"],
    "props": ["props", "prop", "properties", "set dressing", "art props"],
    "lighting": ["lighting", "light", "lighting notes"],
    "shot_type": ["shot type", "shot size", "size", "framing"],
    "camera_movement": [
        "camera movement",
        "movement",
        "camera move",
        "camera moves",
    ],
    "camera_angle": ["camera angle", "angle", "camera"],
    "prompt": [
        "prompt",
        "production prompt",
        "image prompt",
        "shot prompt",
        "prompt text",
        "prompt_text",
    ],
    "links": [
        "links",
        "link",
        "url",
        "urls",
        "reference",
        "references",
        "ref",
        "refs",
        "reference image",
        "reference images",
        "image link",
        "image url",
        "image ref",
        "image_ref",
    ],
}

DIALOGUE_SHEET_MESSAGE = "This is a dialogue sheet. It is not used yet."


def is_dialogue_headers(headers: list) -> bool:
    """Detect audio/dialogue sheets strictly by column headers."""
    lookup = _header_lookup(headers)

    def has_col(*options: str) -> bool:
        return any(
            docs.normalize_header(option) in lookup or _compact(option) in lookup
            for option in options
        )

    if has_col("shot #", "banked ref", "vision-analyzed camera prompt", "script characters"):
        return False
    if has_col("voice_id", "voice id"):
        return True
    if has_col("dialogue") and has_col(
        "detected_language", "detected language", "language_code", "language code", "serial_no", "serial no"
    ):
        return True
    if has_col("dialogue") and has_col("character") and has_col("scene_no", "scene no"):
        return True
    return False


def classify_query_sheet_headers(headers: list) -> str | None:
    """Classify a sheet uploaded to a query session strictly by its columns.

    Returns 'master', 'production', 'dialogue', or None. Tab names and filenames
    are intentionally ignored.
    """
    if is_dialogue_headers(headers):
        return "dialogue"
    kind = classify_headers(headers)
    if kind == "master_shots":
        return "master"
    if kind == "production_shots":
        return "production"
    return None

ALIASES_BY_KIND = {
    "characters": CHARACTER_ALIASES,
    "environments": ENVIRONMENT_ALIASES,
    "scenes": SCENE_ALIASES,
    "master_shots": MASTER_SHOT_ALIASES,
    "production_shots": PRODUCTION_SHOT_ALIASES,
}

URL_RE = re.compile(r"https?://[^\s\"'<>]+", re.I)


def _compact(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(value or "").lower())


def _header_lookup(headers: list) -> dict[str, list[int]]:
    lookup: dict[str, list[int]] = {}
    for index, header in enumerate(headers):
        text = str(header or "").strip()
        if not text:
            continue
        for key in {docs.normalize_header(text), _compact(text)}:
            lookup.setdefault(key, []).append(index)
    return lookup


def map_fields(headers: list, aliases: dict[str, list[str]]) -> dict[str, int]:
    mapping: dict[str, int] = {}
    lookup = _header_lookup(headers)
    for field, options in aliases.items():
        for option in options:
            candidates = lookup.get(docs.normalize_header(option)) or lookup.get(
                _compact(option)
            )
            if candidates:
                mapping[field] = candidates[0]
                break
    return mapping


def map_dict(item: dict, aliases: dict[str, list[str]]) -> tuple[dict[str, object], dict]:
    keys = list(item.keys())
    mapping = map_fields(keys, aliases)
    values: dict[str, object] = {}
    used_indices = set()
    for field, index in mapping.items():
        values[field] = item[keys[index]]
        used_indices.add(index)
    extra: dict = {}
    for index, key in enumerate(keys):
        if index in used_indices:
            continue
        value = item[key]
        if isinstance(value, (list, tuple)):
            extra[str(key)] = ", ".join(str(part).strip() for part in value if str(part).strip())
        elif value is not None:
            extra[str(key)] = value
    return values, extra


def extra_columns(record: dict, mapping: dict[str, int]) -> dict:
    used = set(mapping.values())
    extra: dict = {}
    headers = record.get("headers") or []
    row = record.get("row") or []
    for index, header in enumerate(headers):
        if not str(header).strip() or index in used:
            continue
        extra[str(header)] = row[index] if index < len(row) else ""
    return extra


# -------------------------------------------------------------- classification

def _matches(headers: list, aliases: dict[str, list[str]]) -> int:
    lookup = _header_lookup(headers)
    count = 0
    for options in aliases.values():
        if any(
            (docs.normalize_header(option) in lookup) or (_compact(option) in lookup)
            for option in options
        ):
            count += 1
    return count


def _name_text(filename: str, sheet: str = "") -> str:
    return f"{filename} {sheet}".lower().replace("_", " ").replace("-", " ")


# -------------------------------------------------------------- sheet plans

TYPE_COLUMN_ALIASES = [
    "type",
    "row type",
    "entity type",
    "record type",
    "item type",
    "kind",
    "category",
    "class",
]

_TYPE_KIND_MAP = {
    "character": "characters",
    "characters": "characters",
    "char": "characters",
    "chars": "characters",
    "cast": "characters",
    "cast member": "characters",
    "person": "characters",
    "people": "characters",
    "actor": "characters",
    "protagonist": "characters",
    "environment": "environments",
    "environments": "environments",
    "env": "environments",
    "envs": "environments",
    "location": "environments",
    "locations": "environments",
    "set": "environments",
    "sets": "environments",
    "place": "environments",
    "scene": "scenes",
    "scenes": "scenes",
    "master shot": "master_shots",
    "master shots": "master_shots",
    "mastershot": "master_shots",
    "mastershots": "master_shots",
    "ms": "master_shots",
    "production shot": "production_shots",
    "production shots": "production_shots",
    "shot": "production_shots",
    "shots": "production_shots",
}


def type_column_index(headers: list) -> int | None:
    compact_aliases = {_compact(alias) for alias in TYPE_COLUMN_ALIASES}
    for index, header in enumerate(headers):
        norm = docs.normalize_header(header)
        short = _compact(header)
        if norm in TYPE_COLUMN_ALIASES or short in compact_aliases:
            return index
    return None


def classify_type_value(value) -> str | None:
    text = docs.normalize_header(value)
    if not text:
        return None
    if text in _TYPE_KIND_MAP:
        return _TYPE_KIND_MAP[text]
    short = _compact(text)
    for key, kind in _TYPE_KIND_MAP.items():
        if _compact(key) == short:
            return kind
    return None


def _header_signals(headers: list) -> dict:
    lookup = _header_lookup(headers)

    def has(options: list[str]) -> bool:
        return any(
            docs.normalize_header(option) in lookup or _compact(option) in lookup
            for option in options
        )

    prod_id = has(PRODUCTION_SHOT_ALIASES["shot"])
    prod_specific = any(
        has(PRODUCTION_SHOT_ALIASES[field])
        for field in (
            "take",
            "master_shot_ref",
            "camera_movement",
            "camera_angle",
            "props",
        )
    ) or (has(PRODUCTION_SHOT_ALIASES["lighting"]) and prod_id)
    env_specific = has(ENVIRONMENT_ALIASES["layout"]) or has(
        ENVIRONMENT_ALIASES["lighting"]
    )
    char_specific = has(
        [
            "appearance",
            "physical description",
            "outfit",
            "costume",
            "wardrobe",
            "clothing",
            "dress",
            "looks",
            "look",
            "visual description",
        ]
    )
    scene_usable = has(SCENE_ALIASES["scene"]) and any(
        has(SCENE_ALIASES[field])
        for field in ("heading", "location", "time", "characters")
    )
    return {
        "prod_id": prod_id,
        "prod_specific": prod_specific,
        "env_specific": env_specific,
        "char_specific": char_specific,
        "scene_cols": any(
            has(SCENE_ALIASES[field])
            for field in ("scene", "heading", "location", "time")
        ),
        "scene_usable": scene_usable,
        "scene_score": _matches(headers, SCENE_ALIASES),
        "char_score": _matches(headers, CHARACTER_ALIASES),
        "env_score": _matches(headers, ENVIRONMENT_ALIASES),
        "master_score": _matches(headers, MASTER_SHOT_ALIASES),
        "prod_score": _matches(headers, PRODUCTION_SHOT_ALIASES),
        "has_master_id": has(MASTER_SHOT_ALIASES["id"]),
        "has_master_prompt": has(MASTER_SHOT_ALIASES["prompt"]),
    }


def _has_header(headers: list, target: str) -> bool:
    """Check if any header normalizes to the target name."""
    for h in headers:
        nh = docs.normalize_header(h)
        cc = _compact(h)
        if nh == target or cc == target:
            return True
    return False


def classify_headers(headers: list) -> str | None:
    """Classify columns only. Returns kind, 'mixed', or None."""
    lookup = _header_lookup(headers)

    # SHEET-1: recognize real MasterShot and Production Shots columns regardless of
    # tab name or filename.
    has_banked_ref = "bankedref" in lookup or _has_header(headers, "banked ref")
    has_script_chars = "scriptcharacters" in lookup or "scriptcharacter" in lookup
    has_camera_prompt = any("cameraprompt" in k for k in lookup)
    has_shot_hash = any(str(h or "").strip().lower() in {"shot #", "shot#"} for h in headers)
    has_unified_master_prompt = any("unifiedmasterprompt" in k for k in lookup)
    has_sno = "sno" in lookup
    has_env_url = "environmenturl" in lookup or "envurl" in lookup
    has_char_url = any(re.fullmatch(r"char\d+url", k) for k in lookup)

    if (has_shot_hash or has_banked_ref or has_script_chars or has_camera_prompt) and not has_unified_master_prompt:
        if has_shot_hash or has_banked_ref or _has_header(headers, "shot") or _has_header(headers, "scene"):
            return "production_shots"
    if has_unified_master_prompt or (has_sno and (has_env_url or has_char_url)):
        return "master_shots"

    # ING-3: specific header combinations take priority
    # 1. Name | Prompt | Image Link -> characters (but not if Scene/Shot dominate)
    has_name = _has_header(headers, "name")
    has_prompt = _has_header(headers, "prompt")
    has_image_link = _has_header(headers, "image link") or any(
        "image link" in (docs.normalize_header(h) or "").lower() for h in headers
    )
    has_mastershot_id = _has_header(headers, "master shot id")
    has_scene = _has_header(headers, "scene")
    has_shot = _has_header(headers, "shot")

    # ING-3: Name | Prompt | Image Link -> characters
    # (only if Master Shot ID is not present and Scene/Shot are not both present)
    if has_name and has_prompt and has_image_link and not has_mastershot_id:
        if not (has_scene and has_shot):
            return "characters"

    # ING-3: Master Shot ID | Scene | ... -> master_shots
    if has_mastershot_id and has_scene and not has_shot:
        return "master_shots"

    # ING-3: Scene | Shot | ... -> production_shots
    # (if not already caught as master_shots above)
    if has_scene and has_shot and not has_mastershot_id:
        return "production_shots"

    signals = _header_signals(headers)
    prod_id = signals["prod_id"]
    prod_specific = signals["prod_specific"]
    env_specific = signals["env_specific"]
    char_specific = signals["char_specific"]
    scene_usable = signals["scene_usable"]

    if char_specific and env_specific:
        return "mixed"
    if prod_id and prod_specific:
        return "production_shots"
    if prod_specific and signals["scene_cols"] and signals["prod_score"] >= signals["master_score"]:
        return "production_shots"
    if env_specific and not char_specific and not prod_id and not scene_usable:
        return "environments"
    if char_specific and not env_specific and not prod_id:
        return "characters"
    if scene_usable and not prod_specific and not prod_id:
        return "scenes"
    if signals["master_score"] >= 2 and not prod_specific:
        if signals["has_master_id"] or signals["has_master_prompt"]:
            return "master_shots"
    return None


def classify_name(text: str) -> str | None:
    """Classify by sheet or file name. Returns kind, 'mixed', or None."""
    lowered = str(text or "").lower().replace("_", " ").replace("-", " ")
    lowered = re.sub(r"\.[a-z0-9]{1,5}$", "", lowered)
    compact = _compact(lowered)
    has_char = bool(
        re.search(r"\b(characters?|cast|people|persons?)\b", lowered)
        or "character" in compact
    )
    has_env = bool(
        re.search(r"\b(environments?|locations?|sets?|places?)\b", lowered)
        or "environment" in compact
    )
    if has_char and has_env:
        return "mixed"
    if ("master" in lowered and "shot" in lowered) or "mastershot" in compact:
        return "master_shots"
    if (
        ("production" in lowered and "shot" in lowered)
        or "shot division" in lowered
        or "production shot" in lowered
        or "prod shot" in lowered
    ):
        return "production_shots"
    if has_char:
        return "characters"
    if has_env:
        return "environments"
    if re.search(r"\b(scenes?|structured script|structured scene)\b", lowered):
        return "scenes"
    return None


def classify_table(headers: list, filename: str = "", sheet: str = "") -> str | None:
    """Classify a table from headers first, then sheet name, then filename."""
    header_kind = classify_headers(headers)
    if header_kind == "mixed":
        return None
    if header_kind:
        return header_kind
    sheet_kind = classify_name(sheet) if sheet else None
    if sheet_kind == "mixed":
        return None
    if sheet_kind:
        return sheet_kind
    file_kind = classify_name(filename) if filename else None
    if file_kind == "mixed":
        return None
    return file_kind


def classify_sheet_plan(
    headers: list, rows: list[list], filename: str = "", sheet: str = ""
) -> dict:
    """Return {'mode': 'single'|'split'|'none', 'kind', 'type_index'} for a sheet."""
    type_idx = type_column_index(headers)
    known_row_kinds: list[str] = []
    if type_idx is not None:
        for row in rows:
            value = row[type_idx] if type_idx < len(row) else ""
            kind = classify_type_value(value)
            if kind:
                known_row_kinds.append(kind)
    header_kind = classify_headers(headers)
    sheet_kind = classify_name(sheet) if sheet else None
    file_kind = classify_name(filename) if filename else None
    mixed_signal = "mixed" in (header_kind, sheet_kind, file_kind)

    if type_idx is not None and (mixed_signal or len(set(known_row_kinds)) > 1):
        if known_row_kinds:
            return {"mode": "split", "kind": None, "type_index": type_idx}
        return {"mode": "none", "kind": None, "type_index": type_idx}
    if mixed_signal and header_kind == "mixed":
        return {"mode": "none", "kind": None, "type_index": type_idx}
    if header_kind and header_kind != "mixed":
        return {"mode": "single", "kind": header_kind, "type_index": type_idx}
    if sheet_kind and sheet_kind != "mixed":
        return {"mode": "single", "kind": sheet_kind, "type_index": type_idx}
    if file_kind and file_kind != "mixed":
        return {"mode": "single", "kind": file_kind, "type_index": type_idx}
    if type_idx is not None and known_row_kinds:
        return {"mode": "single", "kind": known_row_kinds[0], "type_index": type_idx}
    return {"mode": "none", "kind": None, "type_index": type_idx}


def decode_text(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _extract_rich_text(ext: str, data: bytes) -> str | None:
    if ext in {".txt", ".md", ".markdown", ".fountain"}:
        return decode_text(data)
    if ext in {".docx", ".pdf"}:
        try:
            if ext == ".docx":
                if not zipfile.is_zipfile(io.BytesIO(data)):
                    return None
                from app.services.documents import extract_document

                result = extract_document(ext, data)
                if result.get("status") == "ready":
                    return result.get("text")
            else:
                if not data.lstrip().startswith(b"%PDF-"):
                    return None
                from app.services.documents import extract_document

                result = extract_document(ext, data)
                if result.get("status") == "ready":
                    return result.get("text")
        except Exception:
            return None
    return None


def classify_text(text: str, filename: str) -> str | None:
    lines = text.splitlines()
    if any(docs.parse_scene_heading(line) for line in lines if line.strip()):
        return "screenplay"
    name = _name_text(filename)
    lowered = text.lower()
    if re.search(r"(?im)^\s*(appearance|physical description|costume|outfit|wardrobe)\s*[:\\-]", text):
        return "characters"
    if re.search(r"(?im)^\s*(layout|lighting|atmosphere)\s*[:\\-]", text):
        return "environments"
    if any(token in name for token in ("character", "cast")):
        return "characters"
    if any(token in name for token in ("environment", "location", " sets")):
        return "environments"
    if "screenplay" in name or "script" in name:
        return "screenplay" if lowered.strip() else None
    return None


def _json_category(value: dict) -> str | None:
    keys = list(value.keys())
    char_score = _matches(keys, CHARACTER_ALIASES)
    env_score = _matches(keys, ENVIRONMENT_ALIASES)
    scene_score = _matches(keys, SCENE_ALIASES)
    prod_score = _matches(keys, PRODUCTION_SHOT_ALIASES)
    master_score = _matches(keys, MASTER_SHOT_ALIASES)
    lookup = _header_lookup(keys)

    def has(options: list[str]) -> bool:
        return any(
            docs.normalize_header(option) in lookup or _compact(option) in lookup
            for option in options
        )

    if has(ENVIRONMENT_ALIASES["layout"]) or has(ENVIRONMENT_ALIASES["lighting"]):
        if env_score >= 2:
            return "environments"
    if prod_score >= 3:
        return "production_shots"
    if char_score >= 2 and (
        has(CHARACTER_ALIASES["appearance"]) or has(CHARACTER_ALIASES["outfit"])
    ):
        return "characters"
    if env_score >= 2 and (
        has(ENVIRONMENT_ALIASES["layout"]) or has(ENVIRONMENT_ALIASES["lighting"])
    ):
        return "environments"
    if scene_score >= 2:
        return "scenes"
    if master_score >= 2:
        return "master_shots"
    if char_score >= 2:
        return "characters"
    if env_score >= 2:
        return "environments"
    return None


BUNDLE_KEYS = {
    "characters": "characters",
    "character": "characters",
    "cast": "characters",
    "environments": "environments",
    "environment": "environments",
    "locations": "environments",
    "scenes": "scenes",
    "scene_list": "scenes",
    "master_shots": "master_shots",
    "mastershots": "master_shots",
    "master shots": "master_shots",
    "production_shots": "production_shots",
    "production shots": "production_shots",
    "shots": "production_shots",
}


def classify_json(parsed, filename: str) -> str | None:
    name = _name_text(filename)
    if isinstance(parsed, dict):
        found = []
        for key in parsed:
            kind = BUNDLE_KEYS.get(docs.normalize_header(key))
            if kind and isinstance(parsed[key], list):
                found.append(kind)
        if found:
            unique = list(dict.fromkeys(found))
            return "+".join(unique)
        # A list nested under a wrapper such as {"data": [...]}.
        for key in ("scenes", "scene_list", "data", "rows"):
            if isinstance(parsed.get(key), list):
                return classify_json(parsed[key], filename)
        if _json_category(parsed):
            return _json_category(parsed)
        if any(token in name for token in ("environment", "location", "set")):
            return "environments"
        if any(token in name for token in ("character", "cast")):
            return "characters"
        return None
    if isinstance(parsed, list):
        if not parsed:
            return None
        if all(isinstance(item, dict) for item in parsed):
            headers: list[str] = []
            for item in parsed[:5]:
                headers.extend(str(key) for key in item.keys())
            return classify_table(headers, filename)
        return None
    return None


def classify_file(filename: str, data: bytes) -> str | None:
    """Return the detected kind for one in-memory file, or None."""
    ext = Path(filename).suffix.lower()
    if ext in {".csv", ".xlsx"}:
        try:
            records = docs.read_table_rows(ext, data)
        except Exception:
            return None
        if not records:
            return None
        by_sheet: dict[str, list[dict]] = {}
        order: list[str] = []
        for record in records:
            sheet = record["sheet"]
            if sheet not in by_sheet:
                by_sheet[sheet] = []
                order.append(sheet)
            by_sheet[sheet].append(record)
        kinds: list[str] = []
        for sheet in order:
            sheet_records = by_sheet[sheet]
            headers = sheet_records[0]["headers"]
            rows = [record.get("row") or [] for record in sheet_records]
            plan = classify_sheet_plan(headers, rows, filename=filename, sheet=sheet)
            if plan["mode"] == "split":
                type_idx = plan["type_index"]
                for row in rows:
                    value = row[type_idx] if type_idx < len(row) else ""
                    kind = classify_type_value(value)
                    if kind and kind not in kinds:
                        kinds.append(kind)
            elif plan["mode"] == "single":
                kind = plan["kind"]
                if kind and kind not in kinds:
                    kinds.append(kind)
        return "+".join(kinds) if kinds else None
    if ext == ".json":
        try:
            parsed = json.loads(decode_text(data))
        except Exception:
            return None
        return classify_json(parsed, filename)
    text = _extract_rich_text(ext, data)
    if text is not None:
        return classify_text(text, filename)
    return None
