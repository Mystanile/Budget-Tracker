"""create accounts table

Revision ID: 471438f55be4
Revises:
Create Date: 2026-08-05 23:16:49.530858

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "471438f55be4"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the accounts table."""
    op.create_table(
        "accounts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("type", sa.String(20), nullable=False),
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
        # Constraints are named explicitly. SQLite can only alter a constraint
        # by rebuilding the whole table, and Alembic's batch mode needs a name
        # to target when it does that. An auto-named constraint is very hard to
        # change later.
        sa.UniqueConstraint("name", name="uq_accounts_name"),
        sa.CheckConstraint(
            "type IN ('chequing', 'savings', 'investment', 'credit_card')",
            name="ck_accounts_type",
        ),
    )


def downgrade() -> None:
    """Drop the accounts table."""
    op.drop_table("accounts")
