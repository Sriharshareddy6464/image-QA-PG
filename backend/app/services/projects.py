import json
import os
import shutil
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import delete, func, select
from sqlalchemy.exc import SQLAlchemyError

from app.config import DATABASE_URL
from app.models import ProjectFileRow, ProjectMessageRow, ProjectRow
from app.services import database

TITLE_LIMIT = 64


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.isoformat()


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value)


def derive_project_title(*candidates: str | None) -> str:
    for raw in candidates:
        if not raw:
            continue
        text = " ".join(raw.split())
        if text:
            return text if len(text) <= TITLE_LIMIT else text[: TITLE_LIMIT - 1].rstrip() + "…"
    return "Untitled Project"


@dataclass
class ProjectFileRecord:
    id: str
    category: str
    original_filename: str
    storage_key: str
    mime_type: str
    size_bytes: int
    uploaded_at: datetime
    processing_status: str
    extracted_text: str | None
    extracted_meta: str | None
    error: str | None


@dataclass
class ProjectMessageRecord:
    id: str
    role: str
    text: str
    created_at: datetime


@dataclass
class ProjectState:
    id: str
    created_at: datetime
    updated_at: datetime
    files: list[ProjectFileRecord] = field(default_factory=list)
    messages: list[ProjectMessageRecord] = field(default_factory=list)

    def title(self) -> str:
        first_user = next((m.text for m in self.messages if m.role == "user"), None)
        return derive_project_title(first_user)


@dataclass
class ProjectListing:
    id: str
    created_at: datetime
    updated_at: datetime
    title: str
    file_count: int
    ready_file_count: int
    message_count: int
    latest_message: str | None


def _file_record(row: ProjectFileRow) -> ProjectFileRecord:
    return ProjectFileRecord(
        id=row.id,
        category=row.category,
        original_filename=row.original_filename,
        storage_key=row.storage_key,
        mime_type=row.mime_type,
        size_bytes=row.size_bytes,
        uploaded_at=_parse(row.uploaded_at),
        processing_status=row.processing_status,
        extracted_text=row.extracted_text,
        extracted_meta=row.extracted_meta,
        error=row.error,
    )


def _message_record(row: ProjectMessageRow) -> ProjectMessageRecord:
    return ProjectMessageRecord(
        id=row.id,
        role=row.role,
        text=row.text,
        created_at=_parse(row.created_at),
    )


