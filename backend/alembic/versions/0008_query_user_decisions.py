"""Add user verdict and separate auto vs user master columns on query_run_results."""

import sqlalchemy as sa
from alembic import op

revision = "0008_query_user_decisions"
down_revision = "0007_query_sort_reason"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("query_run_results", sa.Column("verdict", sa.String(16), nullable=True))
    op.add_column("query_run_results", sa.Column("auto_master_id", sa.String(64), nullable=True))
    op.add_column("query_run_results", sa.Column("auto_sort_status", sa.String(16), nullable=True))
    op.add_column("query_run_results", sa.Column("user_master_id", sa.String(64), nullable=True))
    op.execute(
        sa.text(
            "UPDATE query_run_results "
            "SET auto_master_id = master_id, auto_sort_status = sort_status "
            "WHERE master_id IS NOT NULL OR sort_status IS NOT NULL"
        )
    )


def downgrade() -> None:
    op.drop_column("query_run_results", "user_master_id")
    op.drop_column("query_run_results", "auto_sort_status")
    op.drop_column("query_run_results", "auto_master_id")
    op.drop_column("query_run_results", "verdict")
