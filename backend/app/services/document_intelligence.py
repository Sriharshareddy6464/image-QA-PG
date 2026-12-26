"""Deterministic document extraction for Batch Sessions.

Every parser keeps source references (file, sheet, row) so generated prompts
can be traced back to the exact production document.
"""

import csv
import io
import json
import re
from pathlib import Path

SCENE_HEADING = re.compile(
    r"^\s*(?:(?:SCENE\s+)?(\d{1,4})\s*(?:[.):\-–—]\s*)?)?"
    r"(INT\.?\s*/\s*EXT\.?|I/E\.?|INT\.?|EXT\.?)(?=[\s:\-–—]|(?<=\.))"
    r"(?:[-–—.:]\s*)?\s*(.+)$",
    re.I,
)
SCENE_NUMBER = re.compile(r"^\s*(?:SCENE\s+)?(\d{1,4})(?:[.)]|\s*[-–—])\s*(.+)$", re.I)
CHARACTER_CUE = re.compile(r"^\s*([A-Z][A-Z0-9 .'\-]{1,39})\s*(?:\([^)]*\))?\s*$")
TRANSITIONS = {
    "CUT TO",
    "CUT TO BLACK",
    "FADE IN",
    "FADE OUT",
    "SMASH CUT TO",
    "DISSOLVE TO",
    "MATCH CUT TO",
    "CONTINUED",
    "THE END",
}
TIME_WORDS = re.compile(
    r"\b(DAY|NIGHT|MORNING|EVENING|DAWN|DUSK|AFTERNOON|CONTINUOUS|LATER|"
    r"MOMENTS LATER|SUNSET|SUNRISE|MAGIC HOUR|INT|EXT)\b",
    re.I,
)

SCENE_ALIASES = {
    "scene_index": ["scene index", "scene no", "scene number", "scene num", "sc", "scene"],
    "scene_key": ["scene id", "scene code", "scene key", "scene no", "scene number"],
    "location": ["location", "place", "set", "setting"],
    "time_of_day": ["time of day", "time", "day night", "day/night", "tod"],
    "characters": ["characters", "character", "cast", "who"],
    "description": ["description", "action", "synopsis", "scene description", "summary", "notes"],
    "environment": ["environment", "env", "environment name", "location name"],
    "camera": ["camera", "camera requirements", "camera notes", "camera instruction"],
}

SHOT_ALIASES = {
    "shot_key": ["shot id", "production shot id", "shot code", "shot key", "shot no"],
    "scene_key": ["scene id", "scene code", "scene no", "scene number", "scene"],
    "shot_index": ["shot index", "shot number", "shot no", "sl no", "s no"],
    "shot_type": ["shot type", "shot size", "size"],
    "camera_angle": ["camera angle", "angle", "camera"],
    "camera_position": ["camera position", "position", "camera placement"],
    "camera_movement": ["camera movement", "movement", "camera move"],
    "framing": ["framing", "frame", "shot framing"],
    "composition": ["composition", "comp", "composition notes"],
    "action": ["action", "action description", "business", "description"],
    "characters": ["characters", "character", "cast", "subjects"],
    "environment": ["environment", "location", "set", "env"],
    "prompt_text": ["prompt", "production prompt", "image prompt", "shot prompt"],
    "mastershot_id": ["mastershot id", "master shot id", "ms id", "mastershot", "master id"],
    "references": ["references", "reference", "refs", "reference image"],
    "notes": ["notes", "production notes", "remarks", "comments"],
}


def normalize_header(value) -> str:
    text = str(value or "").strip().lower()
    text = re.sub(r"[^a-z0-9/]+", " ", text)
    return " ".join(text.split())


def header_map(headers: list[str], aliases: dict[str, list[str]]) -> dict[str, int]:
    normalized = [normalize_header(header) for header in headers]
    mapping: dict[str, int] = {}
    for field, options in aliases.items():
        for option in options:
            if option in normalized:
                mapping[field] = normalized.index(option)
                break
    return mapping


