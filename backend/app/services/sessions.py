import json
import shutil
import sqlite3
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from app.schemas.chat_schema import AssetRole, ChatMessage, ImageAsset
from app.schemas.qa_schema import QAReport
from app.services import db

EXTENSIONS = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
TITLE_LIMIT = 64


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.isoformat()


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value)


def derive_title(*candidates: str | None) -> str:
    for raw in candidates:
        if not raw:
            continue
        text = " ".join(raw.split())
        if text:
            if len(text) <= TITLE_LIMIT:
                return text
            return text[: TITLE_LIMIT - 1].rstrip() + "…"
    return "Untitled Session"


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


class SessionStore:
    """SQLite-backed session metadata with on-disk image storage."""

    def __init__(self, root: Path, db_path: Path | None = None):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self.db_path = Path(db_path) if db_path else root.parent / "imgqa.db"
        self._conn = db.connect(self.db_path)
        db.migrate(self._conn)
        self._lock = threading.Lock()
        self._ensure_dirs()

    def _ensure_dirs(self) -> None:
        rows = self._conn.execute("SELECT id FROM sessions").fetchall()
        for row in rows:
            (self.root / row["id"]).mkdir(parents=True, exist_ok=True)

    def close(self) -> None:
        self._conn.close()

    def _touch(self, session_id: str, moment: datetime) -> None:
        self._conn.execute(
            "UPDATE sessions SET updated_at = ? WHERE id = ?",
            (_iso(moment), session_id),
        )

    def create(self) -> SessionState:
        session_id = uuid.uuid4().hex[:12]
        created = _now()
        with self._lock:
            self._conn.execute(
                "INSERT INTO sessions (id, created_at, updated_at, original_prompt) "
                "VALUES (?, ?, ?, '')",
                (session_id, _iso(created), _iso(created)),
            )
            self._conn.commit()
        (self.root / session_id).mkdir(parents=True, exist_ok=True)
        return SessionState(id=session_id, created_at=created, updated_at=created)

    def get(self, session_id: str) -> SessionState | None:
        row = self._conn.execute(
            "SELECT * FROM sessions WHERE id = ?", (session_id,)
        ).fetchone()
        if row is None:
            return None

        asset_rows = self._conn.execute(
            "SELECT * FROM assets WHERE session_id = ? ORDER BY seq", (session_id,)
        ).fetchall()
        message_rows = self._conn.execute(
            "SELECT * FROM messages WHERE session_id = ? ORDER BY seq", (session_id,)
        ).fetchall()

        assets = [
            ImageAsset(
                id=item["id"],
                role=item["role"],
                filename=item["filename"],
                mime_type=item["mime_type"],
                size_bytes=item["size_bytes"],
                created_at=_parse(item["created_at"]),
            )
            for item in asset_rows
        ]
        messages = [
            ChatMessage(
                id=item["id"],
                role=item["role"],
                text=item["text"],
                created_at=_parse(item["created_at"]),
                asset_ids=json.loads(item["asset_ids"] or "[]"),
                report=QAReport.model_validate_json(item["report"]) if item["report"] else None,
                corrected_prompt=item["corrected_prompt"],
            )
            for item in message_rows
        ]
        return SessionState(
            id=row["id"],
            created_at=_parse(row["created_at"]),
            updated_at=_parse(row["updated_at"]),
            original_prompt=row["original_prompt"],
            assets=assets,
            messages=messages,
        )

    def list_summaries(self, limit: int, offset: int) -> tuple[list[SessionListing], int]:
        total = self._conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
        rows = self._conn.execute(
            """
            SELECT
                s.id, s.created_at, s.updated_at, s.original_prompt,
                (SELECT COUNT(*) FROM assets a WHERE a.session_id = s.id) AS asset_count,
                (SELECT COUNT(*) FROM messages m WHERE m.session_id = s.id) AS message_count,
                (SELECT COUNT(*) FROM messages m WHERE m.session_id = s.id AND m.report IS NOT NULL) AS report_count,
                (SELECT m.text FROM messages m WHERE m.session_id = s.id ORDER BY m.seq DESC LIMIT 1) AS latest_message,
                (SELECT m.text FROM messages m WHERE m.session_id = s.id AND m.role = 'user' ORDER BY m.seq ASC LIMIT 1) AS first_user_message
            FROM sessions s
            ORDER BY s.updated_at DESC
            LIMIT ? OFFSET ?
            """,
            (limit, offset),
        ).fetchall()
        listings = [
            SessionListing(
                id=row["id"],
                created_at=_parse(row["created_at"]),
                updated_at=_parse(row["updated_at"]),
                title=derive_title(row["first_user_message"], row["original_prompt"]),
                original_prompt=row["original_prompt"],
                asset_count=row["asset_count"],
                message_count=row["message_count"],
                report_count=row["report_count"],
                latest_message=row["latest_message"],
            )
            for row in rows
        ]
        return listings, total

    def delete(self, session_id: str) -> bool:
        with self._lock:
            cursor = self._conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
            self._conn.commit()
        if cursor.rowcount == 0:
            return False
        shutil.rmtree(self.root / session_id, ignore_errors=True)
        return True

    def set_prompt(self, state: SessionState, text: str) -> SessionState:
        moment = _now()
        with self._lock:
            self._conn.execute(
                "UPDATE sessions SET original_prompt = ?, updated_at = ? WHERE id = ?",
                (text, _iso(moment), state.id),
            )
            self._conn.commit()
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
            with self._lock:
                self._conn.execute(
                    "INSERT INTO assets (id, session_id, role, filename, mime_type, "
                    "size_bytes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        asset.id,
                        state.id,
                        asset.role,
                        asset.filename,
                        asset.mime_type,
                        asset.size_bytes,
                        _iso(asset.created_at),
                    ),
                )
                self._touch(state.id, moment)
                self._conn.commit()
        except sqlite3.Error:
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
        with self._lock:
            self._conn.execute(
                "DELETE FROM assets WHERE id = ? AND session_id = ?",
                (asset_id, state.id),
            )
            self._touch(state.id, moment)
            self._conn.commit()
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
        with self._lock:
            self._conn.execute(
                "INSERT INTO messages (id, session_id, role, text, created_at, asset_ids, "
                "report, corrected_prompt) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    message.id,
                    state.id,
                    message.role,
                    message.text,
                    _iso(moment),
                    json.dumps(message.asset_ids),
                    report,
                    message.corrected_prompt,
                ),
            )
            self._touch(state.id, moment)
            self._conn.commit()
        state.messages.append(message)
        state.updated_at = moment
        return message
