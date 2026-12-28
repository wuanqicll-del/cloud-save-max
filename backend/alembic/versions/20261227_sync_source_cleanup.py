"""Keep pending source removals independent of execution history retention."""

from alembic import op


revision = '20261227_sync_source_cleanup'
down_revision = '20260706_drop_enddate_update_subdir'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute('''CREATE TABLE IF NOT EXISTS sync_source_cleanup (
        sync_uid VARCHAR(32) NOT NULL REFERENCES sync_tasks(uid) ON DELETE CASCADE,
        owner_uid VARCHAR(64) NOT NULL,
        rel_path TEXT NOT NULL,
        endpoints TEXT NOT NULL,
        size BIGINT NOT NULL,
        modified_at DOUBLE PRECISION NOT NULL,
        PRIMARY KEY (sync_uid, rel_path, owner_uid)
    )''')
    op.execute('CREATE INDEX IF NOT EXISTS ix_sync_source_cleanup_owner ON sync_source_cleanup (owner_uid)')


def downgrade() -> None:
    op.drop_table('sync_source_cleanup')
