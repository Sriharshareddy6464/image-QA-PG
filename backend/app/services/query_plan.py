"""Deterministic parsing, persistence, and linking for query session shot sheets.

Never opens or downloads any link from uploaded sheets. Never guesses links.
"""

from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path

from sqlalchemy import delete, select

from app.config import DATABASE_URL, QUERY_SESSION_DIR
from app.models import (
    QueryPlanProblemRow,
    QueryPlanSceneRow,
    QueryPlanShotRow,
    QuerySessionFileRow,
    QuerySessionRow,
)
from app.services import database
from app.services import document_intelligence as docs
from app.services.ingest.builder import (
    _as_int,
    _clean_value,
    is_empty_sheet_token,
    parse_master_prompt_people,
    parse_people_and_insert,
    parse_reuse_ref,
)
from app.services.ingest.classifier import (
    DIALOGUE_SHEET_MESSAGE,
    MASTER_SHOT_ALIASES,
    PRODUCTION_SHOT_ALIASES,
    classify_query_sheet_headers,
    map_fields,
)

_SCENE_NUM_RE = re.compile(r"(?:scene|sc|s)?[\s._\-]*0*(\d+)$", re.I)
_STRIP_NOISE_NUM_RE = re.compile(
    r"(?:scene|sc|take|tk|ver|version|v)[\s._\-]*0*\d+", re.I
)
_SHOT_NUM_TOKEN_RE = re.compile(r"\d+")


class DialogueSheetError(ValueError):
    pass


class UnsupportedSheetError(ValueError):
    pass


def _parse_scene_int(value) -> int | None:
    number = _as_int(value)
    if number is not None:
        return number
    text = _clean_value(value)
    if not text or is_empty_sheet_token(text):
        return None
    match = _SCENE_NUM_RE.fullmatch(text.strip())
    return int(match.group(1)) if match else None


def _parse_shot_int(value) -> int | None:
    number = _as_int(value)
    if number is not None:
        return number
    text = _clean_value(value)
    if not text or is_empty_sheet_token(text):
        return None
    match = re.fullmatch(r"(?:shot|sh)?[\s._\-#]*0*(\d+)(?:\.0+)?", text.strip(), re.I)
    return int(match.group(1)) if match else None


def _is_row_empty(row: list) -> bool:
    return all(is_empty_sheet_token(cell) or not str(cell or "").strip() for cell in row)


def parse_query_sheet_bytes(filename: str, data: bytes) -> dict:
    """Parse an XLSX or CSV sheet by inspecting its columns only.

    Returns {'type': 'master'|'production', 'scenes'|'shots': [...], 'problems': [...]}.
    Raises DialogueSheetError for dialogue sheets, UnsupportedSheetError otherwise.
    """
    ext = Path(filename).suffix.lower()
    if ext not in {".xlsx", ".csv"}:
        raise UnsupportedSheetError("Use an XLSX or CSV sheet file.")
    try:
        records = docs.read_table_rows(ext, data)
    except Exception as exc:
        raise UnsupportedSheetError(f"Could not read sheet: {type(exc).__name__}.") from exc
    if not records:
        raise UnsupportedSheetError("Sheet has no header or data rows.")

    headers = records[0].get("headers") or []
    sheet_type = classify_query_sheet_headers(headers)
    if sheet_type == "dialogue":
        raise DialogueSheetError(DIALOGUE_SHEET_MESSAGE)
    if sheet_type not in {"master", "production"}:
        raise UnsupportedSheetError(
            "Could not recognize columns. Upload a MasterShot or Production Shots sheet."
        )

    # Filter to the first sheet if workbook has multiple tabs? Keep all tabs matching headers.
    first_sheet = records[0].get("sheet")
    sheet_rows = [r for r in records if r.get("sheet") == first_sheet]

    if sheet_type == "master":
        return _parse_master_rows(headers, sheet_rows)
    return _parse_production_rows(headers, sheet_rows)


