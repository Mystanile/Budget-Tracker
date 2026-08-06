"""Transaction business logic for everything except transfers.

A transfer is two rows that must be created, edited and deleted together, so it
gets its own dedicated handling in Task 13. Until then this module refuses to
touch a transfer leg rather than silently corrupting one: a half-edited
transfer would break the invariant that every group has exactly two legs
summing to zero.
"""

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Transaction
from app.schemas import TransactionCreate, TransactionUpdate


class TransferLegNotEditable(Exception):
    """Raised when a caller tries to change one leg of a transfer directly."""


def list_all(
    session: Session,
    account_id: int | None = None,
    category_id: int | None = None,
    type: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Transaction], int]:
    """Return a page of transactions and the total number matching the filters."""
    filters = []
    if account_id is not None:
        filters.append(Transaction.account_id == account_id)
    if category_id is not None:
        filters.append(Transaction.category_id == category_id)
    if type is not None:
        filters.append(Transaction.type == type)
    if date_from is not None:
        filters.append(Transaction.occurred_on >= date_from)
    if date_to is not None:
        filters.append(Transaction.occurred_on <= date_to)

    total = session.scalar(select(func.count()).select_from(Transaction).where(*filters)) or 0

    statement = (
        select(Transaction)
        .where(*filters)
        .order_by(Transaction.occurred_on.desc(), Transaction.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(session.scalars(statement).unique()), total


def get(session: Session, transaction_id: int) -> Transaction | None:
    return session.get(Transaction, transaction_id)


def create(session: Session, data: TransactionCreate) -> Transaction:
    transaction = Transaction(
        account_id=data.account_id,
        type=data.type,
        amount_cents=data.amount_cents,
        occurred_on=data.occurred_on,
        description=data.description,
        category_id=data.category_id,
        goal_id=data.goal_id,
    )
    session.add(transaction)
    session.commit()
    session.refresh(transaction)
    return transaction


def update(
    session: Session,
    transaction_id: int,
    data: TransactionUpdate,
) -> Transaction | None:
    transaction = session.get(Transaction, transaction_id)
    if transaction is None:
        return None
    if transaction.is_transfer_leg:
        raise TransferLegNotEditable(transaction.transfer_group_id)

    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(transaction, field, value)

    session.commit()
    session.refresh(transaction)
    return transaction


def delete(session: Session, transaction_id: int) -> bool:
    transaction = session.get(Transaction, transaction_id)
    if transaction is None:
        return False
    if transaction.is_transfer_leg:
        raise TransferLegNotEditable(transaction.transfer_group_id)

    session.delete(transaction)
    session.commit()
    return True