def _clean(value) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return ", ".join(item for item in (_clean(part) for part in value) if item)
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _split_list(value: str) -> list[str]:
    if not value:
        return []
    parts = re.split(r"[,;/|]|\band\b", value)
    return [part.strip() for part in parts if part.strip()]


def _strip_scene_prefix(text: str) -> tuple[int | None, str]:
    match = SCENE_NUMBER.match(text)
    if not match:
        return None, text.strip()
    return int(match.group(1)), match.group(2).strip()


def parse_scene_heading(line: str) -> dict | None:
    """Parse a screenplay slugline and keep its own scene number if present."""
    line = str(line or "").strip()
    # ING-3 rule: after INT or EXT there must be a dot, dash, colon, slash or space.
    # A letter straight after INT or EXT means it is not a heading.
    # Check if line starts with INT/EXT followed by a valid delimiter.
    upper = line.upper()
    has_valid_delimiter = False
    if upper.startswith("INT ") or upper.startswith("INT.") or upper.startswith("INT-") or upper.startswith("INT:") or upper.startswith("INT/"):
        has_valid_delimiter = True
    elif upper.startswith("EXT ") or upper.startswith("EXT.") or upper.startswith("EXT-") or upper.startswith("EXT:") or upper.startswith("EXT/"):
        has_valid_delimiter = True
    
    if not has_valid_delimiter:
        # Check for INT/EXT without space/delimiter (e.g., "INTRODUCTION", "INTERCOM")
        # These should not match as headings
        # Check if the line contains INT or EXT at the start followed immediately by a letter
        if upper.startswith("INT") and not upper.startswith(("INT ", "INT.", "INT-", "INT:", "INT/")):
            return None
        if upper.startswith("EXT") and not upper.startswith(("EXT ", "EXT.", "EXT-", "EXT:", "EXT/")):
            return None
    
    match = SCENE_HEADING.match(line)
    if not match:
        return None
    groups = match.groups()
    if len(groups) == 3:
        # Original regex format: raw_number, raw_slug, rest
        raw_number, raw_slug, rest = groups
        number = int(raw_number) if raw_number else None
    else:
        # Simplified regex format: raw_slug, rest
        raw_slug, rest = groups
        number = _strip_scene_prefix(rest)[0]
    compact = re.sub(r"\s+", "", raw_slug.upper())
    if "/" in compact or compact.startswith("I/E"):
        slug = "INT/EXT."
    elif compact.startswith("INT"):
        slug = "INT."
    else:
        slug = "EXT."
    rest = rest.strip()
    location = rest
    time_of_day = ""
    separators = list(re.finditer(r"\s+[-–—]\s+", rest))
    if separators:
        last = separators[-1]
        location = rest[: last.start()].strip()
        time_of_day = rest[last.end() :].strip()
    else:
        found = TIME_WORDS.search(rest)
        if found and found.start() > 0:
            location = rest[: found.start()].strip()
            time_of_day = rest[found.start() :].strip()
    location = location.strip(" .,-")
    time_of_day = time_of_day.strip(" .,-")
    return {
        "number": number,
        "heading": f"{slug} {rest}".strip(),
        "location": location,
        "time_of_day": time_of_day,
    }


def parse_shot_index(value) -> int | None:
    """Extract the shot number from IDs like SC03_SH01, S1_SH2 or plain 5."""
    text = str(value or "").strip()
    if not text:
        return None
    marked = re.search(r"(?:^|[^A-Za-z])(?:SH|SHOT)[\s._\-]*0*(\d+)", text, re.I)
    if marked:
        return int(marked.group(1))
    trailing = re.search(r"(\d+)\s*$", text)
    if trailing:
        return int(trailing.group(1))
    numbers = re.findall(r"\d+", text)
    return int(numbers[-1]) if numbers else None


# --------------------------------------------------------------- screenplay


