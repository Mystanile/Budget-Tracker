"""Savings goal business logic.

Progress calculation is deliberately absent — that is Task 14. This module
only manages the goal records themselves.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Goal
from app.schemas import GoalCreate, GoalUpdate


def list_all(session: Session, active_only: bool = False) -> list[Goal]:
    statement = select(Goal).order_by(Goal.name)
    if active_only:
        statement = statement.where(Goal.is_active.is_(True))
    return list(session.scalars(statement))


def get(session: Session, goal_id: int) -> Goal | None:
    return session.get(Goal, goal_id)


def create(session: Session, data: GoalCreate) -> Goal:
    goal = Goal(
        name=data.name,
        target_cents=data.target_cents,
        target_date=data.target_date,
        account_id=data.account_id,
    )
    session.add(goal)
    session.commit()
    session.refresh(goal)
    return goal


def update(session: Session, goal_id: int, data: GoalUpdate) -> Goal | None:
    goal = session.get(Goal, goal_id)
    if goal is None:
        return None

    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(goal, field, value)

    session.commit()
    session.refresh(goal)
    return goal


def delete(session: Session, goal_id: int) -> bool:
    """Delete a goal. Returns False if it did not exist.

    Transactions tagged with it are not deleted — the money still moved. Their
    goal_id is set to null by the foreign key.
    """
    goal = session.get(Goal, goal_id)
    if goal is None:
        return False

    session.delete(goal)
    session.commit()
    return True
