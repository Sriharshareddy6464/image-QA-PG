import os
import shutil
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np
from fastapi import UploadFile
from sqlalchemy import delete, func, select

from app.config import DATABASE_URL, MAX_DOCUMENT_BYTES, QUERY_MAX_IMAGE_BYTES
from app.models import (
    QueryPlanProblemRow,
    QueryPlanSceneRow,
    QueryPlanShotRow,
    QueryRunResultRow,
    QueryRunRow,
    QuerySessionFileRow,
    QuerySessionRow,
)
from app.services import database

DEFAULT_TITLE = "Untitled query session"
MAX_TITLE_LENGTH = 200
MAX_MASTER_SHOTS = 10
IMAGE_MIME_BY_EXTENSION = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}
SHEET_MIME_BY_EXTENSION = {
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".csv": "text/csv",
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".md": "text/markdown",
    ".txt": "text/plain",
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.isoformat()


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value)


def clean_name(raw: str | None) -> str:
    name = (raw or "upload").replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(ch for ch in name if ch >= " " and ch != "\x7f").strip()
    return (name or "upload")[:255]


def _image_type(data: bytes) -> tuple[str, str] | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        mime = "image/png"
        ext = ".png"
    elif data.startswith(b"\xff\xd8\xff"):
        mime = "image/jpeg"
        ext = ".jpg"
    elif len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        mime = "image/webp"
        ext = ".webp"
    else:
        return None
    decoded = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
    if decoded is None:
        return None
    return mime, ext


async def validate_query_image(upload: UploadFile) -> tuple[bytes, str, str, str]:
    name = clean_name(upload.filename)
    ext = Path(name).suffix.lower()
    if ext not in IMAGE_MIME_BY_EXTENSION:
        raise ValueError("Use a PNG, JPG, JPEG or WebP image.")
    if upload.size is not None and upload.size > QUERY_MAX_IMAGE_BYTES:
        raise ValueError(f"Image exceeds the {QUERY_MAX_IMAGE_BYTES // (1024 * 1024)} MB limit.")
    data = await upload.read()
    if not data:
        raise ValueError("File is empty.")
    if len(data) > QUERY_MAX_IMAGE_BYTES:
        raise ValueError(f"Image exceeds the {QUERY_MAX_IMAGE_BYTES // (1024 * 1024)} MB limit.")
    detected = _image_type(data)
    if detected is None:
        raise ValueError("File content is not a valid PNG, JPG or WebP image.")
    mime_type, detected_ext = detected
    compatible = {".jpeg": ".jpg"}.get(ext, ext)
    if compatible != detected_ext:
        raise ValueError("Image content does not match its filename extension.")
    return data, ext, mime_type, name


async def validate_query_sheet(upload: UploadFile) -> tuple[bytes, str, str, str]:
    name = clean_name(upload.filename)
    ext = Path(name).suffix.lower()
    mime_type = SHEET_MIME_BY_EXTENSION.get(ext)
    if mime_type is None:
        raise ValueError("Use an XLSX, CSV, PDF, DOCX, MD or TXT file.")
    if upload.size is not None and upload.size > MAX_DOCUMENT_BYTES:
        raise ValueError(f"File exceeds the {MAX_DOCUMENT_BYTES // (1024 * 1024)} MB limit.")
    data = await upload.read()
    if not data:
        raise ValueError("File is empty.")
    if len(data) > MAX_DOCUMENT_BYTES:
        raise ValueError(f"File exceeds the {MAX_DOCUMENT_BYTES // (1024 * 1024)} MB limit.")
    return data, ext, mime_type, name


@dataclass(frozen=True)
class QuerySessionFileRecord:
    id: str
    query_session_id: str
    name: str
    kind: str
    storage_key: str
    mime_type: str
    size_bytes: int
    created_at: datetime


@dataclass(frozen=True)
class QuerySessionRecord:
    id: str
    title: str
    created_at: datetime
    updated_at: datetime
    master_shots: list[QuerySessionFileRecord]
    shot_sheet: QuerySessionFileRecord | None
    master_sheet: QuerySessionFileRecord | None
    shots: list[QuerySessionFileRecord]


