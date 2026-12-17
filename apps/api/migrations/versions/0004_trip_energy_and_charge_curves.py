"""trip energy and DC charge curve points; replays the TeslaMate import to fill them

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-17
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "telemetry_charge_curve_points",
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("soc_pct", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("power_kw", sa.Double(), nullable=False),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["telemetry_charging_sessions.id"],
            name="fk_charge_curve_points_session",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "session_id", "soc_pct", name=op.f("pk_telemetry_charge_curve_points")
        ),
    )
    with op.batch_alter_table("telemetry_trips", schema=None) as batch_op:
        batch_op.add_column(sa.Column("energy_used_kwh", sa.Double(), nullable=True))

    # Replay the whole import so existing trips get energy and sessions get curve points
    # (upserts keep row ids; batches stay small).
    op.execute("DELETE FROM telemetry_import_cursors")


def downgrade() -> None:
    with op.batch_alter_table("telemetry_trips", schema=None) as batch_op:
        batch_op.drop_column("energy_used_kwh")

    op.drop_table("telemetry_charge_curve_points")
