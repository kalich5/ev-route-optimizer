"""active trips: the chosen plan being driven, planned numbers for history

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-18
"""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "active_trips",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("vehicle_id", sa.Uuid(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "ACTIVE",
                "FINISHED",
                "CANCELLED",
                name="tripstatus",
                native_enum=False,
                length=10,
            ),
            nullable=False,
        ),
        sa.Column("profile", sa.String(length=20), nullable=False),
        sa.Column("plan_in", sa.JSON(), nullable=False),
        sa.Column("polyline", sa.Text(), nullable=True),
        sa.Column("distance_km", sa.Double(), nullable=False),
        sa.Column("drive_min", sa.Double(), nullable=False),
        sa.Column("wh_per_km", sa.Double(), nullable=False),
        sa.Column("capacity_kwh", sa.Double(), nullable=False),
        sa.Column("stops", sa.JSON(), nullable=False),
        sa.Column("planned_arrival_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("planned_arrival_soc_pct", sa.Double(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("replanned_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_active_trips_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["vehicle_id"],
            ["vehicles.id"],
            name=op.f("fk_active_trips_vehicle_id_vehicles"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_active_trips")),
    )
    with op.batch_alter_table("active_trips", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_active_trips_user_id"), ["user_id"], unique=False)
        batch_op.create_index(
            batch_op.f("ix_active_trips_vehicle_id"), ["vehicle_id"], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table("active_trips", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_active_trips_vehicle_id"))
        batch_op.drop_index(batch_op.f("ix_active_trips_user_id"))

    op.drop_table("active_trips")
