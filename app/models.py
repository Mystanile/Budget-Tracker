"""SQLAlchemy ORM models.

These describe tables that Alembic has already created — they do not create
anything themselves. The migrations are the source of truth for the schema;
these classes are how Python reads and writes it. If the two disagree, you get
errors at runtime, so they are kept in step by hand.
"""

from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

ACCOUNT_TYPES = ("chequing", "savings", "investment", "credit_card")

# Asset vs. liability is derived from the type rather than stored, so the two
# can never contradict each other.
LIABILITY_TYPES = frozenset({"credit_card"})

TRANSACTION_TYPES = ("income", "expense", "refund", "transfer", "adjustment")

# Types that count toward a budget. Transfers move money between your own
# accounts and adjustments reconcile a balance — neither is spending.
#
# A refund is money returning from a purchase, so it reduces spend rather than
# counting as income. Every query that measures spending must use this set, not
# a hard-coded "expense" — missing the refunds would silently overstate it.
BUDGETED_TYPES = frozenset({"expense", "refund"})

# Types that may carry a category at all.
CATEGORISED_TYPES = frozenset({"income", "expense", "refund"})


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (
        UniqueConstraint("name", name="uq_accounts_name"),
        CheckConstraint(
            "type IN ('chequing', 'savings', 'investment', 'credit_card')",
            name="ck_accounts_type",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    type: Mapped[str] = mapped_column(String(20))
    is_active: Mapped[bool] = mapped_column(Boolean(), server_default=text("1"))
    created_at: Mapped[datetime] = mapped_column(DateTime(), server_default=func.now())

    @property
    def is_liability(self) -> bool:
        """Whether money in this account is owed rather than owned.

        A credit card's balance is negative: it reduces net worth. Everything
        else adds to it.
        """
        return self.type in LIABILITY_TYPES

    def __repr__(self) -> str:
        return f"<Account id={self.id} name={self.name!r} type={self.type!r}>"


class Category(Base):
    __tablename__ = "categories"
    __table_args__ = (
        UniqueConstraint("name", "kind", name="uq_categories_name_kind"),
        CheckConstraint("kind IN ('expense', 'income')", name="ck_categories_kind"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    # Only expense categories carry budget limits.
    kind: Mapped[str] = mapped_column(String(10))
    is_active: Mapped[bool] = mapped_column(Boolean(), server_default=text("1"))
    created_at: Mapped[datetime] = mapped_column(DateTime(), server_default=func.now())

    def __repr__(self) -> str:
        return f"<Category id={self.id} name={self.name!r} kind={self.kind!r}>"


class Goal(Base):
    __tablename__ = "goals"
    __table_args__ = (
        UniqueConstraint("name", name="uq_goals_name"),
        CheckConstraint("target_cents > 0", name="ck_goals_target_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    target_cents: Mapped[int] = mapped_column(Integer())
    target_date: Mapped[date | None] = mapped_column(Date())
    # Context only — progress comes from tagged transactions, never from this
    # account's balance, because one account can hold several goals.
    account_id: Mapped[int | None] = mapped_column(
        ForeignKey("accounts.id", name="fk_goals_account_id", ondelete="SET NULL")
    )
    is_active: Mapped[bool] = mapped_column(Boolean(), server_default=text("1"))
    created_at: Mapped[datetime] = mapped_column(DateTime(), server_default=func.now())

    account: Mapped[Account | None] = relationship(lazy="joined")

    def __repr__(self) -> str:
        return f"<Goal id={self.id} name={self.name!r} target={self.target_cents}>"


class Budget(Base):
    __tablename__ = "budgets"
    __table_args__ = (
        UniqueConstraint("category_id", "year", "month", name="uq_budgets_category_period"),
        CheckConstraint("month BETWEEN 1 AND 12", name="ck_budgets_month_range"),
        CheckConstraint("limit_cents >= 0", name="ck_budgets_limit_non_negative"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    category_id: Mapped[int] = mapped_column(
        ForeignKey("categories.id", name="fk_budgets_category_id", ondelete="CASCADE")
    )
    year: Mapped[int] = mapped_column(Integer())
    month: Mapped[int] = mapped_column(Integer())
    limit_cents: Mapped[int] = mapped_column(Integer())
    created_at: Mapped[datetime] = mapped_column(DateTime(), server_default=func.now())

    category: Mapped[Category] = relationship(lazy="joined")

    def __repr__(self) -> str:
        return f"<Budget id={self.id} category_id={self.category_id} {self.year}-{self.month:02d}>"


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        CheckConstraint(
            "type IN ('income', 'expense', 'refund', 'transfer', 'adjustment')",
            name="ck_transactions_type",
        ),
        CheckConstraint("amount_cents != 0", name="ck_transactions_amount_non_zero"),
        CheckConstraint(
            "(type = 'expense' AND amount_cents < 0)"
            " OR (type IN ('income', 'refund') AND amount_cents > 0)"
            " OR type IN ('transfer', 'adjustment')",
            name="ck_transactions_amount_sign",
        ),
        CheckConstraint(
            "(type = 'transfer' AND transfer_group_id IS NOT NULL)"
            " OR (type != 'transfer' AND transfer_group_id IS NULL)",
            name="ck_transactions_transfer_group",
        ),
        CheckConstraint(
            "type IN ('income', 'expense', 'refund') OR category_id IS NULL",
            name="ck_transactions_category_applies",
        ),
        # These must be declared here as well as in the migration. Without
        # them, `alembic revision --autogenerate` sees indexes in the database
        # that the models do not mention and writes a migration dropping them.
        Index("ix_transactions_account_occurred_on", "account_id", "occurred_on"),
        Index("ix_transactions_category_occurred_on", "category_id", "occurred_on"),
        Index("ix_transactions_transfer_group_id", "transfer_group_id"),
        Index("ix_transactions_goal_id", "goal_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id", name="fk_transactions_account_id")
    )
    type: Mapped[str] = mapped_column(String(20))
    # Signed, in cents. An account's balance is SUM(amount_cents).
    amount_cents: Mapped[int] = mapped_column(Integer())
    occurred_on: Mapped[date] = mapped_column(Date())
    description: Mapped[str | None] = mapped_column(String(200))
    category_id: Mapped[int | None] = mapped_column(
        ForeignKey("categories.id", name="fk_transactions_category_id")
    )
    goal_id: Mapped[int | None] = mapped_column(
        ForeignKey("goals.id", name="fk_transactions_goal_id", ondelete="SET NULL")
    )
    # Shared by the two legs of a transfer; null on everything else.
    transfer_group_id: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(DateTime(), server_default=func.now())

    # lazy="joined" pulls these in with the same query. Without it, listing 50
    # transactions would fire 150 extra queries to fetch their names.
    account: Mapped[Account] = relationship(lazy="joined")
    category: Mapped[Category | None] = relationship(lazy="joined")
    goal: Mapped[Goal | None] = relationship(lazy="joined", foreign_keys=[goal_id])

    @property
    def is_transfer_leg(self) -> bool:
        return self.transfer_group_id is not None

    @property
    def account_name(self) -> str | None:
        return self.account.name if self.account else None

    @property
    def category_name(self) -> str | None:
        return self.category.name if self.category else None

    @property
    def goal_name(self) -> str | None:
        return self.goal.name if self.goal else None

    @property
    def counts_toward_budget(self) -> bool:
        return self.type in BUDGETED_TYPES

    def __repr__(self) -> str:
        return f"<Transaction id={self.id} type={self.type!r} amount={self.amount_cents}>"


__all__ = ["Account", "Base", "Budget", "Category", "Goal", "Transaction"]
