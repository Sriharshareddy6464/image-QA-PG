"""Deterministic document extraction for Batch Sessions.

Every parser keeps source references (file, sheet, row) so generated prompts
can be traced back to the exact production document.
"""

import csv
import io
import json
import re
from pathlib import Path

SCENE_HEADING = re.compile(r"^\s*(INT\.?|EXT\.?|INT\./EXT\.?|I/E)[\s.\-]+(.+)$", re.I)
SCENE_NUMBER = re.compile(r"^\s*(\d{1,4})(?:[.)]|\s*[-–—])\s*(.+)$")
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


# --------------------------------------------------------------- screenplay


def parse_screenplay(text: str, *, asset_id: str, filename: str) -> list[dict]:
    lines = text.splitlines()
    scenes: list[dict] = []
    current: dict | None = None

    def close() -> None:
        if current is not None:
            current["description"] = " ".join(current.pop("_action")).strip()
            scenes.append(current)

    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        heading = SCENE_HEADING.match(line)
        if heading:
            close()
            number, remainder = _strip_scene_prefix(line)
            location = remainder
            time_of_day = ""
            parts = re.split(r"\s+[-–—]\s+", remainder, maxsplit=1)
            if len(parts) == 2:
                location, time_of_day = parts[0].strip(), parts[1].strip()
            else:
                match = TIME_WORDS.search(remainder)
                if match and match.start() > 0:
                    location = remainder[: match.start()].strip()
                    time_of_day = remainder[match.start() :].strip()
            index = len(scenes) + 1
            current = {
                "scene_index": index,
                "scene_key": str(number) if number is not None else str(index),
                "scene_heading": f"{heading.group(1).upper()} {remainder}".strip(),
                "location": location.strip(" .,-"),
                "time_of_day": time_of_day.strip(" .,-"),
                "characters": [],
                "environment_name": location.strip(" .,-"),
                "description": "",
                "source_asset_id": asset_id,
                "source_reference": f"{filename} · scene {index}",
                "source_kind": "screenplay",
                "_action": [],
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
    return scenes


# ---------------------------------------------------------- structured data


def _scene_from_row(values: dict[str, str], *, source: dict, fallback_index: int) -> dict:
    raw_index = values.get("scene_index") or ""
    index, _ = _strip_scene_prefix(str(raw_index))
    if index is None:
        digits = re.search(r"(\d{1,4})", str(raw_index))
        index = int(digits.group(1)) if digits else fallback_index
    scene_key = values.get("scene_key") or str(index)
    return {
        "scene_index": index,
        "scene_key": str(scene_key).strip() or str(index),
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
        scenes.append(_scene_from_row(values, source=source, fallback_index=position))
    return scenes


def read_table_rows(
    ext: str, data: bytes
) -> list[dict]:
    """Return [{sheet, row_number, headers, values}] preserving workbook rows."""
    records: list[dict] = []
    if ext == ".csv":
        text = data.decode("utf-8-sig", errors="replace")
        reader = csv.reader(io.StringIO(text))
        rows = list(reader)
        if not rows:
            return records
        headers = [_clean(cell) for cell in rows[0]]
        for number, row in enumerate(rows[1:], start=2):
            if not any(str(cell).strip() for cell in row):
                continue
            records.append(
                {
                    "sheet": "csv",
                    "row_number": number,
                    "headers": headers,
                    "row": [_clean(cell) for cell in row],
                }
            )
        return records

    from openpyxl import load_workbook

    workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    for sheet in workbook.worksheets:
        headers: list[str] = []
        row_number = 0
        for values in sheet.iter_rows(values_only=True):
            row_number += 1
            cells = [_clean(value) for value in values]
            if not any(cells):
                continue
            if not headers:
                headers = cells
                continue
            records.append(
                {
                    "sheet": sheet.title,
                    "row_number": row_number,
                    "headers": headers,
                    "row": cells,
                }
            )
    workbook.close()
    return records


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
        scenes.append(
            _scene_from_row(values, source=source, fallback_index=len(scenes) + 1)
        )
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
        shot_digits = re.search(r"(\d{1,4})", shot_key)
        shots.append(
            {
                "shot_key": shot_key or None,
                "shot_index": int(shot_digits.group(1)) if shot_digits else position,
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
