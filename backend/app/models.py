from __future__ import annotations

from sqlalchemy import ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.services.database import Base


class SessionRow(Base):
    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False)
    original_prompt: Mapped[str] = mapped_column(Text, nullable=False, default="")

    assets: Mapped[list[AssetRow]] = relationship(
        back_populates="session",
        passive_deletes=True,
        order_by="AssetRow.seq",
        cascade="all, delete-orphan",
    )
    messages: Mapped[list[MessageRow]] = relationship(
        back_populates="session",
        passive_deletes=True,
        order_by="MessageRow.seq",
        cascade="all, delete-orphan",
    )


class AssetRow(Base):
    __tablename__ = "assets"
    __table_args__ = (Index("idx_assets_session", "session_id", "seq"),)

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    session_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    filename: Mapped[str] = mapped_column(Text, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)

    session: Mapped[SessionRow] = relationship(back_populates="assets", passive_deletes=True)


class MessageRow(Base):
    __tablename__ = "messages"
    __table_args__ = (Index("idx_messages_session", "session_id", "seq"),)

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    session_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    asset_ids: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    report: Mapped[str | None] = mapped_column(Text, nullable=True)
    corrected_prompt: Mapped[str | None] = mapped_column(Text, nullable=True)

    session: Mapped[SessionRow] = relationship(back_populates="messages", passive_deletes=True)


class ProjectRow(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False)

    files: Mapped[list[ProjectFileRow]] = relationship(
        back_populates="project",
        passive_deletes=True,
        order_by="ProjectFileRow.seq",
        cascade="all, delete-orphan",
    )
    messages: Mapped[list[ProjectMessageRow]] = relationship(
        back_populates="project",
        passive_deletes=True,
        order_by="ProjectMessageRow.seq",
        cascade="all, delete-orphan",
    )


class ProjectFileRow(Base):
    __tablename__ = "project_files"
    __table_args__ = (Index("idx_project_files_project", "project_id", "seq"),)

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    project_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    category: Mapped[str] = mapped_column(String(48), nullable=False)
    original_filename: Mapped[str] = mapped_column(Text, nullable=False)
    storage_key: Mapped[str] = mapped_column(Text, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    uploaded_at: Mapped[str] = mapped_column(String(40), nullable=False)
    processing_status: Mapped[str] = mapped_column(String(16), nullable=False)
    extracted_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    extracted_meta: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)

    project: Mapped[ProjectRow] = relationship(back_populates="files", passive_deletes=True)


class ProjectMessageRow(Base):
    __tablename__ = "project_messages"
    __table_args__ = (Index("idx_project_messages_project", "project_id", "seq"),)

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    project_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)

    project: Mapped[ProjectRow] = relationship(back_populates="messages", passive_deletes=True)
