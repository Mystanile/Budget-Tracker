"""Read-only reporting endpoints."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from app.dependencies import SessionDep
from app.schemas import GoalProgress, MonthlyBudgetReport
from app.services import reporting

router = APIRouter(prefix="/api/reports", tags=["Reports"])


@router.get("/budget", response_model=MonthlyBudgetReport)
def budget_report(
    session: SessionDep,
    year: Annotated[int, Query(ge=1970, le=9999)],
    month: Annotated[int, Query(ge=1, le=12)],
) -> MonthlyBudgetReport:
    """Spend against limit for one month.

    A month with no budgets set returns zeroes rather than an error — nothing
    budgeted is a valid state, not a missing resource.
    """
    return MonthlyBudgetReport(**reporting.monthly_budget_report(session, year, month))


@router.get("/flow")
def money_flow_report(
    session: SessionDep,
    year: Annotated[int, Query(ge=1970, le=9999)],
    month: Annotated[int, Query(ge=1, le=12)],
) -> dict:
    """Income sources, the budget hub, and where the money went.

    Returned untyped because the shape is a graph of nodes and links destined
    for a charting library rather than a domain object.
    """
    return reporting.money_flow(session, year, month)


@router.get("/net-worth-history")
def net_worth_history_report(
    session: SessionDep,
    months: Annotated[int, Query(ge=2, le=120)] = 12,
) -> dict:
    """Net worth at the end of each of the last N months."""
    return reporting.net_worth_history(session, months=months, today=date.today())


@router.get("/goals", response_model=list[GoalProgress])
def goal_progress_report(
    session: SessionDep,
    active_only: bool = False,
) -> list[GoalProgress]:
    """Progress toward every savings goal.

    Counts only transactions tagged with the goal. The linked account's balance
    is reported separately, since one account can fund several goals.
    """
    rows = reporting.goal_progress(session, active_only=active_only, today=date.today())
    return [GoalProgress(**row) for row in rows]


@router.get("/goals/{goal_id}", response_model=GoalProgress)
def single_goal_progress(goal_id: int, session: SessionDep) -> GoalProgress:
    rows = reporting.goal_progress(session, goal_id=goal_id, today=date.today())
    if not rows:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No goal with id {goal_id}.",
        )
    return GoalProgress(**rows[0])
