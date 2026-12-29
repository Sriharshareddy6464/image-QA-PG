"""Add query plan tables for parsed master/production sheets and run hint fields."""

import sqlalchemy as sa
from alembic import op

revision = "0011_query_sheets_plan"
down_revision = "0010_query_redo_recheck"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "query_plan_scenes",
        sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "session_id",
            sa.String(64),
            sa.ForeignKey("query_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("scene", sa.Integer(), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=True),
        sa.Column("people_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("people_count", sa.Integer(), nullable=True),
        sa.Column("master_id", sa.String(64), nullable=True),
        sa.UniqueConstraint("session_id", "scene", name="uq_query_plan_scenes_session_scene"),
    )
    op.create_index("idx_query_plan_scenes_session", "query_plan_scenes", ["session_id", "scene"])

    op.create_table(
        "query_plan_shots",
        sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "session_id",
            sa.String(64),
            sa.ForeignKey("query_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("scene", sa.Integer(), nullable=True),
        sa.Column("type", sa.String(64), nullable=True),
        sa.Column("is_insert", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("reuse_of", sa.Integer(), nullable=True),
        sa.Column("people_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("line", sa.Text(), nullable=True),
        sa.Column("camera_prompt", sa.Text(), nullable=True),
        sa.Column("file_id", sa.String(64), nullable=True),
        sa.UniqueConstraint("session_id", "number", name="uq_query_plan_shots_session_number"),
    )
    op.create_index("idx_query_plan_shots_session", "query_plan_shots", ["session_id", "seq"])

    op.create_table(
        "query_plan_problems",
        sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "session_id",
            sa.String(64),
            sa.ForeignKey("query_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("sheet", sa.String(64), nullable=False),
        sa.Column("row", sa.Integer(), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
    )
    op.create_index("idx_query_plan_problems_session", "query_plan_problems", ["session_id", "seq"])

    op.add_column("query_run_results", sa.Column("sheet_master_id", sa.String(64), nullable=True))
    op.add_column("query_run_results", sa.Column("master_source", sa.String(16), nullable=True))
    op.add_column("query_run_results", sa.Column("expected_json", sa.Text(), nullable=True))
    op.add_column("query_run_results", sa.Column("people_found", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("query_run_results", "people_found")
    op.drop_column("query_run_results", "expected_json")
    op.drop_column("query_run_results", "master_source")
    op.drop_column("query_run_results", "sheet_master_id")
    op.drop_index("idx_query_plan_problems_session", table_name="query_plan_problems")
    op.drop_table("query_plan_problems")
    op.drop_index("idx_query_plan_shots_session", table_name="query_plan_shots")
    op.drop_table("query_plan_shots")
    op.drop_index("idx_query_plan_scenes_session", table_name="query_plan_scenes")
    op.drop_table("query_plan_scenes")