def parse_screenplay(text: str, *, asset_id: str, filename: str) -> list[dict]:
    lines = text.splitlines()
    scenes: list[dict] = []
    current: dict | None = None
    has_numbered = False

    def close() -> None:
        nonlocal has_numbered
        if current is not None:
            if current.get("scene_index") is not None:
                has_numbered = True
            current["description"] = " ".join(current.pop("_action")).strip()
            scenes.append(current)

    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        heading = parse_scene_heading(line)
        if heading:
            close()
            number = heading["number"]
            index = number
            current = {
                "scene_index": index,
                "scene_key": str(index) if index is not None else None,
                "scene_heading": heading["heading"],
                "location": heading["location"],
                "time_of_day": heading["time_of_day"],
                "characters": [],
                "environment_name": heading["location"],
                "description": "",
                "source_asset_id": asset_id,
                "source_reference": (
                    f"{filename} · scene {index}"
                    if index is not None
                    else f"{filename} · scene (unnumbered)"
                ),
                "source_kind": "screenplay",
                "_action": [],
                "number_inferred": False,
            }
            continue
        if current is None:
            continue

        upper = line.upper()
        if upper in TRANSITIONS or upper.endswith(" TO:") or re.match(r"^(CUT|FADE|DISSOLVE)\b", upper):
            continue
        cue = CHARACTER_CUE.match(line)
        if cue and not TIME_WORDS.fullmatch(line) and len(line) <= 45:
            name = cue.group(1).strip().title()
            if name.upper() not in TRANSITIONS and name not in current["characters"]:
                current["characters"].append(name)
            continue
        if line.startswith("("):
            continue
        current["_action"].append(line)

    close()

    # If no scene had a number, assign 1..N in order and mark as inferred
    if not has_numbered:
        for i, scene in enumerate(scenes, start=1):
            if scene["scene_index"] is None:
                scene["scene_index"] = i
                scene["scene_key"] = str(i)
                scene["number_inferred"] = True

    return scenes


# ---------------------------------------------------------- structured data


def _scene_from_row(values: dict[str, str], *, source: dict, fallback_index: int) -> dict:
    index: int | None = None
    for candidate in (values.get("scene_index"), values.get("scene_key")):
        text = str(candidate or "").strip()
        if not text:
            continue
        parsed, _ = _strip_scene_prefix(text)
        if parsed is not None:
            index = parsed
            break
        digits = re.search(r"(\d{1,4})", text)
        if digits:
            index = int(digits.group(1))
            break
    scene_key = str(values.get("scene_key") or "").strip()
    if not scene_key and index is not None:
        scene_key = str(index)
    return {
        "scene_index": index,
        "scene_key": scene_key or None,
        "scene_heading": values.get("scene_heading") or values.get("location") or "",
        "location": values.get("location") or "",
        "time_of_day": values.get("time_of_day") or "",
        "characters": _split_list(values.get("characters") or ""),
        "description": values.get("description") or "",
        "environment_name": values.get("environment") or values.get("location") or "",
        "camera_notes": values.get("camera") or "",
        "source_asset_id": source["asset_id"],
        "source_reference": source["reference"],
        "source_kind": source["kind"],
    }


def parse_structured_json(
    text: str, *, asset_id: str, filename: str
) -> list[dict]:
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return []
    if isinstance(parsed, dict):
        for key in ("scenes", "scene_list", "data", "rows"):
            if isinstance(parsed.get(key), list):
                parsed = parsed[key]
                break
    if not isinstance(parsed, list):
        return []

    scenes: list[dict] = []
    for position, item in enumerate(parsed, start=1):
        if not isinstance(item, dict):
            continue
        lowered = {normalize_header(key): value for key, value in item.items()}

        def field(*names: str) -> str:
            for name in names:
                if name not in lowered:
                    continue
                value = lowered[name]
                if value in (None, ""):
                    continue
                if isinstance(value, (list, tuple)):
                    joined = ", ".join(
                        _clean(part) for part in value if _clean(part)
                    )
                    if joined:
                        return joined
                    continue
                return _clean(value)
            return ""

        values = {
            "scene_index": field("scene index", "scene no", "scene number", "scene id", "scene"),
            "scene_key": field("scene id", "scene code", "scene key"),
            "location": field("location", "set", "place"),
            "time_of_day": field("time of day", "time", "day night"),
            "characters": field("characters", "character", "cast"),
            "description": field("description", "action", "synopsis", "summary", "scene description"),
            "environment": field("environment", "env", "location name"),
            "camera": field("camera", "camera requirements", "camera notes"),
        }
        source = {
            "asset_id": asset_id,
            "reference": f"{filename} · scene {position}",
            "kind": "structured_script",
        }
        known_names = {
            "scene index",
            "scene no",
            "scene number",
            "scene id",
            "scene",
            "scene code",
            "scene key",
            "location",
            "set",
            "place",
            "time of day",
            "time",
            "day night",
            "characters",
            "character",
            "cast",
            "description",
            "action",
            "synopsis",
            "summary",
            "scene description",
            "environment",
            "env",
            "location name",
            "camera",
            "camera requirements",
            "camera notes",
        }
        extra: dict = {}
        for key, value in item.items():
            if normalize_header(key) in known_names:
                continue
            extra[str(key)] = _clean(value)
        scene = _scene_from_row(values, source=source, fallback_index=position)
        scene["extra"] = extra
        scenes.append(scene)
    return scenes


