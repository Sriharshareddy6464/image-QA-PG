"""Store query-run master sort results."""

import sqlalchemy as sa
from alembic import op

revision = "0006_query_run_sorting"
down_revision = "0005_query_runs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("query_run_results", sa.Column("master_id", sa.String(64), nullable=True))
    op.add_column("query_run_results", sa.Column("sort_status", sa.String(16), nullable=True))
    op.add_column("query_run_results", sa.Column("reason", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("query_run_results", "reason")
    op.drop_column("query_run_results", "sort_status")
    op.drop_column("query_run_results", "master_id")
