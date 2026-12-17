"""routing cache: derived route options per origin, destination and departure bucket

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-17
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "routing_cache",
        sa.Column("key", sa.String(length=120), nullable=False),
        sa.Column("departure_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("options", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("key", name=op.f("pk_routing_cache")),
    )
    with op.batch_alter_table("routing_cache", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_routing_cache_expires_at"), ["expires_at"], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table("routing_cache", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_routing_cache_expires_at"))

    op.drop_table("routing_cache")
