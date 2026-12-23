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
    ],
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
        "shot id",
        "production shot id",
        "shot key",
        "shot code",
        "shot no",
        "shot number",
    ],
    "take": ["take", "take no", "take number", "take id"],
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
    "characters": ["characters", "character", "cast", "subjects", "who"],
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
    ],
}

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


def classify_table(headers: list, filename: str = "", sheet: str = "") -> str | None:
    """Classify a table from its filename, sheet name and headers."""
    name = _name_text(filename, sheet)
    compact_name = _compact(name)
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
    char_specific = has(CHARACTER_ALIASES["appearance"]) or has(
        CHARACTER_ALIASES["outfit"]
    )
    has_scene_cols = any(
        has(SCENE_ALIASES[field])
        for field in ("scene", "heading", "location", "time")
    )
    scene_usable = has(SCENE_ALIASES["scene"]) and any(
        has(SCENE_ALIASES[field])
        for field in ("heading", "location", "time", "characters")
    )
    scene_score = _matches(headers, SCENE_ALIASES)
    char_score = _matches(headers, CHARACTER_ALIASES)
    env_score = _matches(headers, ENVIRONMENT_ALIASES)
    master_score = _matches(headers, MASTER_SHOT_ALIASES)
    prod_score = _matches(headers, PRODUCTION_SHOT_ALIASES)

    # Strong filename signals come first.
    if ("master" in name and "shot" in name) or "mastershot" in compact_name:
        return "master_shots"
    if (
        ("production" in name and "shot" in name)
        or "shot division" in name
        or "production shot" in name
        or "prod shot" in name
    ):
        return "production_shots"
    if any(token in name for token in ("environment", "locations", "location")) and not prod_id:
        return "environments"
    if any(token in name for token in ("character", "cast")) and not prod_id:
        return "characters"
    if any(token in name for token in ("scene", "structured script", "structured scene")) and not prod_id:
        return "scenes"

    # Header signals.
    if prod_id and prod_specific:
        return "production_shots"
    if prod_specific and has_scene_cols and prod_score >= master_score:
        return "production_shots"
    if env_specific and env_score >= 2 and not scene_usable and not prod_id:
        return "environments"
    if char_specific and char_score >= 2 and not scene_usable and not prod_id:
        return "characters"
    if scene_usable and not prod_specific and not prod_id:
        return "scenes"
    if master_score >= 2 and not prod_specific:
        if has(MASTER_SHOT_ALIASES["id"]) or has(MASTER_SHOT_ALIASES["prompt"]):
            return "master_shots"
    if ("production" in name or "shots" in name or "shot" in name) and (
        prod_id or master_score >= 1
    ):
        return "production_shots" if prod_specific or "production" in name else "master_shots"
    return None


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
        by_sheet: dict[str, list[str]] = {}
        order: list[str] = []
        for record in records:
            sheet = record["sheet"]
            if sheet not in by_sheet:
                by_sheet[sheet] = record["headers"]
                order.append(sheet)
        kinds = []
        for sheet in order:
            kind = classify_table(by_sheet[sheet], filename=filename, sheet=sheet)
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
