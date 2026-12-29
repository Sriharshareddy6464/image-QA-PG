from __future__ import annotations

from sqlalchemy import Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint, text as sa_text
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


class QuerySessionRow(Base):
    __tablename__ = "query_sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False)

    files: Mapped[list[QuerySessionFileRow]] = relationship(
        back_populates="query_session",
        passive_deletes=True,
        order_by="QuerySessionFileRow.seq",
        cascade="all, delete-orphan",
    )


class QuerySessionFileRow(Base):
    __tablename__ = "query_session_files"
    __table_args__ = (
        Index("idx_query_session_files_session_kind", "query_session_id", "kind", "seq"),
    )

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    query_session_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("query_sessions.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)

    query_session: Mapped[QuerySessionRow] = relationship(
        back_populates="files", passive_deletes=True
    )


class QueryRunRow(Base):
    __tablename__ = "query_runs"
    __table_args__ = (
        Index(
            "uq_query_runs_active_session",
            "session_id",
            unique=True,
            sqlite_where=sa_text("status IN ('queued', 'running')"),
            postgresql_where=sa_text("status IN ('queued', 'running')"),
        ),
        Index("idx_query_runs_session_created", "session_id", "created_at"),
    )

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    session_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("query_sessions.id", ondelete="CASCADE"), nullable=False
    )
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    total: Mapped[int] = mapped_column(Integer, nullable=False)
    done: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    finished_at: Mapped[str | None] = mapped_column(String(40), nullable=True)

    results: Mapped[list[QueryRunResultRow]] = relationship(
        back_populates="run",
        passive_deletes=True,
        order_by="QueryRunResultRow.seq",
        cascade="all, delete-orphan",
    )


class QueryRunResultRow(Base):
    __tablename__ = "query_run_results"
    __table_args__ = (Index("idx_query_run_results_run", "run_id", "seq"),)

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("query_runs.id", ondelete="CASCADE"), nullable=False
    )
    file_id: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="waiting")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    detections_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    master_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    sort_status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    sort_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    auto_master_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    auto_sort_status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    user_master_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    sheet_master_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    master_source: Mapped[str | None] = mapped_column(String(16), nullable=True)
    expected_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    people_found: Mapped[int | None] = mapped_column(Integer, nullable=True)
    verdict: Mapped[str | None] = mapped_column(String(16), nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    run: Mapped[QueryRunRow] = relationship(back_populates="results", passive_deletes=True)


class QueryRedoCounterRow(Base):
    __tablename__ = "query_redo_counters"

    session_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("query_sessions.id", ondelete="CASCADE"), primary_key=True
    )
    next_code: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class QueryRedoPromptRow(Base):
    __tablename__ = "query_redo_prompts"
    __table_args__ = (
        UniqueConstraint("session_id", "code", name="uq_query_redo_prompts_session_code"),
        Index("idx_query_redo_prompts_session_seq", "session_id", "seq"),
    )

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    session_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("query_sessions.id", ondelete="CASCADE"), nullable=False
    )
    code: Mapped[str] = mapped_column(String(16), nullable=False)
    mode: Mapped[str] = mapped_column(String(16), nullable=False)
    file_ids_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    master_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    versions_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    next_take: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False)

    takes: Mapped[list[QueryRedoTakeRow]] = relationship(
        back_populates="prompt",
        passive_deletes=True,
        order_by="QueryRedoTakeRow.seq",
        cascade="all, delete-orphan",
    )


