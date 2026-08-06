"""HTTP routes for budget limits.

Storage only. Comparing limits against actual spending is Task 12.
"""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy.exc import IntegrityError

from app.dependencies import SessionDep
from app.schemas import BudgetCreate, BudgetRead, BudgetUpdate
from app.services import budgets

router = APIRouter(prefix="/api/budgets", tags=["Budgets"])


@router.get("", response_model=list[BudgetRead])
def list_budgets(
    session: SessionDep,
    year: int | None = None,
    month: Annotated[int | None, Query(ge=1, le=12)] = None,
) -> list[BudgetRead]:
    return budgets.list_all(session, year=year, month=month)


@router.post("", response_model=BudgetRead, status_code=status.HTTP_201_CREATED)
def create_budget(data: BudgetCreate, session: SessionDep) -> BudgetRead:
    try:
        return budgets.create(session, data)
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Category {data.category_id} already has a budget for "
                f"{data.year}-{data.month:02d}, or that category does not exist."
            ),
        ) from exc


@router.post(
    "/copy",
    response_model=list[BudgetRead],
    status_code=status.HTTP_201_CREATED,
    summary="Copy one month's limits into another",
)
def copy_budgets(
    session: SessionDep,
    from_year: int,
    from_month: Annotated[int, Query(ge=1, le=12)],
    to_year: int,
    to_month: Annotated[int, Query(ge=1, le=12)],
) -> list[BudgetRead]:
    """Categories already budgeted in the target month are left untouched."""
    return budgets.copy_month(session, from_year, from_month, to_year, to_month)


@router.get("/{budget_id}", response_model=BudgetRead)
def get_budget(budget_id: int, session: SessionDep) -> BudgetRead:
    budget = budgets.get(session, budget_id)
    if budget is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No budget with id {budget_id}.",
        )
    return budget


@router.patch("/{budget_id}", response_model=BudgetRead)
def update_budget(budget_id: int, data: BudgetUpdate, session: SessionDep) -> BudgetRead:
    budget = budgets.update(session, budget_id, data)
    if budget is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No budget with id {budget_id}.",
        )
    return budget


@router.delete("/{budget_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_budget(budget_id: int, session: SessionDep) -> None:
    if not budgets.delete(session, budget_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No budget with id {budget_id}.",
        )