class ProjectStore:
    """SQLAlchemy-backed project sessions with production-file storage."""

    def __init__(self, root: Path, db_path: Path | None = None):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self.db_path = Path(db_path) if db_path else root.parent / "imgqa.db"
        if db_path:
            self._url = database.sqlite_url(self.db_path)
        elif os.getenv("DATABASE_URL", "").strip():
            self._url = DATABASE_URL
        else:
            self._url = database.sqlite_url(self.db_path)
        self._factory = database.make_session_factory(self._url)
        self._lock = threading.Lock()

    def close(self) -> None:
        database.get_engine(self._url).dispose()

    def _touch(self, session, project_id: str, moment: datetime) -> None:
        row = session.get(ProjectRow, project_id)
        if row is not None:
            row.updated_at = _iso(moment)

    def create(self) -> ProjectState:
        project_id = uuid.uuid4().hex[:12]
        created = _now()
        with self._lock, self._factory.begin() as session:
            session.add(
                ProjectRow(
                    id=project_id,
                    created_at=_iso(created),
                    updated_at=_iso(created),
                )
            )
        (self.root / project_id).mkdir(parents=True, exist_ok=True)
        return ProjectState(id=project_id, created_at=created, updated_at=created)

    def get(self, project_id: str) -> ProjectState | None:
        with self._factory() as session:
            row = session.get(ProjectRow, project_id)
            if row is None:
                return None
            file_rows = session.scalars(
                select(ProjectFileRow)
                .where(ProjectFileRow.project_id == project_id)
                .order_by(ProjectFileRow.seq)
            ).all()
            message_rows = session.scalars(
                select(ProjectMessageRow)
                .where(ProjectMessageRow.project_id == project_id)
                .order_by(ProjectMessageRow.seq)
            ).all()
            return ProjectState(
                id=row.id,
                created_at=_parse(row.created_at),
                updated_at=_parse(row.updated_at),
                files=[_file_record(item) for item in file_rows],
                messages=[_message_record(item) for item in message_rows],
            )

    def list_summaries(self, limit: int, offset: int) -> tuple[list[ProjectListing], int]:
        file_count = (
            select(func.count(ProjectFileRow.seq))
            .where(ProjectFileRow.project_id == ProjectRow.id)
            .scalar_subquery()
        )
        ready_file_count = (
            select(func.count(ProjectFileRow.seq))
            .where(
                ProjectFileRow.project_id == ProjectRow.id,
                ProjectFileRow.processing_status == "ready",
            )
            .scalar_subquery()
        )
        message_count = (
            select(func.count(ProjectMessageRow.seq))
            .where(ProjectMessageRow.project_id == ProjectRow.id)
            .scalar_subquery()
        )
        latest_message = (
            select(ProjectMessageRow.text)
            .where(ProjectMessageRow.project_id == ProjectRow.id)
            .order_by(ProjectMessageRow.seq.desc())
            .limit(1)
            .scalar_subquery()
        )
        first_user_message = (
            select(ProjectMessageRow.text)
            .where(
                ProjectMessageRow.project_id == ProjectRow.id,
                ProjectMessageRow.role == "user",
            )
            .order_by(ProjectMessageRow.seq.asc())
            .limit(1)
            .scalar_subquery()
        )
        statement = (
            select(
                ProjectRow,
                file_count.label("file_count"),
                ready_file_count.label("ready_file_count"),
                message_count.label("message_count"),
                latest_message.label("latest_message"),
                first_user_message.label("first_user_message"),
            )
            .order_by(ProjectRow.updated_at.desc())
            .limit(limit)
            .offset(offset)
        )
        with self._factory() as session:
            rows = session.execute(statement).all()
            total = session.scalar(select(func.count(ProjectRow.id))) or 0

        listings = [
            ProjectListing(
                id=row.ProjectRow.id,
                created_at=_parse(row.ProjectRow.created_at),
                updated_at=_parse(row.ProjectRow.updated_at),
                title=derive_project_title(row.first_user_message),
                file_count=row.file_count,
                ready_file_count=row.ready_file_count,
                message_count=row.message_count,
                latest_message=row.latest_message,
            )
            for row in rows
        ]
        return listings, total

    def delete(self, project_id: str) -> bool:
        with self._lock, self._factory.begin() as session:
            result = session.execute(delete(ProjectRow).where(ProjectRow.id == project_id))
            removed = result.rowcount or 0
        if removed == 0:
            return False
        shutil.rmtree(self.root / project_id, ignore_errors=True)
        return True

    def file_path(self, record: ProjectFileRecord) -> Path:
        return self.root / record.storage_key

    def file(self, state: ProjectState, file_id: str) -> ProjectFileRecord | None:
        return next((item for item in state.files if item.id == file_id), None)

    def add_file(
        self,
        state: ProjectState,
        *,
        category: str,
        original_filename: str,
        ext: str,
        mime_type: str,
        data: bytes,
        processing_status: str,
        extracted_text: str | None,
        extracted_meta: dict | None,
        error: str | None,
        replaces: str | None = None,
    ) -> ProjectFileRecord:
        previous = self.file(state, replaces) if replaces else None
        if replaces and previous is None:
            raise KeyError(replaces)
        if previous is not None and previous.category != category:
            raise ValueError("replaces: file belongs to a different category.")

        file_id = uuid.uuid4().hex[:12]
        storage_key = f"{state.id}/{file_id}{ext}"
        record = ProjectFileRecord(
            id=file_id,
            category=category,
            original_filename=original_filename,
            storage_key=storage_key,
            mime_type=mime_type,
            size_bytes=len(data),
            uploaded_at=_now(),
            processing_status=processing_status,
            extracted_text=extracted_text,
            extracted_meta=json.dumps(extracted_meta) if extracted_meta else None,
            error=error,
        )
        path = self.root / storage_key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

        moment = _now()
        try:
            with self._lock, self._factory.begin() as session:
                if previous is not None:
                    session.execute(
                        delete(ProjectFileRow).where(
                            ProjectFileRow.id == previous.id,
                            ProjectFileRow.project_id == state.id,
                        )
                    )
                session.add(
                    ProjectFileRow(
                        id=record.id,
                        project_id=state.id,
                        category=record.category,
                        original_filename=record.original_filename,
                        storage_key=record.storage_key,
                        mime_type=record.mime_type,
                        size_bytes=record.size_bytes,
                        uploaded_at=_iso(record.uploaded_at),
                        processing_status=record.processing_status,
                        extracted_text=record.extracted_text,
                        extracted_meta=record.extracted_meta,
                        error=record.error,
                    )
                )
                self._touch(session, state.id, moment)
        except SQLAlchemyError:
            path.unlink(missing_ok=True)
            raise

        if previous is not None:
            self.file_path(previous).unlink(missing_ok=True)
            state.files.remove(previous)
        state.files.append(record)
        state.updated_at = moment
        return record

    def remove_file(self, state: ProjectState, file_id: str) -> bool:
        record = self.file(state, file_id)
        if record is None:
            return False
        moment = _now()
        with self._lock, self._factory.begin() as session:
            result = session.execute(
                delete(ProjectFileRow).where(
                    ProjectFileRow.id == file_id,
                    ProjectFileRow.project_id == state.id,
                )
            )
            if not result.rowcount:
                return False
            self._touch(session, state.id, moment)
        self.file_path(record).unlink(missing_ok=True)
        state.files.remove(record)
        state.updated_at = moment
        return True

    def append_message(self, state: ProjectState, *, role: str, text: str) -> ProjectMessageRecord:
        moment = _now()
        record = ProjectMessageRecord(
            id=uuid.uuid4().hex[:12], role=role, text=text, created_at=moment
        )
        with self._lock, self._factory.begin() as session:
            session.add(
                ProjectMessageRow(
                    id=record.id,
                    project_id=state.id,
                    role=record.role,
                    text=record.text,
                    created_at=_iso(record.created_at),
                )
            )
            self._touch(session, state.id, moment)
        state.messages.append(record)
        state.updated_at = moment
        return record
