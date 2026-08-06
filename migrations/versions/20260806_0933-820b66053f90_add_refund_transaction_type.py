"""add refund transaction type

Revision ID: 820b66053f90
Revises: f5eaf1bbc44c
Create Date: 2026-08-06 09:33:00.000000

A refund is money coming back from a previous purchase — returning something to
a shop. It is not income, because it is not new money, and it must reduce the
spend recorded against its category rather than inflate earnings.

Three check constraints have to widen to allow it: the list of valid types, the
sign rule (a refund is positive, like income), and which types may carry a
category.

SQLite cannot alter a constraint, so this rebuilds the table via Alembic's
batch mode. Note the `copy_from` argument: SQLAlchemy's SQLite dialect does not
reflect CHECK constraints, so without an explicit table definition the rebuild
would quietly drop every check on this table.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "820b66053f90"
down_revision: str | Sequence[str] | None = "f5eaf1bbc44c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


OLD_TYPE_CHECK = "type IN ('income', 'expense', 'transfer', 'adjustment')"
NEW_TYPE_CHECK = "type IN ('income', 'expense', 'refund', 'transfer', 'adjustment')"

OLD_SIGN_CHECK = (
    "(type = 'expense' AND amount_cents < 0)"
    " OR (type = 'income' AND amount_cents > 0)"
    " OR type IN ('transfer', 'adjustment')"
)
NEW_SIGN_CHECK = (
    "(type = 'expense' AND amount_cents < 0)"
    " OR (type IN ('income', 'refund') AND amount_cents > 0)"
    " OR type IN ('transfer', 'adjustment')"
)

OLD_CATEGORY_CHECK = "type IN ('income', 'expense') OR category_id IS NULL"
NEW_CATEGORY_CHECK = "type IN ('income', 'expense', 'refund') OR category_id IS NULL"


def _transactions_table(
    type_check: str,
    sign_check: str,
    category_check: str,
) -> sa.Table:
    """The full table definition, so batch mode has something to rebuild from.

    Migrations are snapshots, so this deliberately repeats the schema rather
    than importing the ORM models — the models will keep changing, and this
    migration must always mean what it meant on the day it was written.
    """
    return sa.Table(
        "transactions",
        sa.MetaData(),
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "account_id",
            sa.Integer(),
            sa.ForeignKey("accounts.id", name="fk_transactions_account_id"),
            nullable=False,
        ),
        sa.Column("type", sa.String(20), nullable=False),
        sa.Column("amount_cents", sa.Integer(), nullable=False),
        sa.Column("occurred_on", sa.Date(), nullable=False),
        sa.Column("description", sa.String(200), nullable=True),
        sa.Column(
            "category_id",
            sa.Integer(),
            sa.ForeignKey("categories.id", name="fk_transactions_category_id"),
            nullable=True,
        ),
        sa.Column(
            "goal_id",
            sa.Integer(),
            sa.ForeignKey("goals.id", name="fk_transactions_goal_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("transfer_group_id", sa.String(36), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(type_check, name="ck_transactions_type"),
        sa.CheckConstraint("amount_cents != 0", name="ck_transactions_amount_non_zero"),
        sa.CheckConstraint(sign_check, name="ck_transactions_amount_sign"),
        sa.CheckConstraint(
            "(type = 'transfer' AND transfer_group_id IS NOT NULL)"
            " OR (type != 'transfer' AND transfer_group_id IS NULL)",
            name="ck_transactions_transfer_group",
        ),
        sa.CheckConstraint(category_check, name="ck_transactions_category_applies"),
        sa.Index("ix_transactions_account_occurred_on", "account_id", "occurred_on"),
        sa.Index("ix_transactions_category_occurred_on", "category_id", "occurred_on"),
        sa.Index("ix_transactions_transfer_group_id", "transfer_group_id"),
        sa.Index("ix_transactions_goal_id", "goal_id"),
    )


def _swap_checks(
    copy_from: sa.Table, type_check: str, sign_check: str, category_check: str
) -> None:
    with op.batch_alter_table("transactions", copy_from=copy_from) as batch_op:
        batch_op.drop_constraint("ck_transactions_type", type_="check")
        batch_op.drop_constraint("ck_transactions_amount_sign", type_="check")
        batch_op.drop_constraint("ck_transactions_category_applies", type_="check")

        batch_op.create_check_constraint("ck_transactions_type", type_check)
        batch_op.create_check_constraint("ck_transactions_amount_sign", sign_check)
        batch_op.create_check_constraint("ck_transactions_category_applies", category_check)


def upgrade() -> None:
    """Widen the constraints to allow refunds."""
    _swap_checks(
        _transactions_table(OLD_TYPE_CHECK, OLD_SIGN_CHECK, OLD_CATEGORY_CHECK),
        NEW_TYPE_CHECK,
        NEW_SIGN_CHECK,
        NEW_CATEGORY_CHECK,
    )


def downgrade() -> None:
    """Narrow them again.

    Any refund rows would violate the restored constraint, so they are removed
    first. That is data loss, which is why downgrades get tested.
    """
    op.execute("DELETE FROM transactions WHERE type = 'refund'")
    _swap_checks(
        _transactions_table(NEW_TYPE_CHECK, NEW_SIGN_CHECK, NEW_CATEGORY_CHECK),
        OLD_TYPE_CHECK,
        OLD_SIGN_CHECK,
        OLD_CATEGORY_CHECK,
    )
