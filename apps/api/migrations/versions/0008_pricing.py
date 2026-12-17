"""pricing: user charging cards and versioned tariffs

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-17
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "pricing_cards",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("label", sa.String(length=100), nullable=False),
        sa.Column("provider", sa.String(length=100), nullable=True),
        sa.Column(
            "kind",
            sa.Enum(
                "RFID",
                "APP",
                "DIRECT",
                "PLUG_AND_CHARGE",
                name="cardkind",
                native_enum=False,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("monthly_fee", sa.Numeric(precision=10, scale=4), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name=op.f("fk_pricing_cards_owner_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pricing_cards")),
    )
    with op.batch_alter_table("pricing_cards", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_pricing_cards_owner_id"), ["owner_id"], unique=False)

    op.create_table(
        "pricing_tariffs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("card_id", sa.Uuid(), nullable=False),
        sa.Column("operator_match", sa.String(length=100), nullable=True),
        sa.Column("country", sa.String(length=2), nullable=True),
        sa.Column(
            "current", sa.Enum("AC", "DC", "ANY", name="current", native_enum=False), nullable=False
        ),
        sa.Column("price_per_kwh", sa.Numeric(precision=10, scale=4), nullable=False),
        sa.Column("session_fee", sa.Numeric(precision=10, scale=4), nullable=False),
        sa.Column("blocking_fee_per_min", sa.Numeric(precision=10, scale=4), nullable=False),
        sa.Column("blocking_grace_min", sa.Integer(), nullable=False),
        sa.Column("blocking_fee_cap", sa.Numeric(precision=10, scale=4), nullable=True),
        sa.Column("timezone", sa.String(length=50), nullable=False),
        sa.Column("time_prices", sa.JSON(), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["card_id"],
            ["pricing_cards.id"],
            name=op.f("fk_pricing_tariffs_card_id_pricing_cards"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pricing_tariffs")),
    )
    with op.batch_alter_table("pricing_tariffs", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_pricing_tariffs_card_id"), ["card_id"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("pricing_tariffs", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_pricing_tariffs_card_id"))

    op.drop_table("pricing_tariffs")
    with op.batch_alter_table("pricing_cards", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_pricing_cards_owner_id"))

    op.drop_table("pricing_cards")