@dataclass(frozen=True)
class QuerySessionSummary:
    id: str
    title: str
    created_at: datetime
    updated_at: datetime
    master_count: int
    shot_count: int


def _file_record(row: QuerySessionFileRow) -> QuerySessionFileRecord:
    return QuerySessionFileRecord(
        id=row.id,
        query_session_id=row.query_session_id,
        name=row.name,
        kind=row.kind,
        storage_key=row.storage_key,
        mime_type=row.mime_type,
        size_bytes=row.size_bytes,
        created_at=_parse(row.created_at),
    )


class QuerySessionStore:
    """Persistent query sessions with server-generated, session-scoped storage keys."""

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

    def _file_path(self, record: QuerySessionFileRecord) -> Path:
        path = (self.root / record.storage_key).resolve()
        if self.root.resolve() not in path.parents:
            raise ValueError("Stored file path escaped the query session storage root.")
        return path

    def create(self, title: str | None = None) -> QuerySessionRecord:
        title = (title or "").strip() or DEFAULT_TITLE
        if len(title) > MAX_TITLE_LENGTH:
            raise ValueError("title must be at most 200 characters")
        session_id = uuid.uuid4().hex
        moment = _now()
        session_dir = self.root / session_id
        with self._lock:
            session_dir.mkdir(parents=True, exist_ok=False)
            try:
                with self._factory.begin() as session:
                    session.add(
                        QuerySessionRow(
                            id=session_id,
                            title=title,
                            created_at=_iso(moment),
                            updated_at=_iso(moment),
                        )
                    )
            except Exception:
                shutil.rmtree(session_dir, ignore_errors=True)
                raise
        result = self.get(session_id)
        assert result is not None
        return result

    def get(self, session_id: str) -> QuerySessionRecord | None:
        with self._factory() as session:
            row = session.get(QuerySessionRow, session_id)
            if row is None:
                return None
            files = session.scalars(
                select(QuerySessionFileRow)
                .where(QuerySessionFileRow.query_session_id == session_id)
                .order_by(QuerySessionFileRow.seq)
            ).all()
            records = [_file_record(item) for item in files]
            return QuerySessionRecord(
                id=row.id,
                title=row.title,
                created_at=_parse(row.created_at),
                updated_at=_parse(row.updated_at),
                master_shots=[item for item in records if item.kind == "master"],
                shot_sheet=next((item for item in records if item.kind == "sheet"), None),
                master_sheet=next((item for item in records if item.kind == "master_sheet"), None),
                shots=[item for item in records if item.kind == "shot"],
            )

    def rename(self, session_id: str, title: str) -> QuerySessionRecord | None:
        title = title.strip()
        if not title:
            raise ValueError("title must not be empty")
        if len(title) > MAX_TITLE_LENGTH:
            raise ValueError("title must be at most 200 characters")
        with self._lock, self._factory.begin() as session:
            row = session.get(QuerySessionRow, session_id)
            if row is None:
                return None
            row.title = title
            row.updated_at = _iso(_now())
        return self.get(session_id)

    def list_summaries(self, limit: int, offset: int) -> tuple[list[QuerySessionSummary], int]:
        master_count = (
            select(func.count(QuerySessionFileRow.seq))
            .where(
                QuerySessionFileRow.query_session_id == QuerySessionRow.id,
                QuerySessionFileRow.kind == "master",
            )
            .scalar_subquery()
        )
        shot_count = (
            select(func.count(QuerySessionFileRow.seq))
            .where(
                QuerySessionFileRow.query_session_id == QuerySessionRow.id,
                QuerySessionFileRow.kind == "shot",
            )
            .scalar_subquery()
        )
        statement = (
            select(QuerySessionRow, master_count.label("master_count"), shot_count.label("shot_count"))
            .order_by(QuerySessionRow.created_at.desc(), QuerySessionRow.id.desc())
            .limit(limit)
            .offset(offset)
        )
        with self._factory() as session:
            rows = session.execute(statement).all()
            total = session.scalar(select(func.count(QuerySessionRow.id))) or 0
        return (
            [
                QuerySessionSummary(
                    id=row.QuerySessionRow.id,
                    title=row.QuerySessionRow.title,
                    created_at=_parse(row.QuerySessionRow.created_at),
                    updated_at=_parse(row.QuerySessionRow.updated_at),
                    master_count=row.master_count,
                    shot_count=row.shot_count,
                )
                for row in rows
            ],
            total,
        )

    def add_file(
        self,
        session_id: str,
        *,
        name: str,
        kind: str,
        ext: str,
        mime_type: str,
        data: bytes,
    ) -> QuerySessionFileRecord:
        if kind not in {"master", "shot", "sheet", "master_sheet"}:
            raise ValueError("Unsupported query session file kind.")
        with self._lock:
            previous: QuerySessionFileRecord | None = None
            with self._factory() as session:
                row = session.get(QuerySessionRow, session_id)
                if row is None:
                    raise KeyError(session_id)
                if kind == "master":
                    count = session.scalar(
                        select(func.count(QuerySessionFileRow.seq)).where(
                            QuerySessionFileRow.query_session_id == session_id,
                            QuerySessionFileRow.kind == "master",
                        )
                    ) or 0
                    if count >= MAX_MASTER_SHOTS:
                        raise ValueError("Maximum of 10 master shots per session.")
                if kind in {"sheet", "master_sheet"}:
                    old_row = session.scalar(
                        select(QuerySessionFileRow).where(
                            QuerySessionFileRow.query_session_id == session_id,
                            QuerySessionFileRow.kind == kind,
                        )
                    )
                    if old_row is not None:
                        previous = _file_record(old_row)

            file_id = uuid.uuid4().hex
            storage_key = f"{session_id}/{file_id}{ext}"
            record = QuerySessionFileRecord(
                id=file_id,
                query_session_id=session_id,
                name=clean_name(name),
                kind=kind,
                storage_key=storage_key,
                mime_type=mime_type,
                size_bytes=len(data),
                created_at=_now(),
            )
            path = self._file_path(record)
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary_path = path.with_name(f".{file_id}.upload")
            try:
                temporary_path.write_bytes(data)
                os.replace(temporary_path, path)
                with self._factory.begin() as session:
                    owner = session.get(QuerySessionRow, session_id)
                    if owner is None:
                        raise KeyError(session_id)
                    if kind == "master":
                        count = session.scalar(
                            select(func.count(QuerySessionFileRow.seq)).where(
                                QuerySessionFileRow.query_session_id == session_id,
                                QuerySessionFileRow.kind == "master",
                            )
                        ) or 0
                        if count >= MAX_MASTER_SHOTS:
                            raise ValueError("Maximum of 10 master shots per session.")
                    if kind in {"sheet", "master_sheet"}:
                        session.execute(
                            delete(QuerySessionFileRow).where(
                                QuerySessionFileRow.query_session_id == session_id,
                                QuerySessionFileRow.kind == kind,
                            )
                        )
                    session.add(
                        QuerySessionFileRow(
                            id=record.id,
                            query_session_id=session_id,
                            name=record.name,
                            kind=record.kind,
                            storage_key=record.storage_key,
                            mime_type=record.mime_type,
                            size_bytes=record.size_bytes,
                            created_at=_iso(record.created_at),
                        )
                    )
                    owner.updated_at = _iso(_now())
            except Exception:
                temporary_path.unlink(missing_ok=True)
                path.unlink(missing_ok=True)
                raise
            if previous is not None:
                self._file_path(previous).unlink(missing_ok=True)
            return record

    def file(self, session_id: str, file_id: str) -> QuerySessionFileRecord | None:
        with self._factory() as session:
            row = session.scalar(
                select(QuerySessionFileRow).where(
                    QuerySessionFileRow.query_session_id == session_id,
                    QuerySessionFileRow.id == file_id,
                )
            )
            return _file_record(row) if row is not None else None

    def file_path(self, record: QuerySessionFileRecord) -> Path:
        return self._file_path(record)

    def clear_production_plan(self, session_id: str) -> None:
        with self._lock, self._factory.begin() as session:
            session.execute(
                delete(QueryPlanProblemRow).where(
                    QueryPlanProblemRow.session_id == session_id,
                    QueryPlanProblemRow.sheet == "production",
                )
            )
            session.execute(
                delete(QueryPlanShotRow).where(QueryPlanShotRow.session_id == session_id)
            )

    def remove_file(self, session_id: str, file_id: str) -> bool:
        with self._lock:
            record = self.file(session_id, file_id)
            if record is None:
                return False
            path = self._file_path(record)
            quarantine = path.with_name(f".{record.id}.delete-{uuid.uuid4().hex}")
            moved = False
            if path.exists():
                os.replace(path, quarantine)
                moved = True
            try:
                with self._factory.begin() as session:
                    active_results = session.execute(
                        select(QueryRunResultRow, QueryRunRow)
                        .join(QueryRunRow, QueryRunRow.id == QueryRunResultRow.run_id)
                        .where(
                            QueryRunRow.session_id == session_id,
                            QueryRunRow.status.in_(("queued", "running")),
                            QueryRunResultRow.file_id == file_id,
                        )
                    ).all()
                    for result_row, run_row in active_results:
                        run_row.total = max(0, run_row.total - 1)
                        if result_row.status != "waiting":
                            run_row.done = max(0, run_row.done - 1)
                        session.delete(result_row)
                    result = session.execute(
                        delete(QuerySessionFileRow).where(
                            QuerySessionFileRow.query_session_id == session_id,
                            QuerySessionFileRow.id == file_id,
                        )
                    )
                    if not result.rowcount:
                        if moved:
                            os.replace(quarantine, path)
                        return False
                    if record.kind == "master_sheet":
                        session.execute(
                            delete(QueryPlanProblemRow).where(
                                QueryPlanProblemRow.session_id == session_id,
                                QueryPlanProblemRow.sheet == "master",
                            )
                        )
                        session.execute(
                            delete(QueryPlanSceneRow).where(QueryPlanSceneRow.session_id == session_id)
                        )
                    elif record.kind == "sheet":
                        session.execute(
                            delete(QueryPlanProblemRow).where(
                                QueryPlanProblemRow.session_id == session_id,
                                QueryPlanProblemRow.sheet == "production",
                            )
                        )
                        session.execute(
                            delete(QueryPlanShotRow).where(QueryPlanShotRow.session_id == session_id)
                        )
                    elif record.kind == "master":
                        linked_scenes = session.scalars(
                            select(QueryPlanSceneRow).where(
                                QueryPlanSceneRow.session_id == session_id,
                                QueryPlanSceneRow.master_id == file_id,
                            )
                        ).all()
                        for srow in linked_scenes:
                            srow.master_id = None
                    elif record.kind == "shot":
                        linked_shots = session.scalars(
                            select(QueryPlanShotRow).where(
                                QueryPlanShotRow.session_id == session_id,
                                QueryPlanShotRow.file_id == file_id,
                            )
                        ).all()
                        for shrow in linked_shots:
                            shrow.file_id = None
                    owner = session.get(QuerySessionRow, session_id)
                    if owner is not None:
                        owner.updated_at = _iso(_now())
            except Exception:
                if moved and quarantine.exists():
                    os.replace(quarantine, path)
                raise
            if moved:
                quarantine.unlink(missing_ok=True)
            return True

    def delete(self, session_id: str) -> bool:
        with self._lock:
            if self.get(session_id) is None:
                return False
            session_dir = self.root / session_id
            quarantine = self.root / f".delete-{session_id}-{uuid.uuid4().hex}"
            moved = False
            if session_dir.exists():
                os.replace(session_dir, quarantine)
                moved = True
            try:
                with self._factory.begin() as session:
                    result = session.execute(
                        delete(QuerySessionRow).where(QuerySessionRow.id == session_id)
                    )
                    if not result.rowcount:
                        if moved:
                            os.replace(quarantine, session_dir)
                        return False
            except Exception:
                if moved and quarantine.exists():
                    os.replace(quarantine, session_dir)
                raise
            if moved:
                shutil.rmtree(quarantine)
            return True


def file_url(session_id: str, file_id: str) -> str:
    return f"/api/query-sessions/{session_id}/files/{file_id}"
