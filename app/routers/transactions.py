"""HTTP routes for transactions.

Transfers are readable here but not writable. Creating one means writing two
rows atomically, and editing or deleting a single leg would leave the other
stranded — so those go through a dedicated endpoint built in Task 13.
"""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy.exc import IntegrityError

from app.dependencies import SessionDep
from app.schemas import (
    TransactionCreate,
    TransactionList,
    TransactionRead,
    TransactionType,
    TransactionUpdate,
)
from app.services import transactions
from app.services.transactions import TransferLegNotEditable

router = APIRouter(prefix="/api/transactions", tags=["Transactions"])

TRANSFER_LEG_MESSAGE = (
    "This transaction is one leg of a transfer. Editing or deleting a single "
    "leg would leave the other stranded. Use DELETE /api/transfers/"
    "{transfer_group_id} to remove the whole transfer, then create a "
    "replacement — transfers are not editable in place."
)


@router.get("", response_model=TransactionList)
def list_transactions(
    session: SessionDep,
    account_id: int | None = None,
    category_id: int | None = None,
    type: TransactionType | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> TransactionList:
    items, total = transactions.list_all(
        session,
        account_id=account_id,
        category_id=category_id,
        type=type,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )
    return TransactionList(total=total, limit=limit, offset=offset, items=items)


@router.post("", response_model=TransactionRead, status_code=status.HTTP_201_CREATED)
def create_transaction(data: TransactionCreate, session: SessionDep) -> TransactionRead:
    try:
        return transactions.create(session, data)
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="That account, category or goal does not exist.",
        ) from exc


@router.get("/{transaction_id}", response_model=TransactionRead)
def get_transaction(transaction_id: int, session: SessionDep) -> TransactionRead:
    transaction = transactions.get(session, transaction_id)
    if transaction is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No transaction with id {transaction_id}.",
        )
    return transaction


@router.patch("/{transaction_id}", response_model=TransactionRead)
def update_transaction(
    transaction_id: int,
    data: TransactionUpdate,
    session: SessionDep,
) -> TransactionRead:
    try:
        transaction = transactions.update(session, transaction_id, data)
    except TransferLegNotEditable as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=TRANSFER_LEG_MESSAGE,
        ) from exc
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                "The change was rejected by the database — most likely the "
                "amount's sign no longer matches the transaction type."
            ),
        ) from exc

    if transaction is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No transaction with id {transaction_id}.",
        )
    return transaction


@router.delete("/{transaction_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_transaction(transaction_id: int, session: SessionDep) -> None:
    try:
        deleted = transactions.delete(session, transaction_id)
    except TransferLegNotEditable as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=TRANSFER_LEG_MESSAGE,
        ) from exc

    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No transaction with id {transaction_id}.",
        )