def _parse_master_rows(headers: list, rows: list[dict]) -> dict:
    mapping = map_fields(headers, MASTER_SHOT_ALIASES)
    scenes: list[dict] = []
    problems: list[dict] = []
    seen_scenes: set[int] = set()

    def get(row: list, field: str):
        idx = mapping.get(field)
        if idx is None or idx >= len(row):
            return None
        return row[idx]

    for record in rows:
        row = record.get("row") or []
        row_num = record.get("row_number")
        if _is_row_empty(row):
            continue
        raw_scene = get(row, "scene")
        scene_num = _parse_scene_int(raw_scene)
        if scene_num is None:
            problems.append(
                {
                    "sheet": "master",
                    "row": row_num,
                    "text": f"Could not read scene number from '{_clean_value(raw_scene) or ''}'.",
                }
            )
            continue
        if scene_num in seen_scenes:
            problems.append(
                {
                    "sheet": "master",
                    "row": row_num,
                    "text": f"Duplicate scene {scene_num}; kept the first row.",
                }
            )
            continue
        seen_scenes.add(scene_num)

        prompt_raw = get(row, "prompt")
        prompt = None if is_empty_sheet_token(prompt_raw) else _clean_value(prompt_raw)
        people, people_count = parse_master_prompt_people(prompt)
        if people_count is not None and people and len(people) != people_count:
            problems.append(
                {
                    "sheet": "master",
                    "row": row_num,
                    "text": f"Scene {scene_num} prompt says {people_count} people, found {len(people)} names.",
                }
            )
        scenes.append(
            {
                "scene": scene_num,
                "prompt": prompt,
                "people": people,
                "people_count": people_count,
            }
        )

    return {"type": "master", "scenes": scenes, "problems": problems}


def _parse_production_rows(headers: list, rows: list[dict]) -> dict:
    mapping = map_fields(headers, PRODUCTION_SHOT_ALIASES)
    shots: list[dict] = []
    problems: list[dict] = []
    seen_numbers: dict[int, int | None] = {}

    def get(row: list, field: str):
        idx = mapping.get(field)
        if idx is None or idx >= len(row):
            return None
        return row[idx]

    for record in rows:
        row = record.get("row") or []
        row_num = record.get("row_number")
        if _is_row_empty(row):
            continue
        raw_shot = get(row, "shot")
        shot_num = _parse_shot_int(raw_shot)
        if shot_num is None:
            problems.append(
                {
                    "sheet": "production",
                    "row": row_num,
                    "text": f"Could not read shot number from '{_clean_value(raw_shot) or ''}'.",
                }
            )
            continue
        if shot_num in seen_numbers:
            problems.append(
                {
                    "sheet": "production",
                    "row": row_num,
                    "text": f"Duplicate shot #{shot_num}; kept the first row.",
                }
            )
            continue
        seen_numbers[shot_num] = row_num

        raw_scene = get(row, "scene")
        scene_num = _parse_scene_int(raw_scene)
        if raw_scene is not None and not is_empty_sheet_token(raw_scene) and scene_num is None:
            problems.append(
                {
                    "sheet": "production",
                    "row": row_num,
                    "text": f"Shot #{shot_num}: could not read scene number from '{_clean_value(raw_scene)}'.",
                }
            )

        raw_type = get(row, "type")
        shot_type = None if is_empty_sheet_token(raw_type) else _clean_value(raw_type)

        raw_reuse = get(row, "reuse_of")
        reuse_of = parse_reuse_ref(raw_reuse)
        raw_reuse_text = _clean_value(raw_reuse)
        if reuse_of is None and raw_reuse_text and "reuse" in raw_reuse_text.lower():
            problems.append(
                {
                    "sheet": "production",
                    "row": row_num,
                    "text": f"Shot #{shot_num}: could not read reuse target from '{raw_reuse_text}'.",
                }
            )

        people, is_insert = parse_people_and_insert(get(row, "characters"))
        raw_line = get(row, "line")
        line = None if is_empty_sheet_token(raw_line) else _clean_value(raw_line)
        raw_cam = get(row, "camera_prompt")
        camera_prompt = None if is_empty_sheet_token(raw_cam) else _clean_value(raw_cam)

        shots.append(
            {
                "number": shot_num,
                "scene": scene_num,
                "type": shot_type,
                "is_insert": bool(is_insert),
                "reuse_of": reuse_of,
                "people": people,
                "line": line,
                "camera_prompt": camera_prompt,
                "_row": row_num,
            }
        )

    by_number = {s["number"]: s for s in shots}
    for shot in shots:
        target_num = shot.get("reuse_of")
        if target_num is None:
            continue
        target = by_number.get(target_num)
        if target is None:
            problems.append(
                {
                    "sheet": "production",
                    "row": shot.get("_row"),
                    "text": f"Shot #{shot['number']} reuses missing shot #{target_num}.",
                }
            )
        elif target.get("reuse_of") is not None:
            problems.append(
                {
                    "sheet": "production",
                    "row": shot.get("_row"),
                    "text": f"Shot #{shot['number']} reuses shot #{target_num}, which is itself a reuse.",
                }
            )

    for shot in shots:
        shot.pop("_row", None)

    return {"type": "production", "shots": shots, "problems": problems}


