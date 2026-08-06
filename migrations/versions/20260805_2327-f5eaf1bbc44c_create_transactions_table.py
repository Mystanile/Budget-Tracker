"""create transactions table

Revision ID: f5eaf1bbc44c
Revises: fcce81e45d71
Create Date: 2026-08-05 23:27:42.521329

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f5eaf1bbc44c"
down_revision: str | Sequence[str] | None = "fcce81e45d71"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the transactions table.

    The single source of truth for every balance in the app. An account's
    balance is SUM(amount_cents) over its rows — there is no stored balance
    anywhere, so nothing can drift out of agreement with this table.
    """
    op.create_table(
        "transactions",
        sa.Column("id", sa.Integer(), primary_key=True),
        # No ondelete: deleting an account that still has transactions must
        # fail loudly rather than orphan or silently erase its history.
        sa.Column(
            "account_id",
            sa.Integer(),
            sa.ForeignKey("accounts.id", name="fk_transactions_account_id"),
            nullable=False,
        ),
        sa.Column("type", sa.String(20), nullable=False),
        # Signed, in cents. Never a float.
        sa.Column("amount_cents", sa.Integer(), nullable=False),
        # When the money actually moved, which is not when the row was written.
        # Named occurred_on rather than "date" to avoid colliding with SQL's
        # date() function in raw queries.
        sa.Column("occurred_on", sa.Date(), nullable=False),
        sa.Column("description", sa.String(200), nullable=True),
        sa.Column(
            "category_id",
            sa.Integer(),
            sa.ForeignKey("categories.id", name="fk_transactions_category_id"),
            nullable=True,
        ),
        # Deleting a goal must not erase the transfer that funded it — the
        # money still moved, it just stops counting toward a goal.
        sa.Column(
            "goal_id",
            sa.Integer(),
            sa.ForeignKey(
                "goals.id",
                name="fk_transactions_goal_id",
                ondelete="SET NULL",
            ),
            nullable=True,
        ),
        # Shared by the two legs of a transfer. A UUID rather than a sequence
        # so the application can mint one before either row is written.
        sa.Column("transfer_group_id", sa.String(36), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "type IN ('income', 'expense', 'transfer', 'adjustment')",
            name="ck_transactions_type",
        ),
        # A zero-value transaction is always a mistake.
        sa.CheckConstraint("amount_cents != 0", name="ck_transactions_amount_non_zero"),
        # The sign convention is enforced by the database, not by convention.
        # Transfers and adjustments may go either way; expenses and income
        # may not.
        sa.CheckConstraint(
            "(type = 'expense' AND amount_cents < 0)"
            " OR (type = 'income' AND amount_cents > 0)"
            " OR type IN ('transfer', 'adjustment')",
            name="ck_transactions_amount_sign",
        ),
        # A transfer always has a group; nothing else ever does.
        sa.CheckConstraint(
            "(type = 'transfer' AND transfer_group_id IS NOT NULL)"
            " OR (type != 'transfer' AND transfer_group_id IS NULL)",
            name="ck_transactions_transfer_group",
        ),
        # Only income and expenses are categorised. Transfers and adjustments
        # are movements, not spending, so they must not carry a category.
        sa.CheckConstraint(
            "type IN ('income', 'expense') OR category_id IS NULL",
            name="ck_transactions_category_applies",
        ),
    )

    # Balance and ledger queries: everything for one account, in date order.
    op.create_index(
        "ix_transactions_account_occurred_on",
        "transactions",
        ["account_id", "occurred_on"],
    )
    # Budget math: spend per category within a month.
    op.create_index(
        "ix_transactions_category_occurred_on",
        "transactions",
        ["category_id", "occurred_on"],
    )
    # Finding the sibling leg of a transfer.
    op.create_index(
        "ix_transactions_transfer_group_id",
        "transactions",
        ["transfer_group_id"],
    )
    # Goal progress.
    op.create_index("ix_transactions_goal_id", "transactions", ["goal_id"])


def downgrade() -> None:
    """Drop the transactions table."""
    op.drop_index("ix_transactions_goal_id", table_name="transactions")
    op.drop_index("ix_transactions_transfer_group_id", table_name="transactions")
    op.drop_index("ix_transactions_category_occurred_on", table_name="transactions")
    op.drop_index("ix_transactions_account_occurred_on", table_name="transactions")
    op.drop_table("transactions")