class QueryRedoTakeRow(Base):
    __tablename__ = "query_redo_takes"
    __table_args__ = (
        UniqueConstraint("prompt_id", "take", name="uq_query_redo_takes_prompt_take"),
        Index("idx_query_redo_takes_prompt_seq", "prompt_id", "seq"),
    )

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    prompt_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("query_redo_prompts.id", ondelete="CASCADE"), nullable=False
    )
    session_id: Mapped[str] = mapped_column(String(64), nullable=False)
    take: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    storage_key: Mapped[str] = mapped_column(String(192), unique=True, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    check_status: Mapped[str] = mapped_column(String(16), nullable=False, default="none")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    detections_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    master_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    sort_status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    sort_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    verdict: Mapped[str | None] = mapped_column(String(16), nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    prompt: Mapped[QueryRedoPromptRow] = relationship(back_populates="takes", passive_deletes=True)


class QueryPlanSceneRow(Base):
    __tablename__ = "query_plan_scenes"
    __table_args__ = (
        UniqueConstraint("session_id", "scene", name="uq_query_plan_scenes_session_scene"),
        Index("idx_query_plan_scenes_session", "session_id", "scene"),
    )

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("query_sessions.id", ondelete="CASCADE"), nullable=False
    )
    scene: Mapped[int] = mapped_column(Integer, nullable=False)
    prompt: Mapped[str | None] = mapped_column(Text, nullable=True)
    people_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    people_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    master_id: Mapped[str | None] = mapped_column(String(64), nullable=True)


class QueryPlanShotRow(Base):
    __tablename__ = "query_plan_shots"
    __table_args__ = (
        UniqueConstraint("session_id", "number", name="uq_query_plan_shots_session_number"),
        Index("idx_query_plan_shots_session", "session_id", "seq"),
    )

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("query_sessions.id", ondelete="CASCADE"), nullable=False
    )
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    scene: Mapped[int | None] = mapped_column(Integer, nullable=True)
    type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_insert: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reuse_of: Mapped[int | None] = mapped_column(Integer, nullable=True)
    people_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    line: Mapped[str | None] = mapped_column(Text, nullable=True)
    camera_prompt: Mapped[str | None] = mapped_column(Text, nullable=True)
    file_id: Mapped[str | None] = mapped_column(String(64), nullable=True)


class QueryPlanProblemRow(Base):
    __tablename__ = "query_plan_problems"
    __table_args__ = (Index("idx_query_plan_problems_session", "session_id", "seq"),)

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("query_sessions.id", ondelete="CASCADE"), nullable=False
    )
    sheet: Mapped[str] = mapped_column(String(64), nullable=False)
    row: Mapped[int | None] = mapped_column(Integer, nullable=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)


class BatchRow(Base):
    __tablename__ = "batches"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft")
    conflicts_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    assets: Mapped[list[BatchAssetRow]] = relationship(
        back_populates="batch",
        passive_deletes=True,
        order_by="BatchAssetRow.seq",
        cascade="all, delete-orphan",
    )
    scenes: Mapped[list[BatchSceneRow]] = relationship(
        back_populates="batch",
        passive_deletes=True,
        order_by="BatchSceneRow.seq",
        cascade="all, delete-orphan",
    )
    messages: Mapped[list[BatchMessageRow]] = relationship(
        back_populates="batch",
        passive_deletes=True,
        order_by="BatchMessageRow.seq",
        cascade="all, delete-orphan",
    )


class BatchAssetRow(Base):
    __tablename__ = "batch_assets"
    __table_args__ = (
        Index("idx_batch_assets_batch", "batch_id", "seq"),
        Index("idx_batch_assets_status", "batch_id", "processing_status"),
    )

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    batch_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("batches.id", ondelete="CASCADE"), nullable=False
    )
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    kind: Mapped[str] = mapped_column(String(48), nullable=False)
    original_filename: Mapped[str] = mapped_column(Text, nullable=False)
    storage_key: Mapped[str] = mapped_column(Text, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    uploaded_at: Mapped[str] = mapped_column(String(40), nullable=False)
    processing_status: Mapped[str] = mapped_column(String(24), nullable=False, default="uploaded")
    is_active: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    extracted_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    extracted_meta: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)

    batch: Mapped[BatchRow] = relationship(back_populates="assets", passive_deletes=True)


