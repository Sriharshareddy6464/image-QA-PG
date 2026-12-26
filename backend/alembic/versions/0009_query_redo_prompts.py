"""Add query redo prompt counters, prompts, and takes tables."""

import sqlalchemy as sa
from alembic import op

revision = "0009_query_redo_prompts"
down_revision = "0008_query_user_decisions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "query_redo_counters",
        sa.Column(
            "session_id",
            sa.String(64),
            sa.ForeignKey("query_sessions.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("next_code", sa.Integer(), nullable=False, server_default="1"),
    )

    op.create_table(
        "query_redo_prompts",
        sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("id", sa.String(64), unique=True, nullable=False),
        sa.Column(
            "session_id",
            sa.String(64),
            sa.ForeignKey("query_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("code", sa.String(16), nullable=False),
        sa.Column("mode", sa.String(16), nullable=False),
        sa.Column("file_ids_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("master_id", sa.String(64), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("next_take", sa.Integer(), nullable=False, server_default="2"),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
        sa.UniqueConstraint("session_id", "code", name="uq_query_redo_prompts_session_code"),
    )
    op.create_index("idx_query_redo_prompts_session_seq", "query_redo_prompts", ["session_id", "seq"])

    op.create_table(
        "query_redo_takes",
        sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("id", sa.String(64), unique=True, nullable=False),
        sa.Column(
            "prompt_id",
            sa.String(64),
            sa.ForeignKey("query_redo_prompts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("session_id", sa.String(64), nullable=False),
        sa.Column("take", sa.Integer(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("storage_key", sa.String(192), unique=True, nullable=False),
        sa.Column("mime_type", sa.String(128), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.UniqueConstraint("prompt_id", "take", name="uq_query_redo_takes_prompt_take"),
    )
    op.create_index("idx_query_redo_takes_prompt_seq", "query_redo_takes", ["prompt_id", "seq"])


def downgrade() -> None:
    op.drop_index("idx_query_redo_takes_prompt_seq", table_name="query_redo_takes")
    op.drop_table("query_redo_takes")
    op.drop_index("idx_query_redo_prompts_session_seq", table_name="query_redo_prompts")
    op.drop_table("query_redo_prompts")
    op.drop_table("query_redo_counters")
