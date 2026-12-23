"""Delivery coordinates, checkout review and persistent simulator deadlines."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("lat", sa.Float()))
    op.add_column("users", sa.Column("lng", sa.Float()))
    op.create_check_constraint(
        "valid_destination",
        "users",
        "(lat IS NULL AND lng IS NULL) OR (lat IS NOT NULL AND lng IS NOT NULL "
        "AND lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180)",
    )
    op.create_table(
        "checkout_reviews",
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("snapshot", postgresql.JSONB(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("awaiting_reconfirmation", sa.Boolean(), nullable=False),
    )
    op.add_column("orders", sa.Column("eta_minutes", sa.Integer()))
    op.add_column("orders", sa.Column("next_transition_at", sa.DateTime(timezone=True)))
    op.create_index("ix_orders_next_transition_at", "orders", ["next_transition_at"])
    op.create_check_constraint(
        "valid_order_status",
        "orders",
        "status IN ('PLACED','ACCEPTED','PREPARING','OUT_FOR_DELIVERY','DELIVERED','CANCELLED')",
    )


def downgrade() -> None:
    op.drop_constraint("valid_order_status", "orders", type_="check")
    op.drop_index("ix_orders_next_transition_at", table_name="orders")
    op.drop_column("orders", "next_transition_at")
    op.drop_column("orders", "eta_minutes")
    op.drop_table("checkout_reviews")
    op.drop_constraint("valid_destination", "users", type_="check")
    op.drop_column("users", "lng")
    op.drop_column("users", "lat")
