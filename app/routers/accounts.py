"""HTTP routes for accounts.

This layer only translates: request in, service call, response or error out.
No business logic lives here.
"""

from fastapi import APIRouter, HTTPException, status
from sqlalchemy.exc import IntegrityError

from app.dependencies import SessionDep
from app.schemas import AccountCreate, AccountRead, AccountUpdate
from app.services import accounts

router = APIRouter(prefix="/api/accounts", tags=["Accounts"])


@router.get("", response_model=list[AccountRead])
def list_accounts(session: SessionDep) -> list[AccountRead]:
    return accounts.list_all(session)


@router.post("", response_model=AccountRead, status_code=status.HTTP_201_CREATED)
def create_account(data: AccountCreate, session: SessionDep) -> AccountRead:
    try:
        return accounts.create(session, data)
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"An account named {data.name!r} already exists.",
        ) from exc


@router.get("/{account_id}", response_model=AccountRead)
def get_account(account_id: int, session: SessionDep) -> AccountRead:
    account = accounts.get(session, account_id)
    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No account with id {account_id}.",
        )
    return account


@router.patch("/{account_id}", response_model=AccountRead)
def update_account(account_id: int, data: AccountUpdate, session: SessionDep) -> AccountRead:
    try:
        account = accounts.update(session, account_id, data)
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Another account already has that name.",
        ) from exc

    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No account with id {account_id}.",
        )
    return account


@router.delete("/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_account(account_id: int, session: SessionDep) -> None:
    try:
        deleted = accounts.delete(session, account_id)
    except IntegrityError as exc:
        # The foreign key enabled in Task 6 doing its job: an account with
        # history cannot be removed. Without this, the client would see a 500.
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This account still has transactions. Deactivate it instead.",
        ) from exc

    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No account with id {account_id}.",
        )
