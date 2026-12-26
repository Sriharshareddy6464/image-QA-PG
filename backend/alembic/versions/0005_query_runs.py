"""Persist asynchronous query detection runs."""

import sqlalchemy as sa
from alembic import op

revision = "0005_query_runs"
down_revision = "0004_query_sessions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "query_runs",
        sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("id", sa.String(64), nullable=False, unique=True),
        sa.Column(
            "session_id",
            sa.String(64),
            sa.ForeignKey("query_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("done", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("finished_at", sa.String(40), nullable=True),
    )
    op.create_table(
        "query_run_results",
        sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "run_id",
            sa.String(64),
            sa.ForeignKey("query_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("file_id", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="waiting"),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("detections_json", sa.Text(), nullable=False, server_default="[]"),
    )
    op.create_index(
        "uq_query_runs_active_session",
        "query_runs",
        ["session_id"],
        unique=True,
        sqlite_where=sa.text("status IN ('queued', 'running')"),
        postgresql_where=sa.text("status IN ('queued', 'running')"),
    )
    op.create_index(
        "idx_query_runs_session_created", "query_runs", ["session_id", "created_at"]
    )
    op.create_index("idx_query_run_results_run", "query_run_results", ["run_id", "seq"])


def downgrade() -> None:
    op.drop_index("idx_query_run_results_run", table_name="query_run_results")
    op.drop_index("idx_query_runs_session_created", table_name="query_runs")
    op.drop_index("uq_query_runs_active_session", table_name="query_runs")
    op.drop_table("query_run_results")
    op.drop_table("query_runs")
