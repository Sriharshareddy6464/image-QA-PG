import json
import os
import shutil
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import delete, select

from app.config import DATABASE_URL, QUERY_SESSION_DIR
from app.models import (
    QueryRedoCounterRow,
    QueryRedoPromptRow,
    QueryRedoTakeRow,
    QueryRunResultRow,
    QueryRunRow,
    QuerySessionFileRow,
    QuerySessionRow,
)
from app.services import database
from app.services.query_sessions import clean_name

BATCH_ERROR_MESSAGE = "Batch needs shots from the same master."
MAX_REDO_FILE_IDS = 200
MAX_PROMPT_TEXT_LENGTH = 4000


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.isoformat()


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value)


def take_url(session_id: str, prompt_id: str, take_id: str) -> str:
    return f"/api/query-sessions/{session_id}/redo-prompts/{prompt_id}/takes/{take_id}"


def build_prompt_text(
    *,
    mode: str,
    shot_names: list[str],
    master_name: str | None,
    reasons: list[tuple[str, str]],
    instruction: str | None,
) -> str:
    """Deterministic fixed-template prompt built only from known facts."""
    lines: list[str] = []
    if mode == "batch":
        lines.append("Regenerate shots: " + ", ".join(shot_names))
    else:
        lines.append(f"Regenerate shot: {shot_names[0]}")
    if master_name:
        lines.append(f"Master shot: {master_name}")
    if len(reasons) == 1 and mode == "individual":
        lines.append(f"Issue: {reasons[0][1]}")
    elif reasons:
        lines.append("Issues:")
        for shot_name, reason in reasons:
            lines.append(f"- {shot_name}: {reason}")
    if instruction:
        lines.append(f"Instruction: {instruction}")
    return "\n".join(lines)


@dataclass(frozen=True)
class QueryRedoTakeRecord:
    take: int
    id: str
    prompt_id: str
    session_id: str
    name: str
    storage_key: str
    mime_type: str
    size_bytes: int
    created_at: datetime


@dataclass(frozen=True)
class QueryRedoPromptRecord:
    id: str
    session_id: str
    code: str
    mode: str
    file_ids: list[str]
    master_id: str | None
    text: str
    created_at: datetime
    updated_at: datetime
    takes: list[QueryRedoTakeRecord]


def _take_record(row: QueryRedoTakeRow) -> QueryRedoTakeRecord:
    return QueryRedoTakeRecord(
        take=row.take,
        id=row.id,
        prompt_id=row.prompt_id,
        session_id=row.session_id,
        name=row.name,
        storage_key=row.storage_key,
        mime_type=row.mime_type,
        size_bytes=row.size_bytes,
        created_at=_parse(row.created_at),
    )