class BatchSceneRow(Base):
    __tablename__ = "batch_scenes"
    __table_args__ = (
        Index("idx_batch_scenes_batch", "batch_id", "scene_index"),
        Index("idx_batch_scenes_key", "batch_id", "scene_key"),
    )

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    batch_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("batches.id", ondelete="CASCADE"), nullable=False
    )
    scene_index: Mapped[int] = mapped_column(Integer, nullable=False)
    scene_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    scene_heading: Mapped[str | None] = mapped_column(Text, nullable=True)
    location: Mapped[str | None] = mapped_column(Text, nullable=True)
    time_of_day: Mapped[str | None] = mapped_column(String(64), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    environment_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    characters_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    source_asset_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_reference: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_kind: Mapped[str | None] = mapped_column(String(32), nullable=True)

    batch: Mapped[BatchRow] = relationship(back_populates="scenes", passive_deletes=True)


class BatchCharacterRow(Base):
    __tablename__ = "batch_characters"
    __table_args__ = (Index("idx_batch_characters_batch", "batch_id", "name"),)

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    batch_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("batches.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    appearance: Mapped[str | None] = mapped_column(Text, nullable=True)
    costume: Mapped[str | None] = mapped_column(Text, nullable=True)
    accessories: Mapped[str | None] = mapped_column(Text, nullable=True)
    continuity_rules: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_asset_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_reference: Mapped[str | None] = mapped_column(Text, nullable=True)


class BatchEnvironmentRow(Base):
    __tablename__ = "batch_environments"
    __table_args__ = (Index("idx_batch_environments_batch", "batch_id", "name"),)

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    batch_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("batches.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    layout: Mapped[str | None] = mapped_column(Text, nullable=True)
    lighting: Mapped[str | None] = mapped_column(Text, nullable=True)
    atmosphere: Mapped[str | None] = mapped_column(Text, nullable=True)
    continuity_rules: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_asset_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_reference: Mapped[str | None] = mapped_column(Text, nullable=True)


class BatchShotRow(Base):
    __tablename__ = "batch_shots"
    __table_args__ = (
        Index("idx_batch_shots_scene", "batch_id", "scene_index", "shot_index"),
    )

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    batch_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("batches.id", ondelete="CASCADE"), nullable=False
    )
    scene_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    scene_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    shot_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    shot_index: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    shot_type: Mapped[str | None] = mapped_column(Text, nullable=True)
    camera_angle: Mapped[str | None] = mapped_column(Text, nullable=True)
    camera_position: Mapped[str | None] = mapped_column(Text, nullable=True)
    camera_movement: Mapped[str | None] = mapped_column(Text, nullable=True)
    framing: Mapped[str | None] = mapped_column(Text, nullable=True)
    composition: Mapped[str | None] = mapped_column(Text, nullable=True)
    action: Mapped[str | None] = mapped_column(Text, nullable=True)
    characters: Mapped[str | None] = mapped_column(Text, nullable=True)
    prompt_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_asset_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_row: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_sheet: Mapped[str | None] = mapped_column(Text, nullable=True)


class BatchReferenceRow(Base):
    __tablename__ = "batch_references"
    __table_args__ = (
        Index("idx_batch_references_batch", "batch_id", "entity_type"),
    )

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    batch_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("batches.id", ondelete="CASCADE"), nullable=False
    )
    entity_type: Mapped[str] = mapped_column(String(24), nullable=False)
    entity_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    entity_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    asset_id: Mapped[str] = mapped_column(String(64), nullable=False)
    reference_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)


class BatchVisualEvidenceRow(Base):
    __tablename__ = "batch_visual_evidence"
    __table_args__ = (Index("idx_batch_evidence_asset", "asset_id", "processor"),)

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    batch_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    scope: Mapped[str] = mapped_column(String(16), nullable=False, default="batch")
    asset_id: Mapped[str] = mapped_column(String(64), nullable=False)
    processor: Mapped[str] = mapped_column(String(48), nullable=False)
    model_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    evidence_type: Mapped[str] = mapped_column(String(48), nullable=False)
    coordinates: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    result_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)


class AssetAnalysisRow(Base):
    """Local visual evidence for a Query Session image."""

    __tablename__ = "asset_analyses"
    __table_args__ = (Index("idx_asset_analyses_asset", "session_id", "asset_id"),)

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    session_id: Mapped[str] = mapped_column(String(64), nullable=False)
    asset_id: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued")
    evidence_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False)


