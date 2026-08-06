"""create categories table

Revision ID: 7aff326cf66e
Revises: 471438f55be4
Create Date: 2026-08-05 23:27:27.068176

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "7aff326cf66e"
down_revision: str | Sequence[str] | None = "471438f55be4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the categories table."""
    op.create_table(
        "categories",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        # Expense categories are the ones that carry monthly budget limits.
        # Income categories exist so money can be attributed to a source
        # ("salary", "side work") rather than appearing from nowhere.
        sa.Column("kind", sa.String(10), nullable=False),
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
        sa.UniqueConstraint("name", "kind", name="uq_categories_name_kind"),
        sa.CheckConstraint("kind IN ('expense', 'income')", name="ck_categories_kind"),
    )


def downgrade() -> None:
    """Drop the categories table."""
    op.drop_table("categories")