def _file_matches_shot(filename: str, shot_number: int, people: list[str]) -> bool:
    if not people:
        return False
    stem = Path(filename).stem
    cleaned = _STRIP_NOISE_NUM_RE.sub(" ", stem)
    numbers = {int(tok) for tok in _SHOT_NUM_TOKEN_RE.findall(cleaned)}
    if shot_number not in numbers:
        return False
    # Tokenize name with non-alphanumeric separators as boundaries
    normalized_stem = re.sub(r"[^a-z0-9]+", " ", stem.casefold()).strip()
    words = set(normalized_stem.split())
    for person in people:
        person_words = re.sub(r"[^a-z0-9]+", " ", person.casefold()).strip().split()
        if not person_words:
            continue
        if len(person_words) == 1:
            if person_words[0] in words:
                return True
        else:
            if " ".join(person_words) in normalized_stem:
                return True
    return False


def _suggest_file_id(
    shot_number: int,
    people: list[str],
    available_shots: list[tuple[str, str]],
) -> str | None:
    if not people or not available_shots:
        return None
    matches = [
        fid for fid, name in available_shots if _file_matches_shot(name, shot_number, people)
    ]
    return matches[0] if len(matches) == 1 else None


class QueryPlanStore:
    def __init__(self, db_path: Path | None = None):
        self.db_path = Path(db_path) if db_path else Path(QUERY_SESSION_DIR).parent / "imgqa.db"
        if db_path:
            self._url = database.sqlite_url(self.db_path)
        elif os.getenv("DATABASE_URL", "").strip():
            self._url = DATABASE_URL
        else:
            self._url = database.sqlite_url(self.db_path)
        self._factory = database.make_session_factory(self._url)
        self._lock = threading.RLock()

    def close(self) -> None:
        database.get_engine(self._url).dispose()

    def apply_sheet_upload(self, session_id: str, parsed: dict) -> None:
        sheet_type = parsed["type"]
        with self._lock, self._factory.begin() as session:
            if session.get(QuerySessionRow, session_id) is None:
                raise KeyError(session_id)

            valid_masters = set(
                session.scalars(
                    select(QuerySessionFileRow.id).where(
                        QuerySessionFileRow.query_session_id == session_id,
                        QuerySessionFileRow.kind == "master",
                    )
                ).all()
            )
            valid_shots = set(
                session.scalars(
                    select(QuerySessionFileRow.id).where(
                        QuerySessionFileRow.query_session_id == session_id,
                        QuerySessionFileRow.kind == "shot",
                    )
                ).all()
            )

            session.execute(
                delete(QueryPlanProblemRow).where(
                    QueryPlanProblemRow.session_id == session_id,
                    QueryPlanProblemRow.sheet == sheet_type,
                )
            )
            for prob in parsed.get("problems") or []:
                session.add(
                    QueryPlanProblemRow(
                        session_id=session_id,
                        sheet=str(prob.get("sheet") or sheet_type),
                        row=prob.get("row"),
                        text=str(prob.get("text") or ""),
                    )
                )

            if sheet_type == "master":
                old_rows = session.scalars(
                    select(QueryPlanSceneRow).where(QueryPlanSceneRow.session_id == session_id)
                ).all()
                old_links = {
                    row.scene: row.master_id
                    for row in old_rows
                    if row.master_id and row.master_id in valid_masters
                }
                session.execute(
                    delete(QueryPlanSceneRow).where(QueryPlanSceneRow.session_id == session_id)
                )
                for item in parsed.get("scenes") or []:
                    session.add(
                        QueryPlanSceneRow(
                            session_id=session_id,
                            scene=int(item["scene"]),
                            prompt=item.get("prompt"),
                            people_json=json.dumps(item.get("people") or [], separators=(",", ":")),
                            people_count=item.get("people_count"),
                            master_id=old_links.get(int(item["scene"])),
                        )
                    )
            elif sheet_type == "production":
                old_rows = session.scalars(
                    select(QueryPlanShotRow).where(QueryPlanShotRow.session_id == session_id)
                ).all()
                old_links = {
                    row.number: row.file_id
                    for row in old_rows
                    if row.file_id and row.file_id in valid_shots
                }
                used_files: set[str] = set()
                session.execute(
                    delete(QueryPlanShotRow).where(QueryPlanShotRow.session_id == session_id)
                )
                for item in parsed.get("shots") or []:
                    num = int(item["number"])
                    reuse_of = item.get("reuse_of")
                    linked_file = None
                    if reuse_of is None:
                        candidate = old_links.get(num)
                        if candidate and candidate not in used_files:
                            linked_file = candidate
                            used_files.add(candidate)
                    session.add(
                        QueryPlanShotRow(
                            session_id=session_id,
                            number=num,
                            scene=item.get("scene"),
                            type=item.get("type"),
                            is_insert=1 if item.get("is_insert") else 0,
                            reuse_of=reuse_of,
                            people_json=json.dumps(item.get("people") or [], separators=(",", ":")),
                            line=item.get("line"),
                            camera_prompt=item.get("camera_prompt"),
                            file_id=linked_file,
                        )
                    )

    def clear_sheet(self, session_id: str, sheet_type: str) -> None:
        with self._lock, self._factory.begin() as session:
            session.execute(
                delete(QueryPlanProblemRow).where(
                    QueryPlanProblemRow.session_id == session_id,
                    QueryPlanProblemRow.sheet == sheet_type,
                )
            )
            if sheet_type == "master":
                session.execute(
                    delete(QueryPlanSceneRow).where(QueryPlanSceneRow.session_id == session_id)
                )
            elif sheet_type == "production":
                session.execute(
                    delete(QueryPlanShotRow).where(QueryPlanShotRow.session_id == session_id)
                )

    def cleanup_deleted_file(self, session_id: str, file_id: str, kind: str) -> None:
        if kind == "master_sheet":
            self.clear_sheet(session_id, "master")
            return
        if kind == "sheet":
            self.clear_sheet(session_id, "production")
            return
        with self._lock, self._factory.begin() as session:
            if kind == "master":
                rows = session.scalars(
                    select(QueryPlanSceneRow).where(
                        QueryPlanSceneRow.session_id == session_id,
                        QueryPlanSceneRow.master_id == file_id,
                    )
                ).all()
                for row in rows:
                    row.master_id = None
            elif kind == "shot":
                rows = session.scalars(
                    select(QueryPlanShotRow).where(
                        QueryPlanShotRow.session_id == session_id,
                        QueryPlanShotRow.file_id == file_id,
                    )
                ).all()
                for row in rows:
                    row.file_id = None

    def get_plan(self, session_id: str) -> dict:
        with self._factory() as session:
            if session.get(QuerySessionRow, session_id) is None:
                raise KeyError(session_id)
            scene_rows = session.scalars(
                select(QueryPlanSceneRow)
                .where(QueryPlanSceneRow.session_id == session_id)
                .order_by(QueryPlanSceneRow.scene)
            ).all()
            shot_rows = session.scalars(
                select(QueryPlanShotRow)
                .where(QueryPlanShotRow.session_id == session_id)
                .order_by(QueryPlanShotRow.seq)
            ).all()
            problem_rows = session.scalars(
                select(QueryPlanProblemRow)
                .where(QueryPlanProblemRow.session_id == session_id)
                .order_by(QueryPlanProblemRow.seq)
            ).all()
            file_rows = session.scalars(
                select(QuerySessionFileRow)
                .where(QuerySessionFileRow.query_session_id == session_id)
                .order_by(QuerySessionFileRow.seq)
            ).all()

        valid_master_ids = {f.id for f in file_rows if f.kind == "master"}
        shot_files = [(f.id, f.name) for f in file_rows if f.kind == "shot"]
        valid_shot_ids = {fid for fid, _ in shot_files}

        masters = []
        for row in scene_rows:
            try:
                people = json.loads(row.people_json or "[]")
            except (TypeError, json.JSONDecodeError):
                people = []
            mid = row.master_id if row.master_id in valid_master_ids else None
            masters.append(
                {
                    "scene": row.scene,
                    "prompt": row.prompt,
                    "people": people if isinstance(people, list) else [],
                    "people_count": row.people_count,
                    "master_id": mid,
                }
            )

        linked_file_ids: set[str] = set()
        raw_shots_by_num: dict[int, QueryPlanShotRow] = {}
        for row in shot_rows:
            raw_shots_by_num[row.number] = row
            if row.reuse_of is None and row.file_id and row.file_id in valid_shot_ids:
                linked_file_ids.add(row.file_id)

        available_shots = [(fid, name) for fid, name in shot_files if fid not in linked_file_ids]

        shots = []
        new_count = 0
        reuse_count = 0
        inserts_count = 0
        linked_count = 0

        for row in shot_rows:
            try:
                people = json.loads(row.people_json or "[]")
            except (TypeError, json.JSONDecodeError):
                people = []
            people_list = people if isinstance(people, list) else []
            is_insert = bool(row.is_insert)
            if row.reuse_of is None:
                new_count += 1
                if is_insert:
                    inserts_count += 1
                effective_file_id = row.file_id if row.file_id in valid_shot_ids else None
                if effective_file_id:
                    linked_count += 1
                    suggested = None
                else:
                    suggested = _suggest_file_id(row.number, people_list, available_shots)
            else:
                reuse_count += 1
                source_row = raw_shots_by_num.get(row.reuse_of)
                if source_row is not None and source_row.reuse_of is None and source_row.file_id in valid_shot_ids:
                    effective_file_id = source_row.file_id
                else:
                    effective_file_id = None
                suggested = None

            shots.append(
                {
                    "number": row.number,
                    "scene": row.scene,
                    "type": row.type,
                    "is_insert": is_insert,
                    "reuse_of": row.reuse_of,
                    "people": people_list,
                    "line": row.line,
                    "camera_prompt": row.camera_prompt,
                    "file_id": effective_file_id,
                    "suggested_file_id": suggested,
                }
            )

        return {
            "masters": masters,
            "shots": shots,
            "counts": {
                "total": len(shots),
                "new": new_count,
                "reuse": reuse_count,
                "inserts": inserts_count,
                "linked": linked_count,
                "missing": max(0, new_count - linked_count),
            },
            "problems": [
                {"sheet": row.sheet, "row": row.row, "text": row.text}
                for row in problem_rows
            ],
        }

    def set_scene_master(self, session_id: str, scene: int, master_id: str | None) -> dict:
        with self._lock, self._factory.begin() as session:
            if session.get(QuerySessionRow, session_id) is None:
                raise KeyError("session")
            row = session.scalar(
                select(QueryPlanSceneRow).where(
                    QueryPlanSceneRow.session_id == session_id,
                    QueryPlanSceneRow.scene == scene,
                )
            )
            if row is None:
                raise KeyError("scene")
            if master_id is None or (isinstance(master_id, str) and not master_id.strip()):
                row.master_id = None
            else:
                exists = session.scalar(
                    select(QuerySessionFileRow.id).where(
                        QuerySessionFileRow.query_session_id == session_id,
                        QuerySessionFileRow.id == master_id,
                        QuerySessionFileRow.kind == "master",
                    )
                )
                if exists is None:
                    raise ValueError("master_id must be an uploaded master shot of this session.")
                row.master_id = master_id
        return self.get_plan(session_id)

    def set_shot_file(self, session_id: str, number: int, file_id: str | None) -> dict:
        with self._lock, self._factory.begin() as session:
            if session.get(QuerySessionRow, session_id) is None:
                raise KeyError("session")
            row = session.scalar(
                select(QueryPlanShotRow).where(
                    QueryPlanShotRow.session_id == session_id,
                    QueryPlanShotRow.number == number,
                )
            )
            if row is None:
                raise KeyError("shot")
            if row.reuse_of is not None:
                raise ValueError("A reused shot uses its source shot's image and cannot be linked separately.")
            if file_id is None or (isinstance(file_id, str) and not file_id.strip()):
                row.file_id = None
            else:
                exists = session.scalar(
                    select(QuerySessionFileRow.id).where(
                        QuerySessionFileRow.query_session_id == session_id,
                        QuerySessionFileRow.id == file_id,
                        QuerySessionFileRow.kind == "shot",
                    )
                )
                if exists is None:
                    raise ValueError("file_id must be an uploaded shot of this session.")
                other = session.scalar(
                    select(QueryPlanShotRow).where(
                        QueryPlanShotRow.session_id == session_id,
                        QueryPlanShotRow.file_id == file_id,
                        QueryPlanShotRow.number != number,
                    )
                )
                if other is not None:
                    raise ValueError(f"This image is already linked to Shot {other.number}.")
                row.file_id = file_id
        return self.get_plan(session_id)

    def shot_info_map(self, session_id: str) -> dict[str, dict]:
        """Map linked shot file_id -> sheet metadata and resolved scene master_id."""
        with self._factory() as session:
            shot_rows = session.scalars(
                select(QueryPlanShotRow).where(
                    QueryPlanShotRow.session_id == session_id,
                    QueryPlanShotRow.file_id.is_not(None),
                    QueryPlanShotRow.reuse_of.is_(None),
                )
            ).all()
            if not shot_rows:
                return {}
            scene_rows = session.scalars(
                select(QueryPlanSceneRow).where(QueryPlanSceneRow.session_id == session_id)
            ).all()
            valid_masters = set(
                session.scalars(
                    select(QuerySessionFileRow.id).where(
                        QuerySessionFileRow.query_session_id == session_id,
                        QuerySessionFileRow.kind == "master",
                    )
                ).all()
            )
            scene_master = {
                row.scene: (row.master_id if row.master_id in valid_masters else None)
                for row in scene_rows
            }
            mapping: dict[str, dict] = {}
            for row in shot_rows:
                try:
                    people = json.loads(row.people_json or "[]")
                except (TypeError, json.JSONDecodeError):
                    people = []
                people_list = people if isinstance(people, list) else []
                is_insert = bool(row.is_insert)
                mapping[row.file_id] = {
                    "number": row.number,
                    "scene": row.scene,
                    "type": row.type,
                    "is_insert": is_insert,
                    "people": people_list,
                    "line": row.line,
                    "camera_prompt": row.camera_prompt,
                    "sheet_master_id": scene_master.get(row.scene) if row.scene is not None else None,
                    "expected": {
                        "people": people_list,
                        "count": None if is_insert else len(people_list),
                    },
                }
            return mapping


store = QueryPlanStore()
