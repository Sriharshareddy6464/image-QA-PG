"""Batch Session, production intelligence and local visual evidence.

Every table creation is guarded by inspection so a database that already
received these tables (for example from a partially applied migration) can be
upgraded without destructive changes.
"""

import sqlalchemy as sa
from alembic import op

revision = "0002_batch_sessions"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _indexes(table: str) -> set[str]:
    inspector = sa.inspect(op.get_bind())
    if table not in inspector.get_table_names():
        return set()
    return {index["name"] for index in inspector.get_indexes(table)}


def _ensure_index(table: str, name: str, columns: list[str]) -> None:
    if name in _indexes(table):
        return
    op.create_index(name, table, columns)


BATCH = sa.String(64)


def upgrade() -> None:
    tables = _tables()

    if "batches" not in tables:
        op.create_table(
            "batches",
            sa.Column("id", BATCH, primary_key=True),
            sa.Column("created_at", sa.String(40), nullable=False),
            sa.Column("updated_at", sa.String(40), nullable=False),
            sa.Column("status", sa.String(24), nullable=False, server_default="draft"),
            sa.Column("conflicts_json", sa.Text(), nullable=True),
        )

    inspector = sa.inspect(op.get_bind())
    batch_columns = {
        column["name"] for column in inspector.get_columns("batches")
    }
    if "conflicts_json" not in batch_columns:
        op.add_column("batches", sa.Column("conflicts_json", sa.Text(), nullable=True))

    if "batch_assets" not in tables:
        op.create_table(
            "batch_assets",
            sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("id", sa.String(64), nullable=False, unique=True),
            sa.Column(
                "batch_id",
                BATCH,
                sa.ForeignKey("batches.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("category", sa.String(32), nullable=False),
            sa.Column("kind", sa.String(48), nullable=False),
            sa.Column("original_filename", sa.Text(), nullable=False),
            sa.Column("storage_key", sa.Text(), nullable=False),
            sa.Column("mime_type", sa.String(128), nullable=False),
            sa.Column("size_bytes", sa.Integer(), nullable=False),
            sa.Column("uploaded_at", sa.String(40), nullable=False),
            sa.Column(
                "processing_status", sa.String(24), nullable=False, server_default="uploaded"
            ),
            sa.Column("is_active", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("extracted_text", sa.Text(), nullable=True),
            sa.Column("extracted_meta", sa.Text(), nullable=True),
            sa.Column("error", sa.Text(), nullable=True),
        )

    if "batch_scenes" not in tables:
        op.create_table(
            "batch_scenes",
            sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("id", sa.String(64), nullable=False, unique=True),
            sa.Column(
                "batch_id",
                BATCH,
                sa.ForeignKey("batches.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("scene_index", sa.Integer(), nullable=False),
            sa.Column("scene_key", sa.String(64), nullable=True),
            sa.Column("scene_heading", sa.Text(), nullable=True),
            sa.Column("location", sa.Text(), nullable=True),
            sa.Column("time_of_day", sa.String(64), nullable=True),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("environment_name", sa.Text(), nullable=True),
            sa.Column("characters_json", sa.Text(), nullable=False, server_default="[]"),
            sa.Column("source_asset_id", sa.String(64), nullable=True),
            sa.Column("source_reference", sa.Text(), nullable=True),
            sa.Column("source_kind", sa.String(32), nullable=True),
        )

    if "batch_characters" not in tables:
        op.create_table(
            "batch_characters",
            sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("id", sa.String(64), nullable=False, unique=True),
            sa.Column(
                "batch_id",
                BATCH,
                sa.ForeignKey("batches.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("name", sa.String(128), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("appearance", sa.Text(), nullable=True),
            sa.Column("costume", sa.Text(), nullable=True),
            sa.Column("accessories", sa.Text(), nullable=True),
            sa.Column("continuity_rules", sa.Text(), nullable=True),
            sa.Column("source_asset_id", sa.String(64), nullable=True),
            sa.Column("source_reference", sa.Text(), nullable=True),
        )

    if "batch_environments" not in tables:
        op.create_table(
            "batch_environments",
            sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("id", sa.String(64), nullable=False, unique=True),
            sa.Column(
                "batch_id",
                BATCH,
                sa.ForeignKey("batches.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("name", sa.String(128), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("layout", sa.Text(), nullable=True),
            sa.Column("lighting", sa.Text(), nullable=True),
            sa.Column("atmosphere", sa.Text(), nullable=True),
            sa.Column("continuity_rules", sa.Text(), nullable=True),
            sa.Column("source_asset_id", sa.String(64), nullable=True),
            sa.Column("source_reference", sa.Text(), nullable=True),
        )

    if "batch_shots" not in tables:
        op.create_table(
            "batch_shots",
            sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("id", sa.String(64), nullable=False, unique=True),
            sa.Column(
                "batch_id",
                BATCH,
                sa.ForeignKey("batches.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("scene_id", sa.String(64), nullable=True),
            sa.Column("scene_index", sa.Integer(), nullable=True),
            sa.Column("shot_key", sa.String(64), nullable=True),
            sa.Column("shot_index", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("shot_type", sa.Text(), nullable=True),
            sa.Column("camera_angle", sa.Text(), nullable=True),
            sa.Column("camera_position", sa.Text(), nullable=True),
            sa.Column("camera_movement", sa.Text(), nullable=True),
            sa.Column("framing", sa.Text(), nullable=True),
            sa.Column("composition", sa.Text(), nullable=True),
            sa.Column("action", sa.Text(), nullable=True),
            sa.Column("characters", sa.Text(), nullable=True),
            sa.Column("prompt_text", sa.Text(), nullable=True),
            sa.Column("source_asset_id", sa.String(64), nullable=True),
            sa.Column("source_row", sa.Integer(), nullable=True),
            sa.Column("source_sheet", sa.Text(), nullable=True),
        )

    if "batch_references" not in tables:
        op.create_table(
            "batch_references",
            sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("id", sa.String(64), nullable=False, unique=True),
            sa.Column(
                "batch_id",
                BATCH,
                sa.ForeignKey("batches.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("entity_type", sa.String(24), nullable=False),
            sa.Column("entity_name", sa.Text(), nullable=True),
            sa.Column("entity_id", sa.String(64), nullable=True),
            sa.Column("asset_id", sa.String(64), nullable=False),
            sa.Column("reference_type", sa.String(32), nullable=True),
            sa.Column("description", sa.Text(), nullable=True),
        )

    if "batch_visual_evidence" not in tables:
        op.create_table(
            "batch_visual_evidence",
            sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("id", sa.String(64), nullable=False, unique=True),
            sa.Column("batch_id", sa.String(64), nullable=True),
            sa.Column("scope", sa.String(16), nullable=False, server_default="batch"),
            sa.Column("asset_id", sa.String(64), nullable=False),
            sa.Column("processor", sa.String(48), nullable=False),
            sa.Column("model_name", sa.String(128), nullable=True),
            sa.Column("evidence_type", sa.String(48), nullable=False),
            sa.Column("coordinates", sa.Text(), nullable=True),
            sa.Column("confidence", sa.Float(), nullable=True),
            sa.Column("result_json", sa.Text(), nullable=False, server_default="{}"),
            sa.Column("duration_ms", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.String(40), nullable=False),
        )

    if "asset_analyses" not in tables:
        op.create_table(
            "asset_analyses",
            sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("id", sa.String(64), nullable=False, unique=True),
            sa.Column("session_id", sa.String(64), nullable=False),
            sa.Column("asset_id", sa.String(64), nullable=False),
            sa.Column("status", sa.String(16), nullable=False, server_default="queued"),
            sa.Column("evidence_json", sa.Text(), nullable=True),
            sa.Column("error", sa.Text(), nullable=True),
            sa.Column("created_at", sa.String(40), nullable=False),
            sa.Column("updated_at", sa.String(40), nullable=False),
        )

    if "batch_processing_jobs" not in tables:
        op.create_table(
            "batch_processing_jobs",
            sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("id", sa.String(64), nullable=False, unique=True),
            sa.Column("batch_id", sa.String(64), nullable=True),
            sa.Column("asset_id", sa.String(64), nullable=True),
            sa.Column("scope", sa.String(16), nullable=False, server_default="batch"),
            sa.Column("session_id", sa.String(64), nullable=True),
            sa.Column("stage", sa.String(48), nullable=False),
            sa.Column("status", sa.String(16), nullable=False, server_default="queued"),
            sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("error", sa.Text(), nullable=True),
            sa.Column("created_at", sa.String(40), nullable=False),
            sa.Column("started_at", sa.String(40), nullable=True),
            sa.Column("finished_at", sa.String(40), nullable=True),
            sa.Column("duration_ms", sa.Integer(), nullable=True),
            sa.Column("result_json", sa.Text(), nullable=True),
        )

    if "batch_prompt_generations" not in tables:
        op.create_table(
            "batch_prompt_generations",
            sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("id", sa.String(64), nullable=False, unique=True),
            sa.Column(
                "batch_id",
                BATCH,
                sa.ForeignKey("batches.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("scene_id", sa.String(64), nullable=True),
            sa.Column("scene_index", sa.Integer(), nullable=True),
            sa.Column("request_text", sa.Text(), nullable=False, server_default=""),
            sa.Column("status", sa.String(16), nullable=False, server_default="PASS"),
            sa.Column("output_text", sa.Text(), nullable=False),
            sa.Column("meta_json", sa.Text(), nullable=True),
            sa.Column("created_at", sa.String(40), nullable=False),
        )

    if "batch_messages" not in tables:
        op.create_table(
            "batch_messages",
            sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("id", sa.String(64), nullable=False, unique=True),
            sa.Column(
                "batch_id",
                BATCH,
                sa.ForeignKey("batches.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("role", sa.String(16), nullable=False),
            sa.Column("text", sa.Text(), nullable=False),
            sa.Column("created_at", sa.String(40), nullable=False),
            sa.Column("prompt_id", sa.String(64), nullable=True),
        )

    _ensure_index("batch_assets", "idx_batch_assets_batch", ["batch_id", "seq"])
    _ensure_index("batch_assets", "idx_batch_assets_status", ["batch_id", "processing_status"])
    _ensure_index("batch_scenes", "idx_batch_scenes_batch", ["batch_id", "scene_index"])
    _ensure_index("batch_scenes", "idx_batch_scenes_key", ["batch_id", "scene_key"])
    _ensure_index("batch_characters", "idx_batch_characters_batch", ["batch_id", "name"])
    _ensure_index("batch_environments", "idx_batch_environments_batch", ["batch_id", "name"])
    _ensure_index("batch_shots", "idx_batch_shots_scene", ["batch_id", "scene_index", "shot_index"])
    _ensure_index("batch_references", "idx_batch_references_batch", ["batch_id", "entity_type"])
    _ensure_index("batch_visual_evidence", "idx_batch_evidence_asset", ["asset_id", "processor"])
    _ensure_index("asset_analyses", "idx_asset_analyses_asset", ["session_id", "asset_id"])
    _ensure_index("batch_processing_jobs", "idx_batch_jobs_batch", ["batch_id", "status"])
    _ensure_index("batch_processing_jobs", "idx_batch_jobs_scope", ["scope", "status"])
    _ensure_index("batch_prompt_generations", "idx_batch_prompts_batch", ["batch_id", "created_at"])
    _ensure_index("batch_prompt_generations", "idx_batch_prompts_scene", ["batch_id", "scene_index"])
    _ensure_index("batch_messages", "idx_batch_messages_batch", ["batch_id", "seq"])


def downgrade() -> None:
    # Deliberately a no-op: batch data must survive downgrades. Restore from a
    # database backup instead of dropping production records.
    pass
