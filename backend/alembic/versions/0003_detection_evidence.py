"""Persistent detection runs and structured detection objects.

Additive and inspection-guarded: existing databases keep all rows and only
gain the new detection tables and indexes.
"""

import sqlalchemy as sa
from alembic import op

revision = "0003_detection_evidence"
down_revision = "0002_batch_sessions"
branch_labels = None
depends_on = None


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _indexes(table: str) -> set[str]:
    inspector = sa.inspect(op.get_bind())
    if table not in inspector.get_table_names():
        return set()
    return {index["name"] for index in inspector.get_indexes(table)}


def _ensure_index(table: str, name: str, columns: list[str], *, unique: bool = False) -> None:
    if name in _indexes(table):
        return
    op.create_index(name, table, columns, unique=unique)


def upgrade() -> None:
    tables = _tables()
    ID = sa.String(64)

    if "detection_runs" not in tables:
        op.create_table(
            "detection_runs",
            sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("id", ID, nullable=False, unique=True),
            sa.Column("schema_version", sa.String(48), nullable=False),
            sa.Column("scope", sa.String(16), nullable=False),
            sa.Column(
                "session_id",
                ID,
                sa.ForeignKey("sessions.id", ondelete="CASCADE"),
                nullable=True,
            ),
            sa.Column(
                "batch_id",
                ID,
                sa.ForeignKey("batches.id", ondelete="CASCADE"),
                nullable=True,
            ),
            sa.Column("asset_id", ID, nullable=False),
            sa.Column("job_id", ID, nullable=True),
            sa.Column("job_attempt", sa.Integer(), nullable=True),
            sa.Column("status", sa.String(24), nullable=False),
            sa.Column("pipeline_version", sa.String(32), nullable=False),
            sa.Column("model_id", sa.String(128), nullable=False, server_default=""),
            sa.Column("model_version", sa.String(64), nullable=False, server_default=""),
            sa.Column("model_name", sa.Text(), nullable=True),
            sa.Column("artifact_sha256", sa.String(64), nullable=True),
            sa.Column("device", sa.String(32), nullable=True),
            sa.Column("duration_ms", sa.Integer(), nullable=True),
            sa.Column("counts_json", sa.Text(), nullable=False, server_default="{}"),
            sa.Column("accounting_json", sa.Text(), nullable=False, server_default="{}"),
            sa.Column("thresholds_json", sa.Text(), nullable=False, server_default="{}"),
            sa.Column("preprocessing_json", sa.Text(), nullable=False, server_default="{}"),
            sa.Column("provenance_json", sa.Text(), nullable=False, server_default="{}"),
            sa.Column("readiness_json", sa.Text(), nullable=False, server_default="{}"),
            sa.Column("class_coverage_json", sa.Text(), nullable=False, server_default="{}"),
            sa.Column("coordinate_space", sa.String(64), nullable=True),
            sa.Column("canonical_coordinate_space", sa.String(64), nullable=True),
            sa.Column("bbox_format_json", sa.Text(), nullable=False, server_default="[]"),
            sa.Column("coordinate_note", sa.Text(), nullable=True),
            sa.Column("detection_id_scheme", sa.Text(), nullable=True),
            sa.Column("identity_scope", sa.Text(), nullable=True),
            sa.Column("limitations_json", sa.Text(), nullable=False, server_default="[]"),
            sa.Column("note", sa.Text(), nullable=True),
            sa.Column("error", sa.Text(), nullable=True),
            sa.Column("error_code", sa.String(64), nullable=True),
            sa.Column("created_at", sa.String(40), nullable=False),
            sa.Column("updated_at", sa.String(40), nullable=False),
        )

    if "detection_objects" not in tables:
        op.create_table(
            "detection_objects",
            sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("id", ID, nullable=False, unique=True),
            sa.Column(
                "detection_run_id",
                ID,
                sa.ForeignKey("detection_runs.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("asset_id", ID, nullable=False),
            sa.Column("detection_id", sa.String(32), nullable=False),
            sa.Column("class_name", sa.String(80), nullable=False),
            sa.Column("class_id", sa.Integer(), nullable=False),
            sa.Column("category_group", sa.String(32), nullable=False),
            sa.Column("confidence", sa.Float(), nullable=False),
            sa.Column(
                "decision", sa.String(16), nullable=False, server_default="accepted"
            ),
            sa.Column(
                "filter_reasons_json", sa.Text(), nullable=False, server_default="[]"
            ),
            sa.Column("bbox_json", sa.Text(), nullable=False, server_default="{}"),
            sa.Column("bbox_pixels_json", sa.Text(), nullable=False, server_default="{}"),
            sa.Column(
                "bbox_normalized_json", sa.Text(), nullable=False, server_default="{}"
            ),
            sa.Column(
                "bbox_source_pixels_json", sa.Text(), nullable=False, server_default="[]"
            ),
            sa.Column(
                "centroid_source_pixels_json",
                sa.Text(),
                nullable=False,
                server_default="[]",
            ),
            sa.Column(
                "centroid_normalized_json", sa.Text(), nullable=False, server_default="{}"
            ),
            sa.Column("area_ratio", sa.Float(), nullable=True),
            sa.Column("image_width", sa.Integer(), nullable=True),
            sa.Column("image_height", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.String(40), nullable=False),
        )

    _ensure_index("detection_runs", "idx_detection_runs_asset", ["scope", "asset_id", "seq"])
    _ensure_index("detection_runs", "idx_detection_runs_session", ["session_id", "asset_id"])
    _ensure_index("detection_runs", "idx_detection_runs_batch", ["batch_id", "asset_id"])
    _ensure_index("detection_runs", "idx_detection_runs_status", ["status"])
    _ensure_index(
        "detection_runs",
        "uq_detection_runs_attempt",
        ["scope", "asset_id", "job_id", "job_attempt"],
        unique=True,
    )
    _ensure_index(
        "detection_objects",
        "idx_detection_objects_run",
        ["detection_run_id", "decision", "seq"],
    )
    _ensure_index(
        "detection_objects", "idx_detection_objects_asset", ["asset_id", "decision"]
    )
    _ensure_index(
        "detection_objects",
        "uq_detection_objects_run_detection",
        ["detection_run_id", "detection_id"],
        unique=True,
    )


def downgrade() -> None:
    # Deliberately a no-op: persisted detection evidence must survive downgrades.
    pass
