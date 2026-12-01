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
from app.models import AssetRow, MessageRow, SessionRow
from app.schemas.chat_schema import AssetRole, ChatMessage, ImageAsset
from app.schemas.qa_schema import QAReport
from app.services import database

EXTENSIONS = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
TITLE_LIMIT = 64


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.isoformat()


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value)


def derive_title(*candidates: str | None, fallback: str = "Untitled Session") -> str:
    for raw in candidates:
        if not raw:
            continue
        text = " ".join(raw.split())
        if text:
            if len(text) <= TITLE_LIMIT:
                return text
            return text[: TITLE_LIMIT - 1].rstrip() + "…"
    return fallback


@dataclass
class SessionState:
    id: str
    created_at: datetime
    updated_at: datetime
    original_prompt: str = ""
    assets: list[ImageAsset] = field(default_factory=list)
    messages: list[ChatMessage] = field(default_factory=list)


@dataclass
class SessionListing:
    id: str
    created_at: datetime
    updated_at: datetime
    title: str
    original_prompt: str
    asset_count: int
    message_count: int
    report_count: int
    latest_message: str | None


def _asset_schema(row: AssetRow) -> ImageAsset:
    return ImageAsset(
        id=row.id,
        role=row.role,
        filename=row.filename,
        mime_type=row.mime_type,
        size_bytes=row.size_bytes,
        created_at=_parse(row.created_at),
    )


def _message_schema(row: MessageRow) -> ChatMessage:
    return ChatMessage(
        id=row.id,
        role=row.role,
        text=row.text,
        created_at=_parse(row.created_at),
        asset_ids=json.loads(row.asset_ids or "[]"),
        report=QAReport.model_validate_json(row.report) if row.report else None,
        corrected_prompt=row.corrected_prompt,
    )


