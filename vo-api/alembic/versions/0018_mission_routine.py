"""missions.schedule_id and missions.routine_key: a mission a routine opened by itself (the collections follow-up), and at most one open
follow-up per customer and routine (plans/routines-design.md, "Migration 0018_mission_routine", 2026-12-18)

The columns are added and dropped in batch mode: SQLite (the tests' throwaway file) can neither add a foreign key to an existing table nor drop
a column that has one, so there the table is copied; on Postgres batch mode is plain ALTER TABLE statements.

Revision ID: 0018
Revises: 0017
"""
from alembic import op
import sqlalchemy as sa

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None

OPEN = sa.text("closed_at IS NULL")


def upgrade() -> None:
    with op.batch_alter_table("missions") as b:
        b.add_column(sa.Column("schedule_id", sa.Integer(), nullable=True))
        b.add_column(sa.Column("routine_key", sa.String(length=64), nullable=True))
        b.create_foreign_key("fk_missions_schedule_id_schedules", "schedules", ["schedule_id"], ["id"], ondelete="SET NULL")
    # Two runs of the same routine at the same moment (a scheduled run and Run now) cannot both open a follow-up for one customer: the second
    # INSERT fails and the run counts that customer as already followed. A closed mission frees its key.
    op.create_index("ix_missions_open_routine_key", "missions", ["routine_key"], unique=True, postgresql_where=OPEN, sqlite_where=OPEN)


def downgrade() -> None:
    # First the source: the mission routes only know manual, chat and finding before 0018, and GET /missions would answer 500 on a row it
    # cannot describe. The routine's missions stay, as manual ones; only their link to the routine goes.
    op.execute("UPDATE missions SET source = 'manual' WHERE source = 'routine'")
    op.drop_index("ix_missions_open_routine_key", table_name="missions")
    with op.batch_alter_table("missions") as b:
        b.drop_constraint("fk_missions_schedule_id_schedules", type_="foreignkey")
        b.drop_column("routine_key")
        b.drop_column("schedule_id")
