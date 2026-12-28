"""Store aggregate sync defaults in the OpenList configuration."""

import sqlalchemy as sa
from alembic import op


revision = "20261228_aggregate_defaults"
down_revision = "20261227_sync_source_cleanup"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("openlist_settings", sa.Column("aggregate_defaults_json", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("openlist_settings", "aggregate_defaults_json")
