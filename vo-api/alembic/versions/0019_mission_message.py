"""missions.message_id: a mission made from a messenger message (source "message"; SOW S12 "convert a message into a task", R17; 2026-12-19)

Batch mode for the same reason as 0018: SQLite cannot add a foreign key to an existing table.

Revision ID: 0019
Revises: 0018
"""
from alembic import op
import sqlalchemy as sa

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("missions") as b:
        b.add_column(sa.Column("message_id", sa.Integer(), nullable=True))
        b.create_foreign_key("fk_missions_message_id_messages", "messages", ["message_id"], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    # First the source, as in 0018: before 0019 the mission routes do not know "message" and would answer 500 on such a row. The missions
    # stay, as manual ones; only their link to the message goes.
    op.execute("UPDATE missions SET source = 'manual' WHERE source = 'message'")
    with op.batch_alter_table("missions") as b:
        b.drop_constraint("fk_missions_message_id_messages", type_="foreignkey")
        b.drop_column("message_id")
