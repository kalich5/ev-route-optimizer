"""station observations: family reports (works, failed, free, ...)

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-17
"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "station_observations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("station_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "kind",
            sa.Enum(
                "WORKS",
                "FAILED",
                "UNKNOWN_BUT_WORKS",
                "FREE",
                "PRICE_INCORRECT",
                "OFFLINE",
                name="observationkind",
                native_enum=False,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["station_id"],
            ["stations.id"],
            name=op.f("fk_station_observations_station_id_stations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_station_observations_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_station_observations")),
    )
    with op.batch_alter_table("station_observations", schema=None) as batch_op:
        batch_op.create_index(
            "ix_station_observations_station_created", ["station_id", "created_at"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_station_observations_user_id"), ["user_id"], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table("station_observations", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_station_observations_user_id"))
        batch_op.drop_index("ix_station_observations_station_created")

    op.drop_table("station_observations")