class SessionStore:
    """SQLAlchemy-backed session metadata with on-disk image storage."""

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
        self._ensure_dirs()

    def _ensure_dirs(self) -> None:
        with self._factory() as session:
            ids = session.scalars(select(SessionRow.id)).all()
        for session_id in ids:
            (self.root / session_id).mkdir(parents=True, exist_ok=True)

    def close(self) -> None:
        database.get_engine(self._url).dispose()

    def _touch(self, session, session_id: str, moment: datetime) -> None:
        row = session.get(SessionRow, session_id)
        if row is not None:
            row.updated_at = _iso(moment)

    def create(self) -> SessionState:
        session_id = uuid.uuid4().hex[:12]
        created = _now()
        with self._lock, self._factory.begin() as session:
            session.add(
                SessionRow(
                    id=session_id,
                    created_at=_iso(created),
                    updated_at=_iso(created),
                    original_prompt="",
                )
            )
        (self.root / session_id).mkdir(parents=True, exist_ok=True)
        return SessionState(id=session_id, created_at=created, updated_at=created)

    def get(self, session_id: str) -> SessionState | None:
        with self._factory() as session:
            row = session.get(SessionRow, session_id)
            if row is None:
                return None
            asset_rows = session.scalars(
                select(AssetRow)
                .where(AssetRow.session_id == session_id)
                .order_by(AssetRow.seq)
            ).all()
            message_rows = session.scalars(
                select(MessageRow)
                .where(MessageRow.session_id == session_id)
                .order_by(MessageRow.seq)
            ).all()
            return SessionState(
                id=row.id,
                created_at=_parse(row.created_at),
                updated_at=_parse(row.updated_at),
                original_prompt=row.original_prompt,
                assets=[_asset_schema(item) for item in asset_rows],
                messages=[_message_schema(item) for item in message_rows],
            )

    def list_summaries(self, limit: int, offset: int) -> tuple[list[SessionListing], int]:
        asset_count = (
            select(func.count(AssetRow.seq))
            .where(AssetRow.session_id == SessionRow.id)
            .scalar_subquery()
        )
        message_count = (
            select(func.count(MessageRow.seq))
            .where(MessageRow.session_id == SessionRow.id)
            .scalar_subquery()
        )
        report_count = (
            select(func.count(MessageRow.seq))
            .where(
                MessageRow.session_id == SessionRow.id,
                MessageRow.report.is_not(None),
            )
            .scalar_subquery()
        )
        latest_message = (
            select(MessageRow.text)
            .where(MessageRow.session_id == SessionRow.id)
            .order_by(MessageRow.seq.desc())
            .limit(1)
            .scalar_subquery()
        )
        first_user_message = (
            select(MessageRow.text)
            .where(
                MessageRow.session_id == SessionRow.id,
                MessageRow.role == "user",
            )
            .order_by(MessageRow.seq.asc())
            .limit(1)
            .scalar_subquery()
        )

        statement = (
            select(
                SessionRow,
                asset_count.label("asset_count"),
                message_count.label("message_count"),
                report_count.label("report_count"),
                latest_message.label("latest_message"),
                first_user_message.label("first_user_message"),
            )
            .order_by(SessionRow.updated_at.desc())
            .limit(limit)
            .offset(offset)
        )
        with self._factory() as session:
            rows = session.execute(statement).all()
            total = session.scalar(select(func.count(SessionRow.id))) or 0

        listings = [
            SessionListing(
                id=row.SessionRow.id,
                created_at=_parse(row.SessionRow.created_at),
                updated_at=_parse(row.SessionRow.updated_at),
                title=derive_title(row.first_user_message, row.SessionRow.original_prompt),
                original_prompt=row.SessionRow.original_prompt,
                asset_count=row.asset_count,
                message_count=row.message_count,
                report_count=row.report_count,
                latest_message=row.latest_message,
            )
            for row in rows
        ]
        return listings, total

    def delete(self, session_id: str) -> bool:
        with self._lock, self._factory.begin() as session:
            result = session.execute(
                delete(SessionRow).where(SessionRow.id == session_id)
            )
            removed = result.rowcount or 0
        if removed == 0:
            return False
        shutil.rmtree(self.root / session_id, ignore_errors=True)
        return True

    def set_prompt(self, state: SessionState, text: str) -> SessionState:
        moment = _now()
        with self._lock, self._factory.begin() as session:
            row = session.get(SessionRow, state.id)
            if row is None:
                raise KeyError(state.id)
            row.original_prompt = text
            row.updated_at = _iso(moment)
        state.original_prompt = text
        state.updated_at = moment
        return state

    def session_dir(self, state: SessionState) -> Path:
        return self.root / state.id

    def asset_path(self, state: SessionState, asset: ImageAsset) -> Path:
        return self.session_dir(state) / f"{asset.id}{EXTENSIONS[asset.mime_type]}"

    def read_asset(self, state: SessionState, asset: ImageAsset) -> bytes:
        return self.asset_path(state, asset).read_bytes()

    def add_asset(
        self,
        state: SessionState,
        *,
        role: AssetRole,
        filename: str,
        mime_type: str,
        data: bytes,
        replaces: str | None = None,
    ) -> ImageAsset:
        if replaces:
            self.remove_asset(state, replaces)
        asset = ImageAsset(
            id=uuid.uuid4().hex[:12],
            role=role,
            filename=filename or f"image{EXTENSIONS[mime_type]}",
            mime_type=mime_type,
            size_bytes=len(data),
            created_at=_now(),
        )
        self.asset_path(state, asset).write_bytes(data)
        moment = _now()
        try:
            with self._lock, self._factory.begin() as session:
                session.add(
                    AssetRow(
                        id=asset.id,
                        session_id=state.id,
                        role=asset.role,
                        filename=asset.filename,
                        mime_type=asset.mime_type,
                        size_bytes=asset.size_bytes,
                        created_at=_iso(asset.created_at),
                    )
                )
                self._touch(session, state.id, moment)
        except SQLAlchemyError:
            self.asset_path(state, asset).unlink(missing_ok=True)
            raise
        state.assets.append(asset)
        state.updated_at = moment
        return asset

    def remove_asset(self, state: SessionState, asset_id: str) -> bool:
        asset = self.asset(state, asset_id)
        if asset is None:
            return False
        moment = _now()
        with self._lock, self._factory.begin() as session:
            result = session.execute(
                delete(AssetRow).where(
                    AssetRow.id == asset_id, AssetRow.session_id == state.id
                )
            )
            if not result.rowcount:
                return False
            self._touch(session, state.id, moment)
        self.asset_path(state, asset).unlink(missing_ok=True)
        state.assets.remove(asset)
        state.updated_at = moment
        return True

    def asset(self, state: SessionState, asset_id: str) -> ImageAsset | None:
        return next((a for a in state.assets if a.id == asset_id), None)

    def append_message(self, state: SessionState, *, role: str, text: str, **extra) -> ChatMessage:
        moment = _now()
        message = ChatMessage(id=uuid.uuid4().hex[:12], role=role, text=text, created_at=moment, **extra)
        report = message.report.model_dump_json() if message.report else None
        with self._lock, self._factory.begin() as session:
            session.add(
                MessageRow(
                    id=message.id,
                    session_id=state.id,
                    role=message.role,
                    text=message.text,
                    created_at=_iso(moment),
                    asset_ids=json.dumps(message.asset_ids),
                    report=report,
                    corrected_prompt=message.corrected_prompt,
                )
            )
            self._touch(session, state.id, moment)
        state.messages.append(message)
        state.updated_at = moment
        return message
