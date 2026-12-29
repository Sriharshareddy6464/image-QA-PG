"""Deterministic project ingestion: files -> project.v1 JSON.

No model calls, no downloads and no network access. Every value keeps its
file/sheet/row source, missing values become null plus a gap, and matched
references only use an exact ID or exact name.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from app.services import document_intelligence as docs
from app.services.ingest.classifier import (
    ALIASES_BY_KIND,
    BUNDLE_KEYS,
    URL_RE,
    _extract_rich_text,
    _json_category,
    classify_sheet_plan,
    classify_table,
    classify_text,
    classify_type_value,
    decode_text,
    extra_columns,
    map_dict,
    map_fields,
)

SCHEMA_FIELDS = {
    "characters": ["id", "name", "appearance", "outfit", "prompt"],
    "environments": ["id", "name", "layout", "lighting", "prompt"],
    "scenes": ["scene", "heading", "location", "time", "characters"],
    "master_shots": ["id", "scene", "prompt"],
    "production_shots": [
        "scene",
        "shot",
        "take",
        "master_shot_ref",
        "characters",
        "environment",
        "props",
        "lighting",
        "shot_type",
        "camera_movement",
        "camera_angle",
        "prompt",
    ],
    "setups": ["id", "environment", "characters", "time", "master_shot_refs", "shots", "derived", "source"],
}

LIST_FIELDS = {
    "scenes": {"characters"},
    "production_shots": {"characters", "props"},
    "setups": {"characters", "shots"},
}

FIELD_GAP_NAMES = {
    "camera_movement": "camera movement",
    "camera_angle": "camera angle",
    "master_shot_ref": "master shot ref",
    "shot_type": "shot type",
}

QUESTION_TEMPLATES = {
    "appearance": "What does {item} look like?",
    "outfit": "What does {item} wear?",
    "layout": "What is the layout of {item}?",
    "lighting": "What is the lighting for {item}?",
    "heading": "What is the scene heading for {item}?",
    "location": "Where is {item}?",
    "time": "What time of day is {item}?",
    "characters": "Which characters appear in {item}?",
    "props": "Which props are in {item}?",
    "take": "What take number is {item}?",
    "master_shot_ref": "Which master shot does {item} reference?",
    "environment": "Which environment is used for {item}?",
    "shot_type": "What shot type is {item}?",
    "camera_movement": "What camera movement is used for {item}?",
    "camera_angle": "What camera angle is used for {item}?",
    "prompt": "What is the image prompt for {item}?",
    "id": "What is the id for {item}?",
    "name": "What is the name of {item}?",
    "scene": "Which scene is {item} in?",
    "shot": "What is the shot identifier for {item}?",
}


def _clean_value(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, list):
        parts = [_clean_value(part) for part in value]
        text = ", ".join(part for part in parts if part)
        return text or None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = str(value).strip()
    return text or None


def _as_int(value) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if value.is_integer() else None
    text = str(value).strip()
    if not text:
        return None
    if re.fullmatch(r"[+-]?0*\d+", text):
        return int(text)
    if re.fullmatch(r"[+-]?0*\d+\.0+", text):
        return int(float(text))
    return None


def _plain_key(value) -> str | None:
    text = _clean_value(value)
    if text is None:
        return None
    collapsed = " ".join(text.split()).casefold()
    return collapsed or None


_SCENE_ID_RE = re.compile(r"^(?:scene|sc|s)?[\s._\-]*0*(\d+)$", re.I)
_SHOT_ID_RE = re.compile(r"^(?:shot|sh)[\s._\-]*0*(\d+)$", re.I)
_MASTER_ID_RE = re.compile(r"^(?:master[\s._\-]*shot|mastershot|ms|m)?[\s._\-]*0*(\d+)$", re.I)
_COMPOSITE_SHOT_RE = re.compile(
    r"^(?:(?:scene|sc|s)[\s._\-]*0*(\d+)[\s._\-]*)?"
    r"(?:shot|sh)[\s._\-]*0*(\d+)$",
    re.I,
)


def _normalize_scene_key(value) -> tuple | None:
    number = _as_int(value)
    if number is not None:
        return ("scene", number)
    text = _clean_value(value)
    if text is None:
        return None
    if text.lower().startswith(("sh", "shot")):
        return None
    match = _SCENE_ID_RE.fullmatch(text)
    if match:
        return ("scene", int(match.group(1)))
    return ("scene_raw", " ".join(text.split()).casefold())


def _normalize_shot_key(value) -> tuple | None:
    number = _as_int(value)
    if number is not None:
        return ("shot", number)
    text = _clean_value(value)
    if text is None:
        return None
    composite = _COMPOSITE_SHOT_RE.fullmatch(text)
    if composite and composite.group(2) is not None:
        return ("shot", int(composite.group(2)))
    match = _SHOT_ID_RE.fullmatch(text)
    if match:
        return ("shot", int(match.group(1)))
    return ("shot_raw", " ".join(text.split()).casefold())


def _normalize_master_key(value) -> tuple | None:
    number = _as_int(value)
    if number is not None:
        return ("master", number)
    text = _clean_value(value)
    if text is None:
        return None
    match = _MASTER_ID_RE.fullmatch(text)
    if match:
        return ("master", int(match.group(1)))
    return ("master_raw", " ".join(text.split()).casefold())


_SHOT_ID_SCENE_RE = re.compile(
    r"^\s*(.+?)[\s._\-]*(?:shot|sh)[\s._\-]*\d+\s*$",
    re.I,
)


def _scene_ref_from_shot_id(value) -> str | None:
    text = _clean_value(value)
    if not text:
        return None
    match = _SHOT_ID_SCENE_RE.match(text)
    if not match:
        return None
    prefix = match.group(1).strip(" ._-")
    if prefix and re.search(r"\d", prefix):
        return prefix
    return None


def _number_or_original(value):
    cleaned = _clean_value(value)
    if cleaned is None:
        return None
    number = _as_int(cleaned)
    return number if number is not None else cleaned


def _normalize_take_key(value) -> tuple | None:
    number = _as_int(value)
    if number is not None:
        return ("take", number)
    text = _clean_value(value)
    if text is None:
        return None
    return ("take_raw", " ".join(text.split()).casefold())


def _split_tokens(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        tokens: list[str] = []
        for item in value:
            text = _clean_value(item)
            if text:
                tokens.extend(_split_tokens(text))
        return tokens
    text = str(value).strip()
    if not text:
        return []
    parts = re.split(r"[,;|/\n]+|\s+&\s+|\s+and\s+", text, flags=re.I)
    return [part.strip() for part in parts if part.strip()]


def _source(filename: str, sheet: str | None, row: int | None) -> dict:
    return {"file": filename, "sheet": sheet, "row": row}


def _add_link(
    links: list[dict],
    url: str,
    *,
    file: str,
    sheet,
    row,
    column=None,
    column_index=None,
) -> None:
    url = str(url or "").strip().rstrip(".,;:!?)]}")
    if not url:
        return
    key = (url, file, sheet, row, column)
    for existing in links:
        if (
            existing.get("url") == key[0]
            and existing.get("file") == key[1]
            and existing.get("sheet") == key[2]
            and existing.get("row") == key[3]
            and existing.get("column") == key[4]
        ):
            return
    link = {
        "url": url,
        "file": file,
        "sheet": sheet,
        "row": row,
        "column": column,
    }
    if column_index is not None:
        link["column_index"] = column_index
    links.append(link)


def _collect_links(
    raw_links,
    values: dict | None,
    source: dict,
    *,
    scan_values: bool = False,
) -> list[dict]:
    links: list[dict] = []
    for item in raw_links or []:
        if isinstance(item, dict):
            _add_link(
                links,
                item.get("url", ""),
                file=source["file"],
                sheet=item.get("sheet", source["sheet"]),
                row=item.get("row", source["row"]),
                column=item.get("column"),
                column_index=item.get("column_index"),
            )
        elif isinstance(item, str):
            for match in URL_RE.finditer(item):
                _add_link(
                    links,
                    match.group(0),
                    file=source["file"],
                    sheet=source["sheet"],
                    row=source["row"],
                    column=None,
                )

    def scan(value) -> None:
        if value is None:
            return
        if isinstance(value, dict):
            if any(key in value for key in ("url", "href", "link")):
                url = value.get("url") or value.get("href") or value.get("link")
                if isinstance(url, str):
                    for match in URL_RE.finditer(url):
                        _add_link(
                            links,
                            match.group(0),
                            file=source["file"],
                            sheet=source["sheet"],
                            row=source["row"],
                            column=None,
                        )
            for key, nested in value.items():
                if key not in ("url", "href", "link"):
                    scan(nested)
        elif isinstance(value, (list, tuple)):
            for nested in value:
                scan(nested)
        elif isinstance(value, str):
            for match in URL_RE.finditer(value):
                _add_link(
                    links,
                    match.group(0),
                    file=source["file"],
                    sheet=source["sheet"],
                    row=source["row"],
                    column=None,
                )

    if scan_values and values:
        for value in values.values():
            scan(value)
    return links


def _coerce_files(files) -> list[tuple[str, bytes]]:
    if isinstance(files, dict):
        items = [{"filename": key, "data": value} for key, value in files.items()]
    else:
        items = list(files or [])
    result: list[tuple[str, bytes]] = []
    for item in items:
        if isinstance(item, dict):
            filename = (
                item.get("filename")
                or item.get("file_name")
                or item.get("name")
                or item.get("path")
            )
            data = None
            for key in ("data", "content", "text", "bytes", "body"):
                if key in item:
                    data = item[key]
                    break
            filename = str(filename or "unknown")
            if isinstance(data, str):
                data = data.encode("utf-8")
            elif data is None:
                data = b""
            else:
                data = bytes(data)
            result.append((Path(filename).name, data))
        elif isinstance(item, (str, Path)):
            path = Path(item)
            result.append((path.name, path.read_bytes()))
        elif isinstance(item, (tuple, list)) and len(item) == 2:
            filename, data = item
            if isinstance(data, str):
                data = data.encode("utf-8")
            result.append((Path(str(filename)).name, bytes(data)))
        elif hasattr(item, "filename") and hasattr(item, "read"):
            data = item.read()
            result.append((Path(str(item.filename)).name, bytes(data)))
        else:
            raise TypeError(f"Unsupported file entry: {type(item).__name__}")
    return result


# ------------------------------------------------------------ raw extraction

def _character_record(
    values: dict,
    extra: dict,
    links: list[dict],
    source: dict,
    formula_fields: dict | None = None,
) -> dict:
    record = {
        "id": _clean_value(values.get("id")),
        "name": _clean_value(values.get("name")),
        "appearance": _clean_value(values.get("appearance")),
        "outfit": _clean_value(values.get("outfit")),
        "prompt": _clean_value(values.get("prompt")),
        "links": links,
        "extra": extra,
        "source": source,
    }
    if formula_fields:
        record["formula_fields"] = dict(formula_fields)
    return record


def _environment_record(
    values: dict,
    extra: dict,
    links: list[dict],
    source: dict,
    formula_fields: dict | None = None,
) -> dict:
    record = {
        "id": _clean_value(values.get("id")),
        "name": _clean_value(values.get("name")),
        "layout": _clean_value(values.get("layout")),
        "lighting": _clean_value(values.get("lighting")),
        "prompt": _clean_value(values.get("prompt")),
        "links": links,
        "extra": extra,
        "source": source,
    }
    if formula_fields:
        record["formula_fields"] = dict(formula_fields)
    return record


def _scene_record(
    values: dict,
    extra: dict,
    source: dict,
    formula_fields: dict | None = None,
) -> dict:
    record = {
        "scene": _clean_value(values.get("scene")),
        "heading": _clean_value(values.get("heading")),
        "location": _clean_value(values.get("location")),
        "time": _clean_value(values.get("time")),
        "characters": _split_tokens(values.get("characters")),
        "extra": extra,
        "source": source,
    }
    if formula_fields:
        record["formula_fields"] = dict(formula_fields)
    return record


def _master_record(
    values: dict,
    extra: dict,
    links: list[dict],
    source: dict,
    formula_fields: dict | None = None,
) -> dict:
    record = {
        "id": _clean_value(values.get("id")),
        "scene": _clean_value(values.get("scene")),
        "prompt": _clean_value(values.get("prompt")),
        "links": links,
        "extra": extra,
        "source": source,
    }
    if formula_fields:
        record["formula_fields"] = dict(formula_fields)
    return record


_REUSE_SHOT_RE = re.compile(r"reuse\s*(?:shot\s*)?#?\s*(\d+)", re.I)
_MASTER_COUNT_RE = re.compile(
    r"(?:there\s+are\s+)?exactly\s+(\d+)\s+(?:distinct\s+)?(?:characters?|people|persons?)"
    r"|character\s+seating\s*\(\s*exactly\s+(\d+)\s*\)",
    re.I,
)
_MASTER_PERSON_RE = re.compile(
    r"([A-Z][A-Za-z][A-Za-z0-9'\-]{0,24})\s*:\s*\d{1,3}\s*(?:yo|y\.?o\.?|years?\s*old)\b"
)


def is_empty_sheet_token(value) -> bool:
    text = _clean_value(value)
    if text is None:
        return True
    return text.strip().casefold() in {"n/a", "na", "none", "-"}


def parse_reuse_ref(value) -> int | None:
    text = _clean_value(value)
    if not text:
        return None
    if re.search(r"\bnew\b", text, re.I) and "reuse" not in text.lower():
        return None
    match = _REUSE_SHOT_RE.search(text)
    if match:
        return int(match.group(1))
    return None


def parse_people_and_insert(value) -> tuple[list[str], bool]:
    text = _clean_value(value)
    if not text or is_empty_sheet_token(text):
        return [], False
    if text.strip().casefold() in {"visual insert", "visual inserts", "[visual insert]"} or (
        "visual insert" in text.casefold()
    ):
        return [], True
    tokens = [
        tok.strip()
        for tok in _split_tokens(text)
        if tok.strip() and not is_empty_sheet_token(tok)
    ]
    return tokens, False


def parse_master_prompt_people(prompt: str | None) -> tuple[list[str], int | None]:
    text = str(prompt or "").strip()
    if not text:
        return [], None
    count_match = _MASTER_COUNT_RE.search(text)
    count = int(count_match.group(1) or count_match.group(2)) if count_match else None
    names: list[str] = []
    for match in _MASTER_PERSON_RE.finditer(text):
        name = match.group(1).strip()
        if name and name not in names:
            names.append(name)
    return names, count


def _production_record(
    values: dict,
    extra: dict,
    links: list[dict],
    source: dict,
    formula_fields: dict | None = None,
) -> dict:
    shot_id = _clean_value(values.get("shot"))
    raw_scene = _clean_value(values.get("scene"))
    raw_time = _clean_value(values.get("time"))
    raw_chars_value = values.get("characters")
    people, is_insert = parse_people_and_insert(raw_chars_value)
    raw = {
        "scene": raw_scene,
        "characters": _split_tokens(raw_chars_value),
        "environment": _clean_value(values.get("environment")),
        "master_shot_ref": _clean_value(values.get("master_shot_ref")),
        "time": raw_time,
    }
    scene_ref = raw_scene or _scene_ref_from_shot_id(shot_id)
    record = {
        "scene": scene_ref,
        "shot": shot_id,
        "take": _clean_value(values.get("take")),
        "type": _clean_value(values.get("type")),
        "reuse_of": parse_reuse_ref(values.get("reuse_of")),
        "is_insert": is_insert,
        "people": people,
        "line": _clean_value(values.get("line")),
        "camera_prompt": _clean_value(values.get("camera_prompt")),
        "master_shot_ref": _clean_value(values.get("master_shot_ref")),
        "characters": list(raw["characters"]),
        "environment": _clean_value(values.get("environment")),
        "props": _split_tokens(values.get("props")),
        "lighting": _clean_value(values.get("lighting")),
        "shot_type": _clean_value(values.get("shot_type")),
        "camera_movement": _clean_value(values.get("camera_movement")),
        "camera_angle": _clean_value(values.get("camera_angle")),
        "prompt": _clean_value(values.get("prompt")),
        "raw": raw,
        "links": links,
        "extra": extra,
        "source": source,
    }
    if formula_fields:
        record["formula_fields"] = dict(formula_fields)
    return record


def _store_record(
    store: dict,
    kind: str,
    values: dict,
    extra: dict,
    links,
    source: dict,
    formula_fields: dict | None = None,
) -> None:
    if kind == "characters":
        store["characters"].append(
            _character_record(values, extra, links, source, formula_fields)
        )
    elif kind == "environments":
        store["environments"].append(
            _environment_record(values, extra, links, source, formula_fields)
        )
    elif kind == "scenes":
        store["scenes"].append(
            _scene_record(values, extra, source, formula_fields)
        )
    elif kind == "master_shots":
        store["master_shots"].append(
            _master_record(values, extra, links, source, formula_fields)
        )
    elif kind == "production_shots":
        store["production_shots"].append(
            _production_record(values, extra, links, source, formula_fields)
        )


REQUIRED_GAP_FIELDS = {"scene", "shot", "characters", "environment", "prompt"}


def _gap_level(field: str) -> str:
    return "required" if field in REQUIRED_GAP_FIELDS else "optional"


def _group_gaps(gaps: list[dict]) -> list[dict]:
    grouped: list[dict] = []
    by_key: dict[tuple, dict] = {}
    for gap in gaps:
        key = gap.pop("_group", None)
        if key is not None and key in by_key:
            by_key[key]["items"].append(gap.get("item"))
            continue
        gap["items"] = [gap.get("item")]
        if key is not None:
            by_key[key] = gap
        grouped.append(gap)
    return grouped


def _unclassified_gap(gaps: list[dict], filename: str, sheet=None, row=None) -> None:
    label = filename if not sheet else f"{filename} [{sheet}]"
    gaps.append(
        {
            "item": label,
            "field": "file_type",
            "level": _gap_level("file_type"),
            "question": f"What type of file is '{label}'?",
            "source": _source(filename, sheet, row),
            "_group": ("file_type", label),
        }
    )


def _handle_table(filename: str, data: bytes, ext: str, store: dict, gaps: list[dict]) -> None:
    try:
        records = docs.read_table_rows(ext, data)
    except Exception:
        _unclassified_gap(gaps, filename)
        return
    if not records:
        _unclassified_gap(gaps, filename)
        return
    by_sheet: dict[str, list[dict]] = {}
    order: list[str] = []
    for record in records:
        sheet = record["sheet"]
        if sheet not in by_sheet:
            by_sheet[sheet] = []
            order.append(sheet)
        by_sheet[sheet].append(record)
    for sheet in order:
        rows = by_sheet[sheet]
        headers = rows[0]["headers"]
        plan = classify_sheet_plan(
            headers,
            [record.get("row") or [] for record in rows],
            filename=filename,
            sheet=sheet,
        )
        if plan["mode"] == "none":
            _unclassified_gap(
                gaps,
                filename,
                sheet,
                rows[0].get("row_number"),
            )
            continue
        for record in rows:
            row = record.get("row") or []
            if plan["mode"] == "split":
                type_idx = plan["type_index"]
                type_value = row[type_idx] if type_idx < len(row) else ""
                kind = classify_type_value(type_value)
                if kind is None:
                    label = f"{filename} [{sheet}] row {record.get('row_number')}"
                    gaps.append(
                        {
                            "item": label,
                            "field": "file_type",
                            "level": _gap_level("file_type"),
                            "question": f"What type of row is '{label}'?",
                            "source": _source(filename, sheet, record.get("row_number")),
                            "_group": ("file_type", label),
                        }
                    )
                    continue
            else:
                kind = plan["kind"]
            mapping = map_fields(headers, ALIASES_BY_KIND[kind])
            values = {
                field: (row[index] if index < len(row) else "")
                for field, index in mapping.items()
            }
            source = _source(filename, sheet, record.get("row_number"))
            extra = extra_columns(record, mapping)
            links = _collect_links(record.get("links") or [], None, source)
            formula_fields: dict[str, str] = {}
            for column_index, formula_text in (
                record.get("uncached_formulas") or {}
            ).items():
                field = next(
                    (
                        mapped_field
                        for mapped_field, index in mapping.items()
                        if index + 1 == column_index
                    ),
                    None,
                )
                if field:
                    formula_fields[field] = formula_text
            _store_record(
                store,
                kind,
                values,
                extra,
                links,
                source,
                formula_fields,
            )


# --------------------------------------------------------------- text files

DESC_FIELD_RE = re.compile(
    r"^\s*(appearance|physical description|description|looks|outfit|costume|wardrobe|"
    r"clothing|prompt|character prompt|image prompt|generation prompt|layout|set layout|"
    r"lighting|light|links|link|url|reference|references|ref|refs|atmosphere|weather|"
    r"continuity(?: rules)?|time of day)\s*[:\-–—]\s*(.+)$",
    re.I,
)
DESC_HEADING_RE = re.compile(
    r"^\s*(?:#{1,4}\s*)?(?:\*\*)?([A-Z][A-Za-z0-9 .'\-]{1,60}?)(?:\*\*)?\s*:?\s*$"
)


def _parse_descriptions(text: str, kind: str, filename: str, store: dict) -> None:
    blocks: list[dict] = []
    current: dict | None = None

    def close() -> None:
        nonlocal current
        if current and current["name"]:
            blocks.append(current)
        current = None

    for line_number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        field_match = DESC_FIELD_RE.match(line)
        if field_match:
            if current is not None:
                current["fields"].append(
                    (line_number, field_match.group(1).strip().lower(), field_match.group(2).strip())
                )
                current["lines"].append((line_number, line))
            continue
        heading_match = DESC_HEADING_RE.match(line)
        heading_name = None
        if heading_match and not line.startswith(("(", "-", "*")):
            candidate = heading_match.group(1).strip(" *:")
            lowered = candidate.lower()
            generic = {
                "characters",
                "character descriptions",
                "cast",
                "environments",
                "environment descriptions",
                "locations",
                "sets",
                "production knowledge",
                "descriptions",
            }
            if (
                candidate
                and lowered not in generic
                and (
                    line.startswith("#")
                    or line.startswith("**")
                    or line.endswith(":")
                    or (line.isupper() and len(line) < 60)
                )
            ):
                heading_name = candidate.title() if candidate.isupper() else candidate
        if heading_name:
            close()
            current = {"name": heading_name, "row": line_number, "fields": [], "lines": [(line_number, line)]}
        elif current is not None:
            current["lines"].append((line_number, line))

    close()

    for block in blocks:
        values: dict = {"name": block["name"]}
        extra: dict = {}
        links: list[dict] = []
        plain_lines: list[tuple[int, str]] = []
        aliases = ALIASES_BY_KIND[kind]
        for line_number, field, value in block["fields"]:
            normalized = docs.normalize_header(field)
            mapped = None
            for field_name, options in aliases.items():
                if field_name == "links":
                    continue
                if any(
                    normalized == docs.normalize_header(option)
                    or normalized.replace(" ", "") == re.sub(r"[^a-z0-9]", "", option.lower())
                    for option in options
                ):
                    mapped = field_name
                    break
            if mapped and not values.get(mapped):
                values[mapped] = value
            elif normalized == "links" or normalized in {"link", "url", "reference", "references", "ref", "refs"}:
                for match in URL_RE.finditer(value):
                    _add_link(
                        links,
                        match.group(0),
                        file=filename,
                        sheet=None,
                        row=line_number,
                        column=None,
                    )
            else:
                # Remap common weight aliases such as physical description.
                if normalized == "physical description" and not values.get("appearance"):
                    values["appearance"] = value
                elif normalized in {"costume", "wardrobe", "clothing"} and not values.get("outfit"):
                    values["outfit"] = value
                elif normalized in {"atmosphere", "weather", "continuity", "continuity rules", "time of day"}:
                    extra[field] = value
                elif not values.get("prompt") and "prompt" in normalized:
                    values["prompt"] = value
                else:
                    extra[field] = value
            block["used_lines"] = block.get("used_lines", set()) | {line_number}
        # Plain lines can describe appearance (character) or layout (environment).
        for line_number, line in block["lines"]:
            if any(line_number == used for used in block.get("used_lines", set())):
                continue
            if line_number == block["row"]:
                continue
            if DESC_FIELD_RE.match(line):
                continue
            plain_lines.append((line_number, line))
        if plain_lines:
            joined = " ".join(line for _, line in plain_lines)
            if kind == "characters" and not values.get("appearance"):
                values["appearance"] = joined
            elif kind == "environments" and not values.get("layout"):
                values["layout"] = joined
        for line_number, line in block["lines"]:
            for match in URL_RE.finditer(line):
                _add_link(
                    links,
                    match.group(0),
                    file=filename,
                    sheet=None,
                    row=line_number,
                    column=None,
                )
        source = _source(filename, None, block["row"])
        _store_record(store, kind, values, extra, links, source)


def _screenplay_rows(text: str) -> list[int]:
    return [
        line_number
        for line_number, line in enumerate(text.splitlines(), start=1)
        if line.strip() and docs.parse_scene_heading(line)
    ]


def _handle_text(filename: str, data: bytes, ext: str, store: dict, gaps: list[dict]) -> None:
    text = _extract_rich_text(ext, data)
    if text is None:
        _unclassified_gap(gaps, filename)
        return
    kind = classify_text(text, filename)
    if kind == "screenplay":
        scenes = docs.parse_screenplay(text, asset_id=filename, filename=filename)
        heading_rows = _screenplay_rows(text)
        for index, scene in enumerate(scenes):
            row = heading_rows[index] if index < len(heading_rows) else None
            values = {
                "scene": scene.get("scene_key"),
                "heading": scene.get("scene_heading"),
                "location": scene.get("location"),
                "time": scene.get("time_of_day"),
                "characters": scene.get("characters") or [],
            }
            _store_record(
                store,
                "scenes",
                values,
                {},
                [],
                _source(filename, None, row),
            )
        if not scenes:
            _unclassified_gap(gaps, filename)
    elif kind == "characters":
        _parse_descriptions(text, "characters", filename, store)
    elif kind == "environments":
        _parse_descriptions(text, "environments", filename, store)
    else:
        _unclassified_gap(gaps, filename)


# --------------------------------------------------------------- JSON files

def _add_json_items(items: list, kind: str, filename: str, store: dict) -> None:
    aliases = ALIASES_BY_KIND[kind]
    for position, item in enumerate(items, start=1):
        source = _source(filename, None, position)
        if isinstance(item, dict):
            values, extra = map_dict(item, aliases)
            links = _collect_links(None, values, source, scan_values=True)
            _store_record(store, kind, values, extra, links, source)
        elif isinstance(item, str) and kind in ("characters", "environments"):
            values = {"name": item}
            _store_record(store, kind, values, {}, [], source)


def _handle_json(filename: str, data: bytes, store: dict, gaps: list[dict]) -> None:
    try:
        parsed = json.loads(decode_text(data))
    except Exception:
        _unclassified_gap(gaps, filename)
        return

    if isinstance(parsed, dict):
        found_any = False
        for key, value in parsed.items():
            kind = BUNDLE_KEYS.get(docs.normalize_header(key))
            if kind and isinstance(value, list):
                found_any = True
                _add_json_items(value, kind, filename, store)
        if found_any:
            return
        # Wrapper object such as {"data": [...]}.
        for key in ("scenes", "scene_list", "data", "rows"):
            if isinstance(parsed.get(key), list):
                _handle_json_list(parsed[key], filename, store, gaps)
                return
        # Description object mapping entity names to attributes.
        first_dict = next(
            (value for value in parsed.values() if isinstance(value, dict)), None
        )
        kind = None
        if first_dict is not None:
            kind = _json_category(first_dict)
        if kind is None:
            kind = _json_category(parsed)
        if kind is None:
            name = filename.lower()
            if any(token in name for token in ("environment", "location")):
                kind = "environments"
            elif any(token in name for token in ("character", "cast")):
                kind = "characters"
        if kind in ("characters", "environments"):
            items = []
            for entity_name, body in parsed.items():
                if isinstance(body, dict):
                    item = {"name": entity_name, **body}
                else:
                    item = {"name": entity_name, "description": body}
                items.append(item)
            _add_json_items(items, kind, filename, store)
            return
        if kind is not None:
            _add_json_items([parsed], kind, filename, store)
            return
        _unclassified_gap(gaps, filename)
        return

    if isinstance(parsed, list):
        _handle_json_list(parsed, filename, store, gaps)
        return
    _unclassified_gap(gaps, filename)


def _handle_json_list(parsed: list, filename: str, store: dict, gaps: list[dict]) -> None:
    if not parsed:
        _unclassified_gap(gaps, filename)
        return
    if not all(isinstance(item, dict) for item in parsed):
        _unclassified_gap(gaps, filename)
        return
    headers: list[str] = []
    for item in parsed[:5]:
        headers.extend(str(key) for key in item.keys())
    kind = classify_table(headers, filename=filename) or _json_category(parsed[0])
    if kind not in ALIASES_BY_KIND:
        _unclassified_gap(gaps, filename)
        return
    _add_json_items(parsed, kind, filename, store)


# ------------------------------------------------------- merge, gaps, links

def _is_missing(value) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, tuple, dict)):
        return len(value) == 0
    return False


def _values_differ(existing, new, kind: str, field: str) -> bool:
    if isinstance(existing, list) or isinstance(new, list):
        left = sorted(str(part).strip() for part in (existing or []) if str(part).strip())
        right = sorted(str(part).strip() for part in (new or []) if str(part).strip())
        return left != right
    return str(existing).strip() != str(new).strip()


def _conflict_value(value):
    if isinstance(value, list):
        return ", ".join(str(part) for part in value)
    return value


def _identity_match(kind: str, group: dict, entry: dict) -> bool:
    if kind in ("characters", "environments"):
        left_id = _plain_key(group.get("id"))
        right_id = _plain_key(entry.get("id"))
        if left_id and right_id:
            return left_id == right_id
        left_name = _plain_key(group.get("name"))
        right_name = _plain_key(entry.get("name"))
        return bool(left_name and right_name and left_name == right_name)
    if kind == "scenes":
        left = _normalize_scene_key(group.get("scene"))
        right = _normalize_scene_key(entry.get("scene"))
        return bool(left and right and left == right)
    if kind == "master_shots":
        left = _normalize_master_key(group.get("id"))
        right = _normalize_master_key(entry.get("id"))
        return bool(left and right and left == right)
    if kind == "production_shots":
        scene_left = _normalize_scene_key(group.get("scene"))
        scene_right = _normalize_scene_key(entry.get("scene"))
        shot_left = _normalize_shot_key(group.get("shot"))
        shot_right = _normalize_shot_key(entry.get("shot"))
        take_left = _normalize_take_key(group.get("take"))
        take_right = _normalize_take_key(entry.get("take"))
        return bool(
            shot_left
            and scene_left == scene_right
            and shot_left == shot_right
            and take_left == take_right
        )
    return False


def _item_label(kind: str, group: dict) -> str:
    if kind == "characters":
        label = group.get("name") or group.get("id")
        return f"character {label}" if label else "character"
    if kind == "environments":
        label = group.get("name") or group.get("id")
        return f"environment {label}" if label else "environment"
    if kind == "scenes":
        label = group.get("scene") or group.get("heading")
        return f"scene {label}" if label else "scene"
    if kind == "master_shots":
        label = group.get("id")
        return f"master shot {label}" if label else "master shot"
    if kind == "production_shots":
        scene = group.get("scene")
        shot = group.get("shot")
        if scene or shot:
            return f"production shot {scene or '?'}/{shot or '?'}"
        return "production shot"
    return kind


def _merge_entries(
    kind: str, entries: list[dict], conflicts: list[dict]
) -> list[dict]:
    fields = SCHEMA_FIELDS[kind]
    groups: list[dict] = []
    for entry in entries:
        matched = None
        for group in groups:
            if _identity_match(kind, group, entry):
                matched = group
                break
        if matched is None:
            group = {field: entry.get(field) for field in fields}
            if kind == "production_shots":
                for extra_field in ("type", "reuse_of", "is_insert", "people", "line", "camera_prompt"):
                    if extra_field in entry:
                        val = entry.get(extra_field)
                        group[extra_field] = list(val) if isinstance(val, list) else val
            group["links"] = list(entry.get("links") or [])
            group["extra"] = dict(entry.get("extra") or {})
            if "raw" in entry:
                group["raw"] = {
                    key: (list(value) if isinstance(value, list) else value)
                    for key, value in (entry.get("raw") or {}).items()
                }
            if entry.get("formula_fields"):
                group["formula_fields"] = dict(entry["formula_fields"])
            group["source"] = entry["source"]
            group["_field_sources"] = {
                field: entry["source"]
                for field in fields
                if not _is_missing(entry.get(field))
            }
            groups.append(group)
            continue
        for field in fields:
            new_value = entry.get(field)
            if _is_missing(new_value):
                continue
            existing = matched.get(field)
            if _is_missing(existing):
                matched[field] = new_value
                matched["_field_sources"][field] = entry["source"]
            elif _values_differ(existing, new_value, kind, field):
                conflicts.append(
                    {
                        "item": _item_label(kind, matched),
                        "field": field,
                        "values": [
                            _conflict_value(existing),
                            _conflict_value(new_value),
                        ],
                        "sources": [
                            matched["_field_sources"].get(field, matched["source"]),
                            entry["source"],
                        ],
                    }
                )
        if "raw" in matched and "raw" in entry:
            for key, value in (entry.get("raw") or {}).items():
                if _is_missing(matched["raw"].get(key)) and not _is_missing(value):
                    matched["raw"][key] = list(value) if isinstance(value, list) else value
        if entry.get("formula_fields"):
            matched.setdefault("formula_fields", {})
            for key, value in entry["formula_fields"].items():
                matched["formula_fields"].setdefault(key, value)
        for link in entry.get("links") or []:
            key = (
                link.get("url"),
                link.get("file"),
                link.get("sheet"),
                link.get("row"),
                link.get("column"),
            )
            if not any(
                (
                    existing.get("url"),
                    existing.get("file"),
                    existing.get("sheet"),
                    existing.get("row"),
                    existing.get("column"),
                )
                == key
                for existing in matched["links"]
            ):
                matched["links"].append(link)
        for key, value in (entry.get("extra") or {}).items():
            if key not in matched["extra"]:
                matched["extra"][key] = value
            elif str(matched["extra"][key]).strip() != str(value).strip():
                conflicts.append(
                    {
                        "item": _item_label(kind, matched),
                        "field": f"extra.{key}",
                        "values": [_conflict_value(matched["extra"][key]), _conflict_value(value)],
                        "sources": [matched["source"], entry["source"]],
                    }
                )
    return groups


def _missing_question(field: str, item: str) -> str:
    template = QUESTION_TEMPLATES.get(field)
    if template:
        return template.format(item=item)
    label = FIELD_GAP_NAMES.get(field, field.replace("_", " "))
    return f"What is the {label} for {item}?"


def _add_missing_gaps(kind: str, group: dict, gaps: list[dict]) -> None:
    item = _item_label(kind, group)
    formula_fields = group.get("formula_fields") or {}
    for field in SCHEMA_FIELDS[kind]:
        if _is_missing(group.get(field)):
            if field in formula_fields:
                label = FIELD_GAP_NAMES.get(field, field.replace("_", " "))
                question = (
                    f"The {label} for {item} uses an Excel formula "
                    f"({formula_fields[field]}) with no saved result; "
                    f"what should the {label} be?"
                )
            else:
                question = _missing_question(field, item)
            gaps.append(
                {
                    "item": item,
                    "field": field,
                    "level": _gap_level(field),
                    "question": question,
                    "source": group["source"],
                    "_group": (
                        "missing",
                        kind,
                        field,
                        formula_fields.get(field),
                    ),
                }
            )


def _canonical(group: dict | None) -> str | None:
    if group is None:
        return None
    if not _is_missing(group.get("id")):
        return _clean_value(group.get("id"))
    if not _is_missing(group.get("name")):
        return _clean_value(group.get("name"))
    if not _is_missing(group.get("scene")):
        return _clean_value(group.get("scene"))
    return None


def _build_index(groups: list[dict], *fields: str, normalizer=_plain_key) -> dict:
    index: dict[object, list[dict]] = {}
    for group in groups:
        for field in fields:
            key = normalizer(group.get(field))
            if key is None:
                continue
            bucket = index.setdefault(key, [])
            if group not in bucket:
                bucket.append(group)
    return index


def _lookup(
    token,
    by_id: dict,
    by_name: dict | None = None,
    id_normalizer=_plain_key,
    name_normalizer=_plain_key,
) -> dict | None:
    matches: list[dict] = []
    id_key = id_normalizer(token)
    if id_key is not None:
        for group in by_id.get(id_key, []):
            if group not in matches:
                matches.append(group)
    if by_name:
        name_key = name_normalizer(token)
        if name_key is not None:
            for group in by_name.get(name_key, []):
                if group not in matches:
                    matches.append(group)
    return matches[0] if len(matches) == 1 else None


def _link_gap(
    item: str,
    field: str,
    token: str,
    source: dict,
    gaps: list[dict],
    noun: str,
    kind: str = "",
) -> None:
    gaps.append(
        {
            "item": item,
            "field": field,
            "level": _gap_level(field),
            "question": f"Which {noun} does '{token}' refer to in {item}?",
            "source": source,
            "_group": ("link", kind, field, noun, str(token)),
        }
    )


def _resolve_all(
    merged: dict[str, list[dict]], gaps: list[dict]
) -> None:
    characters = merged["characters"]
    environments = merged["environments"]
    scenes = merged["scenes"]
    masters = merged["master_shots"]
    productions = merged["production_shots"]

    char_by_id = _build_index(characters, "id")
    char_by_name = _build_index(characters, "name")
    env_by_id = _build_index(environments, "id")
    env_by_name = _build_index(environments, "name")
    scene_by_id = _build_index(scenes, "scene", normalizer=_normalize_scene_key)
    master_by_id = _build_index(masters, "id", normalizer=_normalize_master_key)

    for scene in scenes:
        raw_tokens = scene.get("characters") or []
        resolved: list[str] = []
        if raw_tokens:
            item = _item_label("scenes", scene)
            for token in raw_tokens:
                match = _lookup(token, char_by_id, char_by_name)
                if match is None:
                    _link_gap(
                        item,
                        "characters",
                        str(token),
                        scene["source"],
                        gaps,
                        "character",
                        "scenes",
                    )
                    continue
                canonical = _canonical(match)
                if canonical and canonical not in resolved:
                    resolved.append(canonical)
        scene["characters"] = resolved

    for master in masters:
        raw_scene = master.get("scene")
        if not _is_missing(raw_scene):
            item = _item_label("master_shots", master)
            match = _lookup(raw_scene, scene_by_id, None, _normalize_scene_key)
            if match is None:
                _link_gap(
                    item,
                    "scene",
                    str(raw_scene),
                    master["source"],
                    gaps,
                    "scene",
                    "master_shots",
                )
                master["scene"] = None
            else:
                master["scene"] = _canonical(match)
        else:
            master["scene"] = None

    for production in productions:
        item = _item_label("production_shots", production)
        raw_scene = production.get("scene")
        if not _is_missing(raw_scene):
            match = _lookup(raw_scene, scene_by_id, None, _normalize_scene_key)
            if match is None:
                _link_gap(
                    item,
                    "scene",
                    str(raw_scene),
                    production["source"],
                    gaps,
                    "scene",
                    "production_shots",
                )
                production["scene"] = None
            else:
                production["scene"] = _canonical(match)
        else:
            production["scene"] = None

        raw_master = production.get("master_shot_ref")
        if not _is_missing(raw_master):
            match = _lookup(raw_master, master_by_id, None, _normalize_master_key)
            if match is None:
                _link_gap(
                    item,
                    "master_shot_ref",
                    str(raw_master),
                    production["source"],
                    gaps,
                    "master shot",
                    "production_shots",
                )
                production["master_shot_ref"] = None
            else:
                production["master_shot_ref"] = _canonical(match)
        else:
            production["master_shot_ref"] = None

        raw_env = production.get("environment")
        if not _is_missing(raw_env):
            match = _lookup(raw_env, env_by_id, env_by_name)
            if match is None:
                _link_gap(
                    item,
                    "environment",
                    str(raw_env),
                    production["source"],
                    gaps,
                    "environment",
                    "production_shots",
                )
                production["environment"] = None
            else:
                production["environment"] = _canonical(match)
        else:
            production["environment"] = None

        raw_tokens = production.get("characters") or []
        resolved_chars: list[str] = []
        for token in raw_tokens:
            match = _lookup(token, char_by_id, char_by_name)
            if match is None:
                _link_gap(
                    item,
                    "characters",
                    str(token),
                    production["source"],
                    gaps,
                    "character",
                    "production_shots",
                )
                continue
            canonical = _canonical(match)
            if canonical and canonical not in resolved_chars:
                resolved_chars.append(canonical)
        production["characters"] = resolved_chars


# ------------------------------------------------------------------- output

def _entity_output(kind: str, group: dict) -> dict:
    fields = SCHEMA_FIELDS[kind]
    if kind == "production_shots":
        shot_id = _clean_value(group.get("shot"))
        shot_index = docs.parse_shot_index(shot_id) if shot_id else None
        result = {
            "scene": group.get("scene"),
            "shot": shot_index if shot_index is not None else _number_or_original(shot_id),
            "shot_id": shot_id,
            "take": _number_or_original(group.get("take")),
            "type": group.get("type"),
            "reuse_of": group.get("reuse_of"),
            "is_insert": bool(group.get("is_insert", False)),
            "people": list(group.get("people") or []),
            "line": group.get("line"),
            "camera_prompt": group.get("camera_prompt"),
            "master_shot_ref": group.get("master_shot_ref"),
            "characters": list(group.get("characters") or []),
            "environment": group.get("environment"),
            "props": list(group.get("props") or []),
            "lighting": group.get("lighting"),
            "shot_type": group.get("shot_type"),
            "camera": {
                "movement": group.get("camera_movement"),
                "angle": group.get("camera_angle"),
            },
            "prompt": group.get("prompt"),
            "raw": dict(group.get("raw") or {}),
            "links": list(group.get("links") or []),
            "setup_id": group.get("setup_id"),
        }
    else:
        result = {field: group.get(field) for field in fields}
        if kind in ("scenes", "production_shots"):
            for field in LIST_FIELDS.get(kind, set()):
                result[field] = list(group.get(field) or [])
        if kind != "scenes":
            result["links"] = list(group.get("links") or [])
    if group.get("extra"):
        result["extra"] = dict(group["extra"])
    result["source"] = group["source"]
    return result


def build_project(files) -> dict:
    """Build one project.v1 JSON object from in-memory files."""
    store = {
        "characters": [],
        "environments": [],
        "scenes": [],
        "master_shots": [],
        "production_shots": [],
        "setups": [],
    }
    gaps: list[dict] = []
    conflicts: list[dict] = []

    for filename, data in _coerce_files(files):
        ext = Path(filename).suffix.lower()
        if ext in {".csv", ".xlsx"}:
            _handle_table(filename, data, ext, store, gaps)
        elif ext == ".json":
            _handle_json(filename, data, store, gaps)
        else:
            _handle_text(filename, data, ext, store, gaps)

    merged = {
        kind: _merge_entries(kind, entries, conflicts)
        for kind, entries in store.items()
    }
    for kind in ("characters", "environments", "scenes", "master_shots", "production_shots"):
        for group in merged[kind]:
            _add_missing_gaps(kind, group, gaps)
    _resolve_all(merged, gaps)
    gaps = _group_gaps(gaps)

    # --- Part B: Production script stacks (setups) ---
    # Derive setups from production shots: group by (environment, characters, time)
    # Day and night are different setups; unknown time = a gap, not a merge
    production_shots = merged["production_shots"]
    # Build a lookup from scene index to time_of_day from screenplay scenes
    scene_time_lookup = {}
    for scene in merged.get("scenes", []):
        scene_idx = scene.get("scene_index") or scene.get("scene")
        if scene_idx is not None:
            # Normalize scene index to string for lookup
            scene_key = str(scene_idx)
            scene_time_lookup[scene_key] = scene.get("time_of_day") or scene.get("time") or ""
    
    setup_counter = 0
    setup_by_key: dict[tuple, dict] = {}
    
    for shot in production_shots:
        env = shot.get("environment") or ""
        chars = shot.get("characters") or []
        # Get time from shot's own fields first, then from scene lookup
        time = shot.get("time_of_day") or shot.get("time")
        if not time:
            # Try to get time from the scene in the screenplay
            scene_idx = shot.get("scene")
            if scene_idx is not None:
                time = scene_time_lookup.get(str(scene_idx), "")
        # Normalize time: DAY/night are different; normalize to upper
        time_norm = time.upper().strip() if time else ""
        # Unknown time is a gap, not a merge - don't group if time is unknown/missing
        if not time_norm:
            # Shots with unknown time each get their own setup keyed by (env, chars)
            key = (env, tuple(sorted(chars)))
        else:
            key = (env, tuple(sorted(chars)), time_norm)
        
        if key not in setup_by_key:
            setup_counter += 1
            setup_id = f"SET{setup_counter:03d}"
            # Deduplicate shots list when creating a new setup
            existing_shots = setup_by_key[key]["shots"] if key in setup_by_key else []
            setup_by_key[key] = {
                "id": setup_id,
                "environment": env if env else None,
                "characters": chars if chars else [],
                "time": time_norm if time_norm else None,
                "master_shot_refs": [],
                "shots": [shot.get("shot_id", shot.get("shot", "")) or None],
                "derived": False,
                "source": shot.get("source", {}),
            }
        else:
            # Append shot to existing setup, avoiding duplicates
            new_shot = shot.get("shot_id", shot.get("shot", "")) or None
            if new_shot and new_shot not in setup_by_key[key]["shots"]:
                setup_by_key[key]["shots"].append(new_shot)
        # Add setup_id to the shot
        shot["setup_id"] = setup_by_key[key]["id"]
    
    # Convert setups to output format
    merged["setups"] = list(setup_by_key.values())
    
    return {
        "schema": "project.v1",
        "characters": [_entity_output("characters", g) for g in merged["characters"]],
        "environments": [_entity_output("environments", g) for g in merged["environments"]],
        "scenes": [_entity_output("scenes", g) for g in merged["scenes"]],
        "master_shots": [_entity_output("master_shots", g) for g in merged["master_shots"]],
        "production_shots": [
            _entity_output("production_shots", g) for g in merged["production_shots"]
        ],
        "setups": [_entity_output("setups", g) for g in merged["setups"]],
        "gaps": gaps,
        "conflicts": conflicts,
    }
