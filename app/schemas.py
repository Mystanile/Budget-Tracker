"""Pydantic schemas — the shapes that cross the HTTP boundary.

Separate from the ORM models on purpose. A model describes a database row; a
schema describes what a client may send and what it gets back. Those are
genuinely different: a client never supplies an id, and should never be able to
set created_at.
"""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

# Literal rather than str: FastAPI rejects anything else automatically and
# lists the valid values in the generated API docs.
AccountType = Literal["chequing", "savings", "investment", "credit_card"]
CategoryKind = Literal["expense", "income"]

# Every type a transaction can have when read back.
TransactionType = Literal["income", "expense", "transfer", "adjustment"]

# What this API accepts directly. Transfers are excluded on purpose: one is two
# rows that must be written together, so it needs its own endpoint rather than
# a generic create that could leave half a transfer behind.
WritableTransactionType = Literal["income", "expense", "adjustment"]


class ORMModel(BaseModel):
    """Base for anything read out of the database."""

    # Lets Pydantic build itself from an ORM object rather than a dict.
    model_config = ConfigDict(from_attributes=True)


# --------------------------------------------------------------------------
# Accounts
# --------------------------------------------------------------------------


class AccountCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    type: AccountType


class AccountUpdate(BaseModel):
    """Every field optional because this backs a PATCH: the client sends only
    what it wants changed, and anything omitted is left alone."""

    name: str | None = Field(default=None, min_length=1, max_length=100)
    type: AccountType | None = None
    is_active: bool | None = None


class AccountRead(ORMModel):
    id: int
    name: str
    type: AccountType
    is_active: bool
    created_at: datetime
    # Read from the model's property, not from a column.
    is_liability: bool


# --------------------------------------------------------------------------
# Categories
# --------------------------------------------------------------------------


class CategoryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    kind: CategoryKind


class CategoryUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    kind: CategoryKind | None = None
    is_active: bool | None = None


class CategoryRead(ORMModel):
    id: int
    name: str
    kind: CategoryKind
    is_active: bool
    created_at: datetime


# --------------------------------------------------------------------------
# Goals
# --------------------------------------------------------------------------


class GoalCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    target_cents: int = Field(gt=0, description="Target amount in cents.")
    target_date: date | None = None
    account_id: int | None = Field(
        default=None,
        description="Optional. For display only — progress comes from tagged transactions.",
    )


class GoalUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    target_cents: int | None = Field(default=None, gt=0)
    target_date: date | None = None
    account_id: int | None = None
    is_active: bool | None = None


class GoalRead(ORMModel):
    id: int
    name: str
    target_cents: int
    target_date: date | None
    account_id: int | None
    is_active: bool
    created_at: datetime


# --------------------------------------------------------------------------
# Budgets
# --------------------------------------------------------------------------


class BudgetCreate(BaseModel):
    category_id: int
    year: int = Field(ge=1970, le=9999)
    month: int = Field(ge=1, le=12)
    limit_cents: int = Field(ge=0, description="Monthly limit in cents.")


class BudgetUpdate(BaseModel):
    limit_cents: int | None = Field(default=None, ge=0)


class BudgetRead(ORMModel):
    id: int
    category_id: int
    year: int
    month: int
    limit_cents: int
    created_at: datetime


# --------------------------------------------------------------------------
# Transactions
# --------------------------------------------------------------------------


class TransactionCreate(BaseModel):
    """A single transaction that is not part of a transfer.

    Amounts are signed, matching how they are stored: expenses negative,
    income positive. Adjustments may go either way.
    """

    account_id: int
    type: WritableTransactionType
    amount_cents: int
    occurred_on: date
    description: str | None = Field(default=None, max_length=200)
    category_id: int | None = None
    goal_id: int | None = None

    @model_validator(mode="after")
    def check_consistency(self) -> "TransactionCreate":
        if self.amount_cents == 0:
            raise ValueError("amount_cents cannot be zero")
        if self.type == "expense" and self.amount_cents > 0:
            raise ValueError("an expense must be negative (money leaving)")
        if self.type == "income" and self.amount_cents < 0:
            raise ValueError("income must be positive (money arriving)")
        if self.type == "adjustment" and self.category_id is not None:
            raise ValueError("adjustments are not spending, so they take no category")
        return self


class TransactionUpdate(BaseModel):
    """Partial edit of a non-transfer transaction.

    Type is not editable: switching between income and expense would flip the
    required sign, and the combination is easier to reason about as a delete
    and re-create.
    """

    amount_cents: int | None = None
    occurred_on: date | None = None
    description: str | None = Field(default=None, max_length=200)
    category_id: int | None = None
    goal_id: int | None = None


class TransactionRead(ORMModel):
    id: int
    account_id: int
    type: TransactionType
    amount_cents: int
    occurred_on: date
    description: str | None
    category_id: int | None
    goal_id: int | None
    transfer_group_id: str | None
    created_at: datetime

    # Read from properties on the model, so a ledger view can render names
    # without a second round of lookups.
    account_name: str | None
    category_name: str | None
    goal_name: str | None


class TransactionList(BaseModel):
    """A page of transactions plus what it took to get there."""

    total: int
    limit: int
    offset: int
    items: list[TransactionRead]
