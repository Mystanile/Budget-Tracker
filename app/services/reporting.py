"""Read-only calculations over the ledger.

Nothing here writes. These are the numbers the app exists to produce, kept
apart from the CRUD services because they answer questions rather than manage
records.
"""

import calendar
from datetime import date

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.models import BUDGETED_TYPES, Account, Budget, Category, Goal, Transaction


def month_bounds(year: int, month: int) -> tuple[date, date]:
    """First and last day of a month, inclusive."""
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, 1), date(year, month, last_day)


def monthly_budget_report(session: Session, year: int, month: int) -> dict:
    """Spend against limit for every category in one month.

    Every transaction dated in the month counts, including any dated in the
    future — so this is a pure function of (year, month) and never depends on
    what today happens to be.

    Spend covers both `expense` and `refund`, which is why it reads from
    BUDGETED_TYPES rather than naming a type directly: a refund is money coming
    back, so it reduces spend rather than adding to it.
    """
    start, end = month_bounds(year, month)

    # These conditions belong in the JOIN's ON clause, not in a WHERE. Moved to
    # a WHERE, they would filter out the rows a LEFT JOIN invented for
    # categories with no matching transactions — silently turning the outer
    # join into an inner one and dropping every category that spent nothing.
    spend_match = and_(
        Transaction.category_id == Category.id,
        Transaction.type.in_(BUDGETED_TYPES),
        Transaction.occurred_on >= start,
        Transaction.occurred_on <= end,
    )

    budget_match = and_(
        Budget.category_id == Category.id,
        Budget.year == year,
        Budget.month == month,
    )

    # Driving off categories rather than budgets is what makes a single query
    # enough: a category with no budget row still appears, with a null limit.
    statement = (
        select(
            Category.id,
            Category.name,
            Budget.limit_cents,
            (-func.coalesce(func.sum(Transaction.amount_cents), 0)).label("spent_cents"),
        )
        .select_from(Category)
        .outerjoin(Budget, budget_match)
        .outerjoin(Transaction, spend_match)
        .group_by(Category.id, Category.name, Budget.limit_cents)
        .order_by(Category.name)
    )

    budgeted: list[dict] = []
    unbudgeted: list[dict] = []

    for category_id, name, limit_cents, spent_cents in session.execute(statement):
        if limit_cents is None:
            # No limit set this month. Untracked per-category, but the spending
            # still counts against the overall total.
            if spent_cents != 0:
                unbudgeted.append(
                    {
                        "category_id": category_id,
                        "category_name": name,
                        "spent_cents": spent_cents,
                    }
                )
            continue

        budgeted.append(
            {
                "category_id": category_id,
                "category_name": name,
                "limit_cents": limit_cents,
                "spent_cents": spent_cents,
                "remaining_cents": limit_cents - spent_cents,
                # Spending exactly the limit is not over budget.
                "is_over": spent_cents > limit_cents,
                "percent_used": (
                    round(spent_cents / limit_cents * 100, 1) if limit_cents else None
                ),
            }
        )

    # Spending with no category at all. The category-driven query above cannot
    # see these rows, and leaving them out would make the total disagree with
    # the ledger.
    uncategorised_spent = (
        session.scalar(
            select(-func.coalesce(func.sum(Transaction.amount_cents), 0)).where(
                Transaction.category_id.is_(None),
                Transaction.type.in_(BUDGETED_TYPES),
                Transaction.occurred_on >= start,
                Transaction.occurred_on <= end,
            )
        )
        or 0
    )

    total_limit = sum(line["limit_cents"] for line in budgeted)
    budgeted_spent = sum(line["spent_cents"] for line in budgeted)
    unbudgeted_spent = sum(line["spent_cents"] for line in unbudgeted) + uncategorised_spent
    total_spent = budgeted_spent + unbudgeted_spent

    return {
        "year": year,
        "month": month,
        "categories": budgeted,
        "unbudgeted": unbudgeted,
        "uncategorised_spent_cents": uncategorised_spent,
        "total_limit_cents": total_limit,
        "budgeted_spent_cents": budgeted_spent,
        "unbudgeted_spent_cents": unbudgeted_spent,
        "total_spent_cents": total_spent,
        # Unbudgeted spending takes from the overall total, so it is subtracted
        # here even though no single category tracked it.
        "total_remaining_cents": total_limit - total_spent,
        "is_over": total_spent > total_limit,
    }


def goal_progress(
    session: Session,
    goal_id: int | None = None,
    active_only: bool = False,
    today: date | None = None,
) -> list[dict]:
    """Progress toward each savings goal.

    Progress counts only transactions explicitly tagged with the goal — never
    the balance of a linked account. Two goals can be funded from one savings
    account, so an account balance cannot answer for either of them.

    The linked account's balance is reported alongside for context, so the
    difference between "what I set aside for this" and "what is actually in
    there" stays visible rather than being conflated.

    `today` is only used for the days-remaining countdown. Leaving it None
    keeps this a pure function of the ledger, which is what tests want.
    """
    # A correlated subquery rather than a second join: joining transactions
    # twice in one grouped query would multiply rows and inflate both sums.
    linked_balance = (
        select(func.coalesce(func.sum(Transaction.amount_cents), 0))
        .where(Transaction.account_id == Goal.account_id)
        .correlate(Goal)
        .scalar_subquery()
    )

    statement = (
        select(
            Goal.id,
            Goal.name,
            Goal.target_cents,
            Goal.target_date,
            Goal.is_active,
            Goal.account_id,
            Account.name.label("account_name"),
            func.coalesce(func.sum(Transaction.amount_cents), 0).label("contributed_cents"),
            linked_balance.label("account_balance_cents"),
        )
        .select_from(Goal)
        .outerjoin(Account, Account.id == Goal.account_id)
        # Filter belongs in the ON clause: in a WHERE it would drop goals that
        # have no contributions yet, which are exactly the ones worth showing.
        .outerjoin(Transaction, Transaction.goal_id == Goal.id)
        .group_by(
            Goal.id,
            Goal.name,
            Goal.target_cents,
            Goal.target_date,
            Goal.is_active,
            Goal.account_id,
            Account.name,
        )
        .order_by(Goal.name)
    )

    if goal_id is not None:
        statement = statement.where(Goal.id == goal_id)
    if active_only:
        statement = statement.where(Goal.is_active.is_(True))

    results = []
    for row in session.execute(statement):
        contributed = row.contributed_cents
        results.append(
            {
                "goal_id": row.id,
                "name": row.name,
                "target_cents": row.target_cents,
                "target_date": row.target_date,
                "is_active": row.is_active,
                "contributed_cents": contributed,
                # Signed: negative once the target is passed, so the surplus is
                # readable rather than clamped away.
                "remaining_cents": row.target_cents - contributed,
                # Deliberately uncapped — overshooting should read as 130%,
                # not as a suspiciously perfect 100%.
                "percent_complete": round(contributed / row.target_cents * 100, 1),
                "is_complete": contributed >= row.target_cents,
                "account_id": row.account_id,
                "account_name": row.account_name,
                # The subquery returns 0 when no account is linked, which would
                # read as a real balance of zero.
                "account_balance_cents": (
                    row.account_balance_cents if row.account_id is not None else None
                ),
                "days_remaining": (
                    (row.target_date - today).days
                    if today is not None and row.target_date is not None
                    else None
                ),
            }
        )

    return results
