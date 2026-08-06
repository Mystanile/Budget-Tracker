"""HTTP routes for savings goals.

Progress is not exposed here — calculating it is Task 14.
"""

from fastapi import APIRouter, HTTPException, status
from sqlalchemy.exc import IntegrityError

from app.dependencies import SessionDep
from app.schemas import GoalCreate, GoalRead, GoalUpdate
from app.services import goals

router = APIRouter(prefix="/api/goals", tags=["Goals"])


@router.get("", response_model=list[GoalRead])
def list_goals(
    session: SessionDep,
    active_only: bool = False,
) -> list[GoalRead]:
    return goals.list_all(session, active_only=active_only)


@router.post("", response_model=GoalRead, status_code=status.HTTP_201_CREATED)
def create_goal(data: GoalCreate, session: SessionDep) -> GoalRead:
    try:
        return goals.create(session, data)
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A goal named {data.name!r} already exists, or that account does not.",
        ) from exc


@router.get("/{goal_id}", response_model=GoalRead)
def get_goal(goal_id: int, session: SessionDep) -> GoalRead:
    goal = goals.get(session, goal_id)
    if goal is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No goal with id {goal_id}.",
        )
    return goal


@router.patch("/{goal_id}", response_model=GoalRead)
def update_goal(goal_id: int, data: GoalUpdate, session: SessionDep) -> GoalRead:
    try:
        goal = goals.update(session, goal_id, data)
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Another goal already has that name, or that account does not exist.",
        ) from exc

    if goal is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No goal with id {goal_id}.",
        )
    return goal


@router.delete("/{goal_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_goal(goal_id: int, session: SessionDep) -> None:
    if not goals.delete(session, goal_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No goal with id {goal_id}.",
        )
