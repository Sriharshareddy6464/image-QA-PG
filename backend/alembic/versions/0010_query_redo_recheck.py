"""Add prompt versions and take check/verdict fields for redo rechecks."""

import json

import sqlalchemy as sa
from alembic import op

revision = "0010_query_redo_recheck"
down_revision = "0009_query_redo_prompts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "query_redo_prompts",
        sa.Column("versions_json", sa.Text(), nullable=False, server_default="[]"),
    )

    conn = op.get_bind()
    rows = conn.execute(sa.text("SELECT id, text, created_at FROM query_redo_prompts")).fetchall()
    for row in rows:
        versions = [{"for_take": 2, "text": row.text, "created_at": row.created_at}]
        conn.execute(
            sa.text("UPDATE query_redo_prompts SET versions_json = :vj WHERE id = :pid"),
            {"vj": json.dumps(versions, separators=(",", ":")), "pid": row.id},
        )

    op.add_column(
        "query_redo_takes",
        sa.Column("check_status", sa.String(16), nullable=False, server_default="none"),
    )
    op.add_column("query_redo_takes", sa.Column("error", sa.Text(), nullable=True))
    op.add_column("query_redo_takes", sa.Column("width", sa.Integer(), nullable=True))
    op.add_column("query_redo_takes", sa.Column("height", sa.Integer(), nullable=True))
    op.add_column(
        "query_redo_takes",
        sa.Column("detections_json", sa.Text(), nullable=False, server_default="[]"),
    )
    op.add_column("query_redo_takes", sa.Column("master_id", sa.String(64), nullable=True))
    op.add_column("query_redo_takes", sa.Column("sort_status", sa.String(16), nullable=True))
    op.add_column("query_redo_takes", sa.Column("sort_reason", sa.Text(), nullable=True))
    op.add_column("query_redo_takes", sa.Column("verdict", sa.String(16), nullable=True))
    op.add_column("query_redo_takes", sa.Column("reason", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("query_redo_takes", "reason")
    op.drop_column("query_redo_takes", "verdict")
    op.drop_column("query_redo_takes", "sort_reason")
    op.drop_column("query_redo_takes", "sort_status")
    op.drop_column("query_redo_takes", "master_id")
    op.drop_column("query_redo_takes", "detections_json")
    op.drop_column("query_redo_takes", "height")
    op.drop_column("query_redo_takes", "width")
    op.drop_column("query_redo_takes", "error")
    op.drop_column("query_redo_takes", "check_status")
    op.drop_column("query_redo_prompts", "versions_json")
