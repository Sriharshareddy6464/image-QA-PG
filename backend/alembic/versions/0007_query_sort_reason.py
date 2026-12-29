"""Separate sorter reason code into sort_reason so reason belongs to the person."""

import sqlalchemy as sa
from alembic import op

revision = "0007_query_sort_reason"
down_revision = "0006_query_run_sorting"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("query_run_results", sa.Column("sort_reason", sa.Text(), nullable=True))
    op.execute(
        sa.text(
            "UPDATE query_run_results "
            "SET sort_reason = reason, reason = NULL "
            "WHERE reason IS NOT NULL"
        )
    )


def downgrade() -> None:
    op.execute(
        sa.text(
            "UPDATE query_run_results "
            "SET reason = sort_reason "
            "WHERE reason IS NULL AND sort_reason IS NOT NULL"
        )
    )
    op.drop_column("query_run_results", "sort_reason")
