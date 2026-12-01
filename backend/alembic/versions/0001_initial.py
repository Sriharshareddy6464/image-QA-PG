"""Initial IMG QA schema.

Legacy SQLite databases already contain sessions/assets/messages without an
Alembic version table, so every table creation is guarded by inspection.
"""

import sqlalchemy as sa
from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _ensure_index(table: str, name: str, columns: list[str]) -> None:
    inspector = sa.inspect(op.get_bind())
    if table not in inspector.get_table_names():
        return
    if name in {index["name"] for index in inspector.get_indexes(table)}:
        return
    op.create_index(name, table, columns)


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    tables = _tables()

    if "sessions" not in tables:
        op.create_table(
            "sessions",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("created_at", sa.String(40), nullable=False),
            sa.Column("updated_at", sa.String(40), nullable=False),
            sa.Column("original_prompt", sa.Text(), nullable=False, server_default=""),
        )

    if "assets" not in tables:
        op.create_table(
            "assets",
            sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("id", sa.String(64), nullable=False, unique=True),
            sa.Column(
                "session_id",
                sa.String(64),
                sa.ForeignKey("sessions.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("role", sa.String(32), nullable=False),
            sa.Column("filename", sa.Text(), nullable=False),
            sa.Column("mime_type", sa.String(128), nullable=False),
            sa.Column("size_bytes", sa.Integer(), nullable=False),
            sa.Column("created_at", sa.String(40), nullable=False),
        )

    if "messages" not in tables:
        op.create_table(
            "messages",
            sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("id", sa.String(64), nullable=False, unique=True),
            sa.Column(
                "session_id",
                sa.String(64),
                sa.ForeignKey("sessions.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("role", sa.String(16), nullable=False),
            sa.Column("text", sa.Text(), nullable=False),
            sa.Column("created_at", sa.String(40), nullable=False),
            sa.Column("asset_ids", sa.Text(), nullable=False, server_default="[]"),
            sa.Column("report", sa.Text(), nullable=True),
            sa.Column("corrected_prompt", sa.Text(), nullable=True),
        )

    if "projects" not in tables:
        op.create_table(
            "projects",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("created_at", sa.String(40), nullable=False),
            sa.Column("updated_at", sa.String(40), nullable=False),
        )

    if "project_files" not in tables:
        op.create_table(
            "project_files",
            sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("id", sa.String(64), nullable=False, unique=True),
            sa.Column(
                "project_id",
                sa.String(64),
                sa.ForeignKey("projects.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("category", sa.String(48), nullable=False),
            sa.Column("original_filename", sa.Text(), nullable=False),
            sa.Column("storage_key", sa.Text(), nullable=False),
            sa.Column("mime_type", sa.String(128), nullable=False),
            sa.Column("size_bytes", sa.Integer(), nullable=False),
            sa.Column("uploaded_at", sa.String(40), nullable=False),
            sa.Column("processing_status", sa.String(16), nullable=False),
            sa.Column("extracted_text", sa.Text(), nullable=True),
            sa.Column("extracted_meta", sa.Text(), nullable=True),
            sa.Column("error", sa.Text(), nullable=True),
        )

    if "project_messages" not in tables:
        op.create_table(
            "project_messages",
            sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("id", sa.String(64), nullable=False, unique=True),
            sa.Column(
                "project_id",
                sa.String(64),
                sa.ForeignKey("projects.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("role", sa.String(16), nullable=False),
            sa.Column("text", sa.Text(), nullable=False),
            sa.Column("created_at", sa.String(40), nullable=False),
        )

    _ensure_index("assets", "idx_assets_session", ["session_id", "seq"])
    _ensure_index("messages", "idx_messages_session", ["session_id", "seq"])
    _ensure_index("project_files", "idx_project_files_project", ["project_id", "seq"])
    _ensure_index(
        "project_messages", "idx_project_messages_project", ["project_id", "seq"]
    )


def downgrade() -> None:
    # Deliberately a no-op: downgrading would drop legacy tables that predate
    # Alembic (and any migrated data). Use a backup/restore procedure instead.
    pass
