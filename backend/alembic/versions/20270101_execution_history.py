"""Index recent execution lookups and retention boundaries by task."""

from alembic import op


revision = "20270101_execution_history"
down_revision = "20261228_aggregate_defaults"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_task_executions_recent", "task_executions", ["task_id", "started_at", "id"])
    op.create_index("ix_sync_executions_recent", "sync_executions", ["sync_task_id", "started_at", "id"])


def downgrade() -> None:
    op.drop_index("ix_sync_executions_recent", table_name="sync_executions")
    op.drop_index("ix_task_executions_recent", table_name="task_executions")