class BatchJobRow(Base):
    __tablename__ = "batch_processing_jobs"
    __table_args__ = (
        Index("idx_batch_jobs_batch", "batch_id", "status"),
        Index("idx_batch_jobs_scope", "scope", "status"),
    )

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    batch_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    asset_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    scope: Mapped[str] = mapped_column(String(16), nullable=False, default="batch")
    session_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    stage: Mapped[str] = mapped_column(String(48), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    started_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    finished_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    result_json: Mapped[str | None] = mapped_column(Text, nullable=True)


class DetectionRunRow(Base):
    """Immutable persisted detection-stage evidence for one processing attempt."""

    __tablename__ = "detection_runs"
    __table_args__ = (
        Index("idx_detection_runs_asset", "scope", "asset_id", "seq"),
        Index("idx_detection_runs_session", "session_id", "asset_id"),
        Index("idx_detection_runs_batch", "batch_id", "asset_id"),
        Index("idx_detection_runs_status", "status"),
        Index(
            "uq_detection_runs_attempt",
            "scope",
            "asset_id",
            "job_id",
            "job_attempt",
            unique=True,
        ),
    )

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    schema_version: Mapped[str] = mapped_column(String(48), nullable=False)
    scope: Mapped[str] = mapped_column(String(16), nullable=False)
    session_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("sessions.id", ondelete="CASCADE"), nullable=True
    )
    batch_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("batches.id", ondelete="CASCADE"), nullable=True
    )
    asset_id: Mapped[str] = mapped_column(String(64), nullable=False)
    job_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    job_attempt: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    pipeline_version: Mapped[str] = mapped_column(String(32), nullable=False)
    model_id: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    model_version: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    model_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    artifact_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    device: Mapped[str | None] = mapped_column(String(32), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    counts_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    accounting_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    thresholds_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    preprocessing_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    provenance_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    readiness_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    class_coverage_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    coordinate_space: Mapped[str | None] = mapped_column(String(64), nullable=True)
    canonical_coordinate_space: Mapped[str | None] = mapped_column(String(64), nullable=True)
    bbox_format_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    coordinate_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    detection_id_scheme: Mapped[str | None] = mapped_column(Text, nullable=True)
    identity_scope: Mapped[str | None] = mapped_column(Text, nullable=True)
    limitations_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False)


class DetectionObjectRow(Base):
    """Accepted or filtered detector output belonging to one detection run."""

    __tablename__ = "detection_objects"
    __table_args__ = (
        Index("idx_detection_objects_run", "detection_run_id", "decision", "seq"),
        Index("idx_detection_objects_asset", "asset_id", "decision"),
        Index(
            "uq_detection_objects_run_detection",
            "detection_run_id",
            "detection_id",
            unique=True,
        ),
    )

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    detection_run_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("detection_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    asset_id: Mapped[str] = mapped_column(String(64), nullable=False)
    detection_id: Mapped[str] = mapped_column(String(32), nullable=False)
    class_name: Mapped[str] = mapped_column(String(80), nullable=False)
    class_id: Mapped[int] = mapped_column(Integer, nullable=False)
    category_group: Mapped[str] = mapped_column(String(32), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    decision: Mapped[str] = mapped_column(String(16), nullable=False, default="accepted")
    filter_reasons_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    bbox_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    bbox_pixels_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    bbox_normalized_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    bbox_source_pixels_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    centroid_source_pixels_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    centroid_normalized_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    area_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    image_width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    image_height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)


class BatchPromptRow(Base):
    __tablename__ = "batch_prompt_generations"
    __table_args__ = (
        Index("idx_batch_prompts_batch", "batch_id", "created_at"),
        Index("idx_batch_prompts_scene", "batch_id", "scene_index"),
    )

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    batch_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("batches.id", ondelete="CASCADE"), nullable=False
    )
    scene_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    scene_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    request_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="PASS")
    output_text: Mapped[str] = mapped_column(Text, nullable=False)
    meta_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)


class BatchMessageRow(Base):
    __tablename__ = "batch_messages"
    __table_args__ = (Index("idx_batch_messages_batch", "batch_id", "seq"),)

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    batch_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("batches.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    prompt_id: Mapped[str | None] = mapped_column(String(64), nullable=True)

    batch: Mapped[BatchRow] = relationship(back_populates="messages", passive_deletes=True)
