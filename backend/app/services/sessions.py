import shutil
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from app.schemas.chat_schema import AssetRole, ChatMessage, ImageAsset

EXTENSIONS = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class SessionState:
    id: str
    created_at: datetime
    original_prompt: str = ""
    assets: list[ImageAsset] = field(default_factory=list)
    messages: list[ChatMessage] = field(default_factory=list)


class SessionStore:
    """In-memory session metadata with temporary on-disk image storage."""

    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self._sessions: dict[str, SessionState] = {}

    def create(self) -> SessionState:
        session_id = uuid.uuid4().hex[:12]
        (self.root / session_id).mkdir(parents=True, exist_ok=True)
        state = SessionState(id=session_id, created_at=_now())
        self._sessions[session_id] = state
        return state

    def get(self, session_id: str) -> SessionState | None:
        return self._sessions.get(session_id)

    def delete(self, session_id: str) -> bool:
        if self._sessions.pop(session_id, None) is None:
            return False
        shutil.rmtree(self.root / session_id, ignore_errors=True)
        return True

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
        state.assets.append(asset)
        return asset

    def remove_asset(self, state: SessionState, asset_id: str) -> bool:
        for asset in state.assets:
            if asset.id == asset_id:
                self.asset_path(state, asset).unlink(missing_ok=True)
                state.assets.remove(asset)
                return True
        return False

    def asset(self, state: SessionState, asset_id: str) -> ImageAsset | None:
        return next((a for a in state.assets if a.id == asset_id), None)

    def append_message(self, state: SessionState, *, role: str, text: str, **extra) -> ChatMessage:
        message = ChatMessage(
            id=uuid.uuid4().hex[:12],
            role=role,
            text=text,
            created_at=_now(),
            **extra,
        )
        state.messages.append(message)
        return message
