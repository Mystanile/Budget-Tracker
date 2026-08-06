"""Budget record management.

Storage only. Comparing a limit against what was actually spent is the budget
math in Task 12, and it does not live here.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Budget, Category
from app.schemas import BudgetCreate, BudgetUpdate


def list_all(
    session: Session,
    year: int | None = None,
    month: int | None = None,
) -> list[Budget]:
    statement = (
        select(Budget)
        .join(Category)
        .order_by(Budget.year.desc(), Budget.month.desc(), Category.name)
    )
    if year is not None:
        statement = statement.where(Budget.year == year)
    if month is not None:
        statement = statement.where(Budget.month == month)
    return list(session.scalars(statement))


def get(session: Session, budget_id: int) -> Budget | None:
    return session.get(Budget, budget_id)


def create(session: Session, data: BudgetCreate) -> Budget:
    budget = Budget(
        category_id=data.category_id,
        year=data.year,
        month=data.month,
        limit_cents=data.limit_cents,
    )
    session.add(budget)
    session.commit()
    session.refresh(budget)
    return budget


def update(session: Session, budget_id: int, data: BudgetUpdate) -> Budget | None:
    budget = session.get(Budget, budget_id)
    if budget is None:
        return None

    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(budget, field, value)

    session.commit()
    session.refresh(budget)
    return budget


def delete(session: Session, budget_id: int) -> bool:
    """Delete a budget row.

    Removing the row is not the same as setting a limit of zero: it means the
    category is untracked that month.
    """
    budget = session.get(Budget, budget_id)
    if budget is None:
        return False

    session.delete(budget)
    session.commit()
    return True


def copy_month(
    session: Session,
    from_year: int,
    from_month: int,
    to_year: int,
    to_month: int,
) -> list[Budget]:
    """Copy a month's limits forward, skipping categories already budgeted.

    Per-month budget rows mean each new month starts empty. This is the button
    that makes that acceptable rather than tedious.
    """
    source = list_all(session, year=from_year, month=from_month)
    existing = {budget.category_id for budget in list_all(session, year=to_year, month=to_month)}

    created = [
        Budget(
            category_id=budget.category_id,
            year=to_year,
            month=to_month,
            limit_cents=budget.limit_cents,
        )
        for budget in source
        if budget.category_id not in existing
    ]

    session.add_all(created)
    session.commit()
    for budget in created:
        session.refresh(budget)
    return created
