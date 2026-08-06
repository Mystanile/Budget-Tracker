"""create budgets table

Revision ID: fcce81e45d71
Revises: c020992a349d
Create Date: 2026-08-05 23:27:37.598686

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "fcce81e45d71"
down_revision: str | Sequence[str] | None = "c020992a349d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the budgets table.

    One row per category per month. No rollover: each month's limit stands on
    its own, and changing this month's limit never rewrites a past month.
    """
    op.create_table(
        "budgets",
        sa.Column("id", sa.Integer(), primary_key=True),
        # A budget without its category is meaningless, so it goes when the
        # category goes.
        sa.Column(
            "category_id",
            sa.Integer(),
            sa.ForeignKey(
                "categories.id",
                name="fk_budgets_category_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("month", sa.Integer(), nullable=False),
        sa.Column("limit_cents", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
        ),
        # The absence of a row means the category is untracked that month,
        # which is deliberately different from a limit of zero. This uniqueness
        # rule is what keeps that distinction meaningful.
        sa.UniqueConstraint(
            "category_id",
            "year",
            "month",
            name="uq_budgets_category_period",
        ),
        sa.CheckConstraint("month BETWEEN 1 AND 12", name="ck_budgets_month_range"),
        sa.CheckConstraint("limit_cents >= 0", name="ck_budgets_limit_non_negative"),
    )


def downgrade() -> None:
    """Drop the budgets table."""
    op.drop_table("budgets")
