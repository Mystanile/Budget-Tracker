"""HTTP routes for transfers.

There is no PATCH. A transfer is two rows that must stay consistent, and
editing it in place means re-deriving both legs from a partial payload —
delete and recreate is simpler to reason about and impossible to half-apply.
"""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy.exc import IntegrityError

from app.dependencies import SessionDep
from app.schemas import TransferCreate, TransferList, TransferRead
from app.services import transfers
from app.services.transfers import MalformedTransferGroup

router = APIRouter(prefix="/api/transfers", tags=["Transfers"])


@router.get("", response_model=TransferList)
def list_transfers(
    session: SessionDep,
    account_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> TransferList:
    groups, total = transfers.list_groups(
        session,
        account_id=account_id,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )
    return TransferList(
        total=total,
        limit=limit,
        offset=offset,
        items=[TransferRead(**transfers.to_summary(legs)) for legs in groups],
    )


@router.post("", response_model=TransferRead, status_code=status.HTTP_201_CREATED)
def create_transfer(data: TransferCreate, session: SessionDep) -> TransferRead:
    try:
        legs = transfers.create(session, data)
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="One of those accounts, or that goal, does not exist.",
        ) from exc

    return TransferRead(**transfers.to_summary(legs))


@router.get("/{group_id}", response_model=TransferRead)
def get_transfer(group_id: str, session: SessionDep) -> TransferRead:
    legs = transfers.get_group(session, group_id)
    if legs is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No transfer with group id {group_id}.",
        )

    try:
        return TransferRead(**transfers.to_summary(legs))
    except MalformedTransferGroup as exc:
        # Should be unreachable: transfers are only ever written as a pair, and
        # single legs cannot be edited or deleted. Surfaced rather than hidden
        # so that if the invariant ever breaks, it is visible immediately.
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Transfer {group_id} is malformed: {exc}",
        ) from exc


@router.delete("/{group_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_transfer(group_id: str, session: SessionDep) -> None:
    """Delete both legs. Transfers are not editable — replace rather than edit."""
    if not transfers.delete_group(session, group_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No transfer with group id {group_id}.",
        )