class QueryRedoStore:
    def __init__(self, root: Path, db_path: Path | None = None):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.db_path = Path(db_path) if db_path else self.root.parent / "imgqa.db"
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

    def _take_path(self, record: QueryRedoTakeRecord) -> Path:
        path = (self.root / record.storage_key).resolve()
        if self.root.resolve() not in path.parents:
            raise ValueError("Stored redo take path escaped the query session storage root.")
        return path

    def _prompt_record(self, session, row: QueryRedoPromptRow) -> QueryRedoPromptRecord:
        take_rows = session.scalars(
            select(QueryRedoTakeRow)
            .where(QueryRedoTakeRow.prompt_id == row.id)
            .order_by(QueryRedoTakeRow.seq)
        ).all()
        try:
            file_ids = json.loads(row.file_ids_json or "[]")
        except (TypeError, json.JSONDecodeError):
            file_ids = []
        return QueryRedoPromptRecord(
            id=row.id,
            session_id=row.session_id,
            code=row.code,
            mode=row.mode,
            file_ids=file_ids if isinstance(file_ids, list) else [],
            master_id=row.master_id,
            text=row.text,
            created_at=_parse(row.created_at),
            updated_at=_parse(row.updated_at),
            takes=[_take_record(item) for item in take_rows],
        )

    def _next_code(self, session, session_id: str) -> str:
        counter = session.get(QueryRedoCounterRow, session_id)
        if counter is None:
            counter = QueryRedoCounterRow(session_id=session_id, next_code=1)
            session.add(counter)
            session.flush()
        num = counter.next_code
        counter.next_code = num + 1
        return f"R-{num:03d}"

    def list_prompts(self, session_id: str) -> list[QueryRedoPromptRecord]:
        with self._factory() as session:
            if session.get(QuerySessionRow, session_id) is None:
                raise KeyError(session_id)
            rows = session.scalars(
                select(QueryRedoPromptRow)
                .where(QueryRedoPromptRow.session_id == session_id)
                .order_by(QueryRedoPromptRow.seq)
            ).all()
            return [self._prompt_record(session, item) for item in rows]

    def get_prompt(self, session_id: str, prompt_id: str) -> QueryRedoPromptRecord | None:
        with self._factory() as session:
            row = session.scalar(
                select(QueryRedoPromptRow).where(
                    QueryRedoPromptRow.session_id == session_id,
                    QueryRedoPromptRow.id == prompt_id,
                )
            )
            return self._prompt_record(session, row) if row is not None else None

    def create_prompts(
        self,
        session_id: str,
        *,
        mode: str,
        file_ids: list[str],
        instruction: str | None = None,
    ) -> list[QueryRedoPromptRecord]:
        if mode not in {"individual", "batch"}:
            raise ValueError("mode must be individual or batch.")
        if not file_ids:
            raise ValueError("Select at least one shot.")
        if len(file_ids) > MAX_REDO_FILE_IDS:
            raise ValueError(f"At most {MAX_REDO_FILE_IDS} shots per request.")
        if len(set(file_ids)) != len(file_ids):
            raise ValueError("Duplicate shot IDs are not allowed.")

        clean_instruction = (instruction or "").strip() or None

        with self._lock, self._factory.begin() as session:
            if session.get(QuerySessionRow, session_id) is None:
                raise KeyError(session_id)

            all_files = session.scalars(
                select(QuerySessionFileRow).where(
                    QuerySessionFileRow.query_session_id == session_id
                )
            ).all()
            shots_by_id = {f.id: f for f in all_files if f.kind == "shot"}
            masters_by_id = {f.id: f for f in all_files if f.kind == "master"}

            for fid in file_ids:
                if fid not in shots_by_id:
                    raise ValueError("Every file_id must be a shot of this session.")

            latest_run = session.scalar(
                select(QueryRunRow)
                .where(QueryRunRow.session_id == session_id)
                .order_by(QueryRunRow.created_at.desc(), QueryRunRow.seq.desc())
                .limit(1)
            )
            results_by_file: dict[str, QueryRunResultRow] = {}
            if latest_run is not None:
                result_rows = session.scalars(
                    select(QueryRunResultRow).where(QueryRunResultRow.run_id == latest_run.id)
                ).all()
                results_by_file = {item.file_id: item for item in result_rows}

            if mode == "batch":
                if len(file_ids) < 2:
                    raise ValueError(BATCH_ERROR_MESSAGE)
                master_ids = [
                    results_by_file[fid].master_id if fid in results_by_file else None
                    for fid in file_ids
                ]
                if any(mid is None for mid in master_ids) or len(set(master_ids)) != 1:
                    raise ValueError(BATCH_ERROR_MESSAGE)
                shared_master_id = master_ids[0]
                master_name = masters_by_id[shared_master_id].name if shared_master_id in masters_by_id else None
                shot_names = [shots_by_id[fid].name for fid in file_ids]
                reasons = [
                    (shots_by_id[fid].name, results_by_file[fid].reason.strip())
                    for fid in file_ids
                    if fid in results_by_file and results_by_file[fid].reason and results_by_file[fid].reason.strip()
                ]
                text = build_prompt_text(
                    mode="batch",
                    shot_names=shot_names,
                    master_name=master_name,
                    reasons=reasons,
                    instruction=clean_instruction,
                )
                now = _iso(_now())
                prompt_id = uuid.uuid4().hex
                code = self._next_code(session, session_id)
                session.add(
                    QueryRedoPromptRow(
                        id=prompt_id,
                        session_id=session_id,
                        code=code,
                        mode="batch",
                        file_ids_json=json.dumps(file_ids, separators=(",", ":")),
                        master_id=shared_master_id,
                        text=text,
                        next_take=2,
                        created_at=now,
                        updated_at=now,
                    )
                )
                created_ids = [prompt_id]
            else:
                created_ids = []
                for fid in file_ids:
                    res = results_by_file.get(fid)
                    mid = res.master_id if res is not None else None
                    master_name = masters_by_id[mid].name if mid and mid in masters_by_id else None
                    shot_name = shots_by_id[fid].name
                    reasons = (
                        [(shot_name, res.reason.strip())]
                        if res is not None and res.reason and res.reason.strip()
                        else []
                    )
                    text = build_prompt_text(
                        mode="individual",
                        shot_names=[shot_name],
                        master_name=master_name,
                        reasons=reasons,
                        instruction=clean_instruction,
                    )
                    now = _iso(_now())
                    prompt_id = uuid.uuid4().hex
                    code = self._next_code(session, session_id)
                    session.add(
                        QueryRedoPromptRow(
                            id=prompt_id,
                            session_id=session_id,
                            code=code,
                            mode="individual",
                            file_ids_json=json.dumps([fid], separators=(",", ":")),
                            master_id=mid,
                            text=text,
                            next_take=2,
                            created_at=now,
                            updated_at=now,
                        )
                    )
                    created_ids.append(prompt_id)

        with self._factory() as session:
            rows = session.scalars(
                select(QueryRedoPromptRow)
                .where(
                    QueryRedoPromptRow.session_id == session_id,
                    QueryRedoPromptRow.id.in_(created_ids),
                )
                .order_by(QueryRedoPromptRow.seq)
            ).all()
            return [self._prompt_record(session, item) for item in rows]

    def update_prompt_text(self, session_id: str, prompt_id: str, text: str) -> QueryRedoPromptRecord | None:
        if len(text) > MAX_PROMPT_TEXT_LENGTH:
            raise ValueError(f"text must be at most {MAX_PROMPT_TEXT_LENGTH} characters.")
        with self._lock, self._factory.begin() as session:
            row = session.scalar(
                select(QueryRedoPromptRow).where(
                    QueryRedoPromptRow.session_id == session_id,
                    QueryRedoPromptRow.id == prompt_id,
                )
            )
            if row is None:
                return None
            row.text = text
            row.updated_at = _iso(_now())
        return self.get_prompt(session_id, prompt_id)

    def delete_prompt(self, session_id: str, prompt_id: str) -> bool:
        with self._lock:
            if self.get_prompt(session_id, prompt_id) is None:
                return False
            prompt_dir = self.root / session_id / "redo" / prompt_id
            quarantine = self.root / session_id / "redo" / f".delete-{prompt_id}-{uuid.uuid4().hex}"
            moved = False
            if prompt_dir.exists():
                os.replace(prompt_dir, quarantine)
                moved = True
            try:
                with self._factory.begin() as session:
                    result = session.execute(
                        delete(QueryRedoPromptRow).where(
                            QueryRedoPromptRow.session_id == session_id,
                            QueryRedoPromptRow.id == prompt_id,
                        )
                    )
                    if not result.rowcount:
                        if moved:
                            os.replace(quarantine, prompt_dir)
                        return False
            except Exception:
                if moved and quarantine.exists():
                    os.replace(quarantine, prompt_dir)
                raise
            if moved:
                shutil.rmtree(quarantine, ignore_errors=True)
            return True

    def add_take(
        self,
        session_id: str,
        prompt_id: str,
        *,
        name: str,
        ext: str,
        mime_type: str,
        data: bytes,
    ) -> QueryRedoTakeRecord:
        with self._lock:
            with self._factory() as session:
                prompt_row = session.scalar(
                    select(QueryRedoPromptRow).where(
                        QueryRedoPromptRow.session_id == session_id,
                        QueryRedoPromptRow.id == prompt_id,
                    )
                )
                if prompt_row is None:
                    raise KeyError(prompt_id)

            take_id = uuid.uuid4().hex
            storage_key = f"{session_id}/redo/{prompt_id}/{take_id}{ext}"
            target_path = (self.root / storage_key).resolve()
            if self.root.resolve() not in target_path.parents:
                raise ValueError("Stored redo take path escaped the query session storage root.")
            target_path.parent.mkdir(parents=True, exist_ok=True)
            temporary_path = target_path.with_name(f".{take_id}.upload")
            try:
                temporary_path.write_bytes(data)
                os.replace(temporary_path, target_path)
                with self._factory.begin() as session:
                    prompt_row = session.scalar(
                        select(QueryRedoPromptRow).where(
                            QueryRedoPromptRow.session_id == session_id,
                            QueryRedoPromptRow.id == prompt_id,
                        )
                    )
                    if prompt_row is None:
                        raise KeyError(prompt_id)
                    take_number = prompt_row.next_take
                    prompt_row.next_take = take_number + 1
                    prompt_row.updated_at = _iso(_now())
                    created_at = _now()
                    take_row = QueryRedoTakeRow(
                        id=take_id,
                        prompt_id=prompt_id,
                        session_id=session_id,
                        take=take_number,
                        name=clean_name(name),
                        storage_key=storage_key,
                        mime_type=mime_type,
                        size_bytes=len(data),
                        created_at=_iso(created_at),
                    )
                    session.add(take_row)
                    session.flush()
                    record = _take_record(take_row)
            except Exception:
                temporary_path.unlink(missing_ok=True)
                target_path.unlink(missing_ok=True)
                raise
            return record

    def get_take(self, session_id: str, prompt_id: str, take_id: str) -> QueryRedoTakeRecord | None:
        with self._factory() as session:
            row = session.scalar(
                select(QueryRedoTakeRow).where(
                    QueryRedoTakeRow.session_id == session_id,
                    QueryRedoTakeRow.prompt_id == prompt_id,
                    QueryRedoTakeRow.id == take_id,
                )
            )
            return _take_record(row) if row is not None else None

    def take_path(self, record: QueryRedoTakeRecord) -> Path:
        return self._take_path(record)


store = QueryRedoStore(QUERY_SESSION_DIR)
