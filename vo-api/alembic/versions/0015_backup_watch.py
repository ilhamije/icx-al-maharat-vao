"""backup_watch_since: the moment the office starts expecting a recorded database backup (app/backups.py)

Data only, no table. Until deploy/scripts/backup.sh has recorded a backup, "no backup" counts as trouble only once this moment is older than
VO_ALERTS_BACKUP_HOURS, so the night after this deploy is not an alarm.

Revision ID: 0015
Revises: 0014
"""
from alembic import op
import sqlalchemy as sa

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None

settings = sa.table("app_settings", sa.column("key", sa.String), sa.column("value", sa.JSON), sa.column("updated_at", sa.DateTime(timezone=True)))


def upgrade() -> None:
    import datetime as dt

    now = dt.datetime.now(dt.UTC)
    op.bulk_insert(settings, [{"key": "backup_watch_since", "value": {"at": now.isoformat()}, "updated_at": now}])


def downgrade() -> None:
    op.execute(settings.delete().where(settings.c.key.in_(("backup_watch_since", "last_backup"))))
