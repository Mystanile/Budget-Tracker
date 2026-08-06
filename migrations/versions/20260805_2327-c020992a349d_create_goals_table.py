"""create goals table

Revision ID: c020992a349d
Revises: 7aff326cf66e
Create Date: 2026-08-05 23:27:32.445721

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c020992a349d"
down_revision: str | Sequence[str] | None = "7aff326cf66e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the goals table."""
    op.create_table(
        "goals",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("target_cents", sa.Integer(), nullable=False),
        sa.Column("target_date", sa.Date(), nullable=True),
        # Context only. Progress is the sum of transactions tagged with this
        # goal, never this account's balance — one account can hold several
        # goals. The UI uses this to show contributed progress next to the
        # account's actual balance.
        sa.Column(
            "account_id",
            sa.Integer(),
            sa.ForeignKey(
                "accounts.id",
                name="fk_goals_account_id",
                ondelete="SET NULL",
            ),
            nullable=True,
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("1"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("name", name="uq_goals_name"),
        sa.CheckConstraint("target_cents > 0", name="ck_goals_target_positive"),
    )


def downgrade() -> None:
    """Drop the goals table."""
    op.drop_table("goals")
