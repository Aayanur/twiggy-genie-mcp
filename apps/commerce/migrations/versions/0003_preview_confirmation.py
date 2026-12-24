"""Bind checkout to a specific user review, including when two cart totals match."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Existing reviews have no client-held ID and must be previewed again.
    op.add_column(
        "checkout_reviews",
        sa.Column(
            "confirmation_id",
            sa.Uuid(),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
    )
    op.alter_column("checkout_reviews", "confirmation_id", server_default=None)
    op.create_unique_constraint("uq_review_confirmation", "checkout_reviews", ["confirmation_id"])


def downgrade() -> None:
    op.drop_constraint("uq_review_confirmation", "checkout_reviews", type_="unique")
    op.drop_column("checkout_reviews", "confirmation_id")
