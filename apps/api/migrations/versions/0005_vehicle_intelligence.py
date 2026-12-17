"""vehicle intelligence: fitted model snapshots and out-of-sample trip evaluations

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-17
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "vehicle_intel_models",
        sa.Column("vehicle_id", sa.Uuid(), nullable=False),
        sa.Column("model_version", sa.String(length=30), nullable=False),
        sa.Column("fitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("trips_used", sa.Integer(), nullable=False),
        sa.Column("consumption_params", sa.JSON(), nullable=False),
        sa.Column("evaluated_trips", sa.Integer(), nullable=False),
        sa.Column("bias_wh_per_km", sa.Double(), nullable=True),
        sa.Column("mae_wh_per_km", sa.Double(), nullable=True),
        sa.Column("recent_mae_wh_per_km", sa.Double(), nullable=True),
        sa.Column("curve", sa.JSON(), nullable=False),
        sa.Column("curve_sessions", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["vehicle_id"],
            ["vehicles.id"],
            name=op.f("fk_vehicle_intel_models_vehicle_id_vehicles"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("vehicle_id", name=op.f("pk_vehicle_intel_models")),
    )
    op.create_table(
        "vehicle_intel_trip_evaluations",
        sa.Column("trip_id", sa.Uuid(), nullable=False),
        sa.Column("vehicle_id", sa.Uuid(), nullable=False),
        sa.Column("model_version", sa.String(length=30), nullable=False),
        sa.Column("predicted_wh_per_km", sa.Double(), nullable=False),
        sa.Column("actual_wh_per_km", sa.Double(), nullable=False),
        sa.Column("error_wh_per_km", sa.Double(), nullable=False),
        sa.Column("basis", sa.String(length=20), nullable=False),
        sa.Column("confidence", sa.Double(), nullable=False),
        sa.Column("sample_trips", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["trip_id"],
            ["telemetry_trips.id"],
            name=op.f("fk_vehicle_intel_trip_evaluations_trip_id_telemetry_trips"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["vehicle_id"],
            ["vehicles.id"],
            name=op.f("fk_vehicle_intel_trip_evaluations_vehicle_id_vehicles"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("trip_id", name=op.f("pk_vehicle_intel_trip_evaluations")),
    )
    with op.batch_alter_table("vehicle_intel_trip_evaluations", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_vehicle_intel_trip_evaluations_vehicle_id"), ["vehicle_id"], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table("vehicle_intel_trip_evaluations", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_vehicle_intel_trip_evaluations_vehicle_id"))

    op.drop_table("vehicle_intel_trip_evaluations")
    op.drop_table("vehicle_intel_models")
