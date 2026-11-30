"""users.theme (the look of the app, saved per user)

Revision ID: 0008
Revises: 0007
"""
from alembic import op
import sqlalchemy as sa

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("theme", sa.String(length=8), nullable=False, server_default="calm"))


def downgrade() -> None:
    op.drop_column("users", "theme")
