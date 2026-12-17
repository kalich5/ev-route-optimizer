"""stations (normalized, any provider) and status change events

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-17
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "stations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("source_system", sa.String(length=20), nullable=False),
        sa.Column("source_entity_id", sa.String(length=64), nullable=False),
        sa.Column("sync_scope", sa.String(length=20), nullable=False),
        sa.Column("name", sa.String(length=300), nullable=False),
        sa.Column("operator", sa.String(length=200), nullable=True),
        sa.Column("address", sa.String(length=300), nullable=True),
        sa.Column("country_code", sa.String(length=2), nullable=True),
        sa.Column("lat", sa.Double(), nullable=False),
        sa.Column("lon", sa.Double(), nullable=False),
        sa.Column("max_power_kw", sa.Double(), nullable=True),
        sa.Column("has_dc", sa.Boolean(), nullable=False),
        sa.Column("connectors", sa.JSON(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "AVAILABLE",
                "OCCUPIED",
                "CHARGING",
                "OFFLINE",
                "UNKNOWN",
                "OUT_OF_ORDER",
                name="stationstatus",
                native_enum=False,
            ),
            nullable=False,
        ),
        sa.Column("source_status", sa.String(length=100), nullable=True),
        sa.Column("status_since", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status_observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("data_provider", sa.String(length=200), nullable=True),
        sa.Column("licence", sa.String(length=300), nullable=True),
        sa.Column("source_timestamp", sa.DateTime(timezone=True), nullable=True),
        sa.Column("imported_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_stations")),
        sa.UniqueConstraint(
            "source_system", "source_entity_id", name=op.f("uq_stations_source_system")
        ),
    )
    with op.batch_alter_table("stations", schema=None) as batch_op:
        batch_op.create_index("ix_stations_lat_lon", ["lat", "lon"], unique=False)

    op.create_table(
        "station_status_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("station_id", sa.Uuid(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "AVAILABLE",
                "OCCUPIED",
                "CHARGING",
                "OFFLINE",
                "UNKNOWN",
                "OUT_OF_ORDER",
                name="stationstatus",
                native_enum=False,
            ),
            nullable=False,
        ),
        sa.Column("source_system", sa.String(length=20), nullable=False),
        sa.Column("source_status", sa.String(length=100), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["station_id"],
            ["stations.id"],
            name=op.f("fk_station_status_events_station_id_stations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_station_status_events")),
    )
    with op.batch_alter_table("station_status_events", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_station_status_events_station_id"), ["station_id"], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table("station_status_events", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_station_status_events_station_id"))

    op.drop_table("station_status_events")
    with op.batch_alter_table("stations", schema=None) as batch_op:
        batch_op.drop_index("ix_stations_lat_lon")

    op.drop_table("stations")
