"""baseline: enable PostGIS

Revision ID: 0001
Revises:
Create Date: 2026-12-17
"""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_context().dialect.name == "postgresql":  # SQLite is used for local tests
        op.execute("CREATE EXTENSION IF NOT EXISTS postgis")


def downgrade() -> None:
    # Dropping PostGIS would destroy spatial data of later migrations; intentionally a no-op.
    pass
