"""Persist query sessions and their original files."""

import sqlalchemy as sa
from alembic import op

revision = "0004_query_sessions"
down_revision = "0003_detection_evidence"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "query_sessions",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
    )
    op.create_table(
        "query_session_files",
        sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("id", sa.String(64), nullable=False, unique=True),
        sa.Column(
            "query_session_id",
            sa.String(64),
            sa.ForeignKey("query_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("storage_key", sa.String(128), nullable=False, unique=True),
        sa.Column("mime_type", sa.String(128), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
    )
    op.create_index(
        "idx_query_session_files_session_kind",
        "query_session_files",
        ["query_session_id", "kind", "seq"],
    )


def downgrade() -> None:
    op.drop_index("idx_query_session_files_session_kind", table_name="query_session_files")
    op.drop_table("query_session_files")
    op.drop_table("query_sessions")