_URL_RE = re.compile(r"https?://[^\s\"'<>]+", re.I)
_HYPERLINK_FORMULA = re.compile(
    r'^\s*=\s*HYPERLINK\s*\(\s*"((?:[^"]|"")*)"\s*'
    r'(?:[,;]\s*(?:"((?:[^"]|"")*)"|([^,)]*)))?',
    re.I,
)
_HEADER_HINTS = {
    "id", "name", "appearance", "outfit", "costume", "wardrobe",
    "layout", "lighting", "prompt", "links", "link", "url", "urls",
    "reference", "references", "take", "props", "shot type", "camera movement",
    "camera angle", "scene id", "scene no", "scene number", "shot id",
    "shot number", "location", "time of day", "characters", "environment",
}
for _alias_group in (SCENE_ALIASES, SHOT_ALIASES):
    for _aliases in _alias_group.values():
        _HEADER_HINTS.update(_aliases)


def _column_letter(index: int) -> str:
    letters = ""
    while index > 0:
        index, remainder = divmod(index - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


def _trim_trailing_empty(cells: list[str]) -> list[str]:
    result = list(cells)
    while result and not str(result[-1]).strip():
        result.pop()
    return result


def _parse_hyperlink_formula(text: str) -> tuple[str, str] | None:
    match = _HYPERLINK_FORMULA.match(text)
    if not match:
        return None
    url = (match.group(1) or "").replace('""', '"').strip()
    label = (match.group(2) or match.group(3) or "").replace('""', '"').strip()
    if not url:
        return None
    return url, label


def _add_link(links: list[dict], sheet: str, row_number: int, column_index: int, url: str) -> None:
    url = str(url or "").strip().rstrip(".,;:!?)]}")
    if not url:
        return
    for existing in links:
        if (
            existing["sheet"] == sheet
            and existing["row"] == row_number
            and existing["column"] == _column_letter(column_index)
            and existing["url"] == url
        ):
            return
    links.append(
        {
            "url": url,
            "sheet": sheet,
            "row": row_number,
            "column": _column_letter(column_index),
            "column_index": column_index,
        }
    )


def _plain_urls(text: str) -> list[str]:
    return [match.group(0) for match in _URL_RE.finditer(str(text or ""))]


def _choose_header_index(entries: list[tuple[int, list[str], list[dict]]]) -> int | None:
    if not entries:
        return None
    window = entries[:25]
    best_index: int | None = None
    best_score = 0
    for position, (_, cells, _) in enumerate(window):
        score = sum(1 for cell in cells if normalize_header(cell) in _HEADER_HINTS)
        if score > best_score:
            best_score = score
            best_index = position
    if best_index is not None and best_score > 0:
        return best_index
    for position, (_, cells, _) in enumerate(window):
        non_empty = [cell for cell in cells if str(cell).strip()]
        if len(non_empty) >= 2:
            return position
    return 0


def read_table_rows(
    ext: str, data: bytes
) -> list[dict]:
    """Return [{sheet, row_number, headers, row, links}] preserving workbook rows."""
    records: list[dict] = []
    if ext == ".csv":
        text = data.decode("utf-8-sig", errors="replace")
        reader = csv.reader(io.StringIO(text))
        entries: list[tuple[int, list[str], list[dict]]] = []
        for row_number, raw_row in enumerate(reader, start=1):
            cells = [_clean(cell) for cell in raw_row]
            links: list[dict] = []
            for column_index, cell in enumerate(cells, start=1):
                for url in _plain_urls(cell):
                    _add_link(links, "csv", row_number, column_index, url)
            if any(str(cell).strip() for cell in cells) or links:
                entries.append((row_number, cells, links))
        header_position = _choose_header_index(entries)
        if header_position is None:
            return records
        headers = _trim_trailing_empty(entries[header_position][1])
        for row_number, cells, links in entries[header_position + 1 :]:
            records.append(
                {
                    "sheet": "csv",
                    "row_number": row_number,
                    "headers": headers,
                    "row": cells,
                    "links": links,
                }
            )
        return records

    from openpyxl import load_workbook

    workbook = load_workbook(io.BytesIO(data), data_only=False)
    cached_workbook = load_workbook(io.BytesIO(data), data_only=True)
    try:
        cached_sheets = {sheet.title: sheet for sheet in cached_workbook.worksheets}
        for sheet in workbook.worksheets:
            cached_sheet = cached_sheets.get(sheet.title)
            entries: list[tuple[int, list[str], list[dict]]] = []
            uncached_formulas: dict[int, dict[int, str]] = {}
            merged_lookup: dict[tuple[int, int], tuple[int, int]] = {}
            for merged_range in sheet.merged_cells.ranges:
                top_left = (merged_range.min_row, merged_range.min_col)
                for row_index in range(merged_range.min_row, merged_range.max_row + 1):
                    for col_index in range(merged_range.min_col, merged_range.max_col + 1):
                        merged_lookup[(row_index, col_index)] = top_left
            display_by_coord: dict[tuple[int, int], str] = {}
            formula_by_coord: dict[tuple[int, int], str] = {}
            for row in sheet.iter_rows():
                if not row:
                    continue
                row_number = row[0].row
                cells: list[str] = []
                links: list[dict] = []
                row_formulas: dict[int, str] = {}
                for cell in row:
                    while len(cells) < cell.column - 1:
                        cells.append("")
                    coord = (row_number, cell.column)
                    top_left = merged_lookup.get(coord)
                    if top_left is not None and top_left != coord:
                        cells.append(display_by_coord.get(top_left, ""))
                        if top_left in formula_by_coord:
                            row_formulas[cell.column] = formula_by_coord[top_left]
                        continue
                    raw = cell.value
                    text = ""
                    if isinstance(raw, str) and raw.lstrip().startswith("="):
                        parsed_formula = _parse_hyperlink_formula(raw)
                        cached_value = None
                        if cached_sheet is not None:
                            cached_value = cached_sheet.cell(
                                row=row_number, column=cell.column
                            ).value
                        cached_text = _clean(cached_value)
                        if parsed_formula:
                            url, label = parsed_formula
                            _add_link(links, sheet.title, row_number, cell.column, url)
                            # A saved result is authoritative; workbooks written
                            # without one keep the HYPERLINK label for readability.
                            text = cached_text or label or url
                        elif cached_text:
                            text = cached_text
                        else:
                            formula_text = _clean(raw)
                            text = ""
                            row_formulas[cell.column] = formula_text
                            formula_by_coord[coord] = formula_text
                    else:
                        text = _clean(raw)
                    hyperlink = getattr(cell, "hyperlink", None)
                    if hyperlink is not None:
                        target = getattr(hyperlink, "target", None) or getattr(
                            hyperlink, "location", None
                        )
                        if target:
                            target = str(target).strip()
                            if target and not target.startswith("#"):
                                _add_link(
                                    links, sheet.title, row_number, cell.column, target
                                )
                                if not text:
                                    display = getattr(hyperlink, "display", None)
                                    text = str(display or target)
                    for url in _plain_urls(text):
                        _add_link(links, sheet.title, row_number, cell.column, url)
                    cells.append(text)
                    display_by_coord[coord] = text
                if row_formulas:
                    uncached_formulas[row_number] = row_formulas
                cells = _trim_trailing_empty(cells)
                if any(str(cell).strip() for cell in cells) or links:
                    entries.append((row_number, cells, links))
            header_position = _choose_header_index(entries)
            if header_position is None:
                continue
            headers = _trim_trailing_empty(entries[header_position][1])
            for row_number, cells, links in entries[header_position + 1 :]:
                record = {
                    "sheet": sheet.title,
                    "row_number": row_number,
                    "headers": headers,
                    "row": cells,
                    "links": links,
                }
                if row_number in uncached_formulas:
                    record["uncached_formulas"] = uncached_formulas[row_number]
                records.append(record)
    finally:
        workbook.close()
        cached_workbook.close()
    return records


def _extra_values(record: dict, mapping: dict[str, int]) -> dict:
    used = set(mapping.values())
    extra: dict = {}
    for index, header in enumerate(record.get("headers") or []):
        if not str(header).strip() or index in used:
            continue
        row = record.get("row") or []
        extra[str(header)] = row[index] if index < len(row) else ""
    return extra


def parse_structured_table(
    ext: str, data: bytes, *, asset_id: str, filename: str
) -> list[dict]:
    scenes: list[dict] = []
    for record in read_table_rows(ext, data):
        mapping = header_map(record["headers"], SCENE_ALIASES)
        values = {
            field: (record["row"][index] if index < len(record["row"]) else "")
            for field, index in mapping.items()
        }
        source = {
            "asset_id": asset_id,
            "reference": f"{filename} · {record['sheet']} · row {record['row_number']}",
            "kind": "structured_script",
        }
        scene = _scene_from_row(values, source=source, fallback_index=len(scenes) + 1)
        scene["extra"] = _extra_values(record, mapping)
        scene["links"] = list(record.get("links") or [])
        scenes.append(scene)
    return scenes


def parse_shot_table(
    ext: str,
    data: bytes,
    *,
    asset_id: str,
    filename: str,
    kind: str,
) -> list[dict]:
    shots: list[dict] = []
    for position, record in enumerate(read_table_rows(ext, data), start=1):
        mapping = header_map(record["headers"], SHOT_ALIASES)
        values = {
            field: (record["row"][index] if index < len(record["row"]) else "")
            for field, index in mapping.items()
        }
        scene_key = values.get("scene_key") or ""
        digits = re.search(r"(\d{1,4})", scene_key)
        scene_index = int(digits.group(1)) if digits else None
        shot_key = values.get("shot_key") or values.get("mastershot_id") or ""
        shot_index = parse_shot_index(shot_key)
        shots.append(
            {
                "shot_key": shot_key or None,
                "shot_index": shot_index if shot_index is not None else position,
                "scene_index": scene_index,
                "scene_key": scene_key or None,
                "shot_type": values.get("shot_type") or None,
                "camera_angle": values.get("camera_angle") or None,
                "camera_position": values.get("camera_position") or None,
                "camera_movement": values.get("camera_movement") or None,
                "framing": values.get("framing") or None,
                "composition": values.get("composition") or values.get("notes") or None,
                "action": values.get("action") or None,
                "characters": values.get("characters") or None,
                "environment": values.get("environment") or None,
                "prompt_text": values.get("prompt_text") or None,
                "references": values.get("references") or None,
                "mastershot_id": values.get("mastershot_id") or None,
                "extra": _extra_values(record, mapping),
                "links": list(record.get("links") or []),
                "source_asset_id": asset_id,
                "source_reference": (
                    f"{filename} · {record['sheet']} · row {record['row_number']}"
                ),
                "source_sheet": record["sheet"],
                "source_row": record["row_number"],
                "source_kind": kind,
            }
        )
    return shots


# ------------------------------------------------------------- descriptions

DESCRIPTION_FIELD = re.compile(
    r"^\s*(appearance|physical description|face|facial features|hair|costume|wardrobe|"
    r"accessories|props|continuity(?: rules)?|layout|lighting|atmosphere|weather|"
    r"time of day|architecture|distinguishing features)\s*[:\-–—]\s*(.+)$",
    re.I,
)
HEADING = re.compile(r"^\s*(?:#{1,4}\s*|\*\*)?([A-Z][A-Za-z0-9 .'\-]{1,60})\**(?:\s*[:\-–—]\s*|\s*$)(.*)$")
GENERIC_HEADINGS = {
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


def parse_descriptions(
    text: str, *, asset_id: str, filename: str, kind: str
) -> list[dict]:
    """Parse character/environment description documents.

    Supports JSON dictionaries and heading-based text ("NAME:" or "## NAME").
    Unknown formats yield no entities rather than invented ones.
    """
    entities: list[dict] = []

    stripped = text.strip()
    if stripped.startswith("{") or stripped.startswith("["):
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, dict):
            for key, value in parsed.items():
                if not isinstance(value, (str, dict)):
                    continue
                fields = value if isinstance(value, dict) else {"description": value}
                entities.append(
                    _entity(
                        str(key),
                        {normalize_header(k): _clean(v) for k, v in fields.items()},
                        asset_id=asset_id,
                        reference=f"{filename} · {key}",
                        kind=kind,
                    )
                )
            return entities
        if isinstance(parsed, list):
            for position, item in enumerate(parsed, start=1):
                if isinstance(item, dict):
                    name = _clean(
                        item.get("name") or item.get("character") or item.get("environment")
                    )
                    if name:
                        entities.append(
                            _entity(
                                name,
                                {normalize_header(k): _clean(v) for k, v in item.items()},
                                asset_id=asset_id,
                                reference=f"{filename} · item {position}",
                                kind=kind,
                            )
                        )
            return entities

    blocks: list[tuple[str, list[str]]] = []
    current_name: str | None = None
    current_lines: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        field_match = DESCRIPTION_FIELD.match(line)
        if field_match:
            current_lines.append(line)
            continue
        heading = HEADING.match(line)
        candidate = heading.group(1).strip(" *:") if heading else ""
        is_heading = bool(
            heading
            and (
                line.startswith("#")
                or line.startswith("**")
                or line.endswith(":")
                or (line.isupper() and len(line) < 50)
            )
            and candidate.lower() not in GENERIC_HEADINGS
            and not field_match
        )
        if is_heading:
            if current_name and current_lines:
                blocks.append((current_name, current_lines))
            current_name = candidate.title() if candidate.isupper() else candidate
            remainder = heading.group(2).strip() if heading else ""
            current_lines = [remainder] if remainder else []
        elif current_name:
            current_lines.append(line)

    if current_name and current_lines:
        blocks.append((current_name, current_lines))

    for name, lines in blocks:
        fields: dict[str, str] = {}
        plain: list[str] = []
        for line in lines:
            field_match = DESCRIPTION_FIELD.match(line)
            if field_match:
                fields[normalize_header(field_match.group(1))] = field_match.group(2).strip()
            else:
                plain.append(line)
        fields.setdefault("description", " ".join(plain).strip())
        entities.append(
            _entity(
                name,
                fields,
                asset_id=asset_id,
                reference=f"{filename} · {name}",
                kind=kind,
            )
        )
    return entities


def _entity(
    name: str, fields: dict[str, str], *, asset_id: str, reference: str, kind: str
) -> dict:
    base = {
        "name": name.strip()[:128],
        "description": fields.get("description") or fields.get("physical description") or None,
        "source_asset_id": asset_id,
        "source_reference": reference,
    }
    if kind == "environment_description":
        return {
            **base,
            "layout": fields.get("layout"),
            "lighting": fields.get("lighting"),
            "atmosphere": fields.get("atmosphere") or fields.get("weather"),
            "continuity_rules": fields.get("continuity") or fields.get("continuity rules"),
        }
    return {
        **base,
        "appearance": fields.get("appearance")
        or fields.get("physical description")
        or fields.get("face")
        or fields.get("facial features"),
        "costume": fields.get("costume") or fields.get("wardrobe"),
        "accessories": fields.get("accessories") or fields.get("props"),
        "continuity_rules": fields.get("continuity") or fields.get("continuity rules"),
    }


# ----------------------------------------------------------------- merging


def merge_scene_sources(
    structured: list[dict], screenplay: list[dict], shots: list[dict]
) -> tuple[list[dict], list[dict]]:
    """Resolve scene structure with structured script as the primary source."""
    conflicts: list[dict] = []
    if structured:
        scenes = [dict(scene) for scene in structured]
        if screenplay and len(screenplay) != len(scenes):
            conflicts.append(
                {
                    "field": "scene_count",
                    "primary": f"structured script ({len(scenes)} scenes)",
                    "supporting": f"screenplay ({len(screenplay)} scenes)",
                    "note": "Scene counts differ; structured script structure is used.",
                }
            )
        for scene in scenes:
            if not scene.get("description") and screenplay:
                match = _match_screenplay(scene, screenplay)
                if match:
                    scene["description"] = match.get("description") or ""
                    if not scene.get("characters"):
                        scene["characters"] = list(match.get("characters") or [])
                    scene["screenplay_reference"] = match.get("source_reference")
                    if (
                        match.get("location")
                        and scene.get("location")
                        and match["location"].strip().lower() != scene["location"].strip().lower()
                    ):
                        conflicts.append(
                            {
                                "field": "location",
                                "scene_index": scene["scene_index"],
                                "primary": scene["location"],
                                "supporting": match["location"],
                                "note": "Structured script and screenplay disagree on location.",
                            }
                        )
    elif screenplay:
        scenes = [dict(scene) for scene in screenplay]
    else:
        scenes = _scenes_from_shots(shots)

    if not scenes and shots:
        scenes = _scenes_from_shots(shots)

    by_index = {scene["scene_index"]: scene for scene in scenes if scene.get("scene_index")}
    for shot in shots:
        index = shot.get("scene_index")
        scene = by_index.get(index) if index is not None else None
        if scene is None:
            continue
        if not scene.get("environment_name") and shot.get("environment"):
            scene["environment_name"] = shot["environment"]
        if not scene.get("characters") and shot.get("characters"):
            scene["characters"] = _split_list(shot["characters"])

    return scenes, conflicts


def _scenes_from_shots(shots: list[dict]) -> list[dict]:
    scenes: dict[int, dict] = {}
    for shot in shots:
        index = shot.get("scene_index")
        if index is None or index in scenes:
            continue
        scenes[index] = {
            "scene_index": index,
            "scene_key": shot.get("scene_key") or str(index),
            "scene_heading": "",
            "location": shot.get("environment") or "",
            "time_of_day": "",
            "characters": _split_list(shot.get("characters") or ""),
            "description": "",
            "environment_name": shot.get("environment") or "",
            "source_asset_id": shot.get("source_asset_id"),
            "source_reference": shot.get("source_reference"),
            "source_kind": "production_shots",
        }
    return [scenes[index] for index in sorted(scenes)]


def _match_screenplay(scene: dict, screenplay: list[dict]) -> dict | None:
    index = scene.get("scene_index")
    for candidate in screenplay:
        if candidate.get("scene_index") == index:
            return candidate
    location = (scene.get("location") or "").strip().lower()
    if location:
        for candidate in screenplay:
            if location and location == (candidate.get("location") or "").strip().lower():
                return candidate
    return None


def filename_entity(name: str) -> str:
    stem = Path(name).stem
    stem = re.sub(r"[_\-]+", " ", stem).strip()
    return stem.title()


def entity_hint(filename: str, known: list[str]) -> str | None:
    lowered = filename.lower().replace("_", " ").replace("-", " ")
    for name in known:
        tokens = [token.lower() for token in name.split() if len(token) > 2]
        if tokens and all(token in lowered for token in tokens):
            return name
        if name.lower() in lowered:
            return name
    return None
