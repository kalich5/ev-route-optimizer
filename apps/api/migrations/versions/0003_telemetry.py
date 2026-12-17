"""telemetry: TeslaMate links, import cursors, trips, charging sessions, live state

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-17
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "telemetry_import_cursors",
        sa.Column("source_system", sa.String(length=20), nullable=False),
        sa.Column("entity", sa.String(length=30), nullable=False),
        sa.Column("source_car_id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("last_source_id", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint(
            "source_system", "entity", "source_car_id", name=op.f("pk_telemetry_import_cursors")
        ),
    )
    op.create_table(
        "telemetry_charging_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("vehicle_id", sa.Uuid(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("energy_added_kwh", sa.Double(), nullable=True),
        sa.Column("energy_used_kwh", sa.Double(), nullable=True),
        sa.Column("start_soc_pct", sa.Integer(), nullable=True),
        sa.Column("end_soc_pct", sa.Integer(), nullable=True),
        sa.Column("duration_s", sa.Integer(), nullable=True),
        sa.Column("outside_temp_avg_c", sa.Double(), nullable=True),
        sa.Column("latitude", sa.Double(), nullable=True),
        sa.Column("longitude", sa.Double(), nullable=True),
        sa.Column("source_system", sa.String(length=20), nullable=False),
        sa.Column("source_entity_id", sa.String(length=64), nullable=False),
        sa.Column("source_timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("imported_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "quality",
            sa.Enum("VALID", "SUSPICIOUS", "INVALID", name="quality", native_enum=False, length=12),
            nullable=False,
        ),
        sa.Column("quality_reason", sa.String(length=300), nullable=True),
        sa.ForeignKeyConstraint(
            ["vehicle_id"],
            ["vehicles.id"],
            name=op.f("fk_telemetry_charging_sessions_vehicle_id_vehicles"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_telemetry_charging_sessions")),
        sa.UniqueConstraint(
            "source_system",
            "source_entity_id",
            name=op.f("uq_telemetry_charging_sessions_source_system"),
        ),
    )
    with op.batch_alter_table("telemetry_charging_sessions", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_telemetry_charging_sessions_vehicle_id"), ["vehicle_id"], unique=False
        )

    op.create_table(
        "telemetry_live_state",
        sa.Column("vehicle_id", sa.Uuid(), nullable=False),
        sa.Column("source_system", sa.String(length=20), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("state", sa.String(length=30), nullable=True),
        sa.Column("charging_state", sa.String(length=30), nullable=True),
        sa.Column("plugged_in", sa.Boolean(), nullable=True),
        sa.Column("soc_pct", sa.Integer(), nullable=True),
        sa.Column("usable_soc_pct", sa.Integer(), nullable=True),
        sa.Column("est_range_m", sa.Double(), nullable=True),
        sa.Column("rated_range_m", sa.Double(), nullable=True),
        sa.Column("latitude", sa.Double(), nullable=True),
        sa.Column("longitude", sa.Double(), nullable=True),
        sa.Column("speed_mps", sa.Double(), nullable=True),
        sa.Column("power_kw", sa.Double(), nullable=True),
        sa.Column("charger_power_kw", sa.Double(), nullable=True),
        sa.Column("odometer_m", sa.Double(), nullable=True),
        sa.Column("outside_temp_c", sa.Double(), nullable=True),
        sa.Column("inside_temp_c", sa.Double(), nullable=True),
        sa.ForeignKeyConstraint(
            ["vehicle_id"],
            ["vehicles.id"],
            name=op.f("fk_telemetry_live_state_vehicle_id_vehicles"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("vehicle_id", name=op.f("pk_telemetry_live_state")),
    )
    op.create_table(
        "telemetry_teslamate_links",
        sa.Column("teslamate_car_id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("vehicle_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["vehicle_id"],
            ["vehicles.id"],
            name=op.f("fk_telemetry_teslamate_links_vehicle_id_vehicles"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("teslamate_car_id", name=op.f("pk_telemetry_teslamate_links")),
        sa.UniqueConstraint("vehicle_id", name=op.f("uq_telemetry_teslamate_links_vehicle_id")),
    )
    op.create_table(
        "telemetry_trips",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("vehicle_id", sa.Uuid(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("distance_m", sa.Double(), nullable=True),
        sa.Column("duration_s", sa.Integer(), nullable=True),
        sa.Column("start_odometer_m", sa.Double(), nullable=True),
        sa.Column("end_odometer_m", sa.Double(), nullable=True),
        sa.Column("start_soc_pct", sa.Integer(), nullable=True),
        sa.Column("end_soc_pct", sa.Integer(), nullable=True),
        sa.Column("start_rated_range_m", sa.Double(), nullable=True),
        sa.Column("end_rated_range_m", sa.Double(), nullable=True),
        sa.Column("outside_temp_avg_c", sa.Double(), nullable=True),
        sa.Column("inside_temp_avg_c", sa.Double(), nullable=True),
        sa.Column("speed_max_mps", sa.Double(), nullable=True),
        sa.Column("ascent_m", sa.Integer(), nullable=True),
        sa.Column("descent_m", sa.Integer(), nullable=True),
        sa.Column("source_system", sa.String(length=20), nullable=False),
        sa.Column("source_entity_id", sa.String(length=64), nullable=False),
        sa.Column("source_timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("imported_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "quality",
            sa.Enum("VALID", "SUSPICIOUS", "INVALID", name="quality", native_enum=False, length=12),
            nullable=False,
        ),
        sa.Column("quality_reason", sa.String(length=300), nullable=True),
        sa.ForeignKeyConstraint(
            ["vehicle_id"],
            ["vehicles.id"],
            name=op.f("fk_telemetry_trips_vehicle_id_vehicles"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_telemetry_trips")),
        sa.UniqueConstraint(
            "source_system", "source_entity_id", name=op.f("uq_telemetry_trips_source_system")
        ),
    )
    with op.batch_alter_table("telemetry_trips", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_telemetry_trips_vehicle_id"), ["vehicle_id"], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table("telemetry_trips", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_telemetry_trips_vehicle_id"))

    op.drop_table("telemetry_trips")
    op.drop_table("telemetry_teslamate_links")
    op.drop_table("telemetry_live_state")
    with op.batch_alter_table("telemetry_charging_sessions", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_telemetry_charging_sessions_vehicle_id"))

    op.drop_table("telemetry_charging_sessions")
    op.drop_table("telemetry_import_cursors")
