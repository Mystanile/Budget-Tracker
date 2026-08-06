"""Read-only calculations over the ledger.

Nothing here writes. These are the numbers the app exists to produce, kept
apart from the CRUD services because they answer questions rather than manage
records.
"""

import calendar
from datetime import date

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.models import BUDGETED_TYPES, LIABILITY_TYPES, Account, Budget, Category, Goal, Transaction


def account_balances(session: Session) -> list[dict]:
    """Every account with its balance.

    There is no stored balance column anywhere — a balance is SUM(amount_cents)
    over the account's transactions, so it can never drift from the ledger.
    Liability accounts hold naturally negative balances, which is what makes
    net worth a plain sum with no sign flipping.
    """
    statement = (
        select(
            Account.id,
            Account.name,
            Account.type,
            func.coalesce(func.sum(Transaction.amount_cents), 0).label("balance_cents"),
        )
        .select_from(Account)
        # In the ON clause, not a WHERE: an account with no transactions yet
        # must still appear, showing zero.
        .outerjoin(Transaction, Transaction.account_id == Account.id)
        .group_by(Account.id, Account.name, Account.type)
        .order_by(Account.name)
    )

    return [
        {
            "account_id": row.id,
            "name": row.name,
            "type": row.type,
            "balance_cents": row.balance_cents,
            "is_liability": row.type in LIABILITY_TYPES,
        }
        for row in session.execute(statement)
    ]


def net_worth(session: Session) -> dict:
    """Assets, liabilities, and the difference.

    Net worth is SUM(amount_cents) across every transaction in the database —
    one rule, because liabilities are already negative.
    """
    accounts = account_balances(session)
    assets = sum(a["balance_cents"] for a in accounts if not a["is_liability"])
    liabilities = sum(a["balance_cents"] for a in accounts if a["is_liability"])
    return {
        "assets_cents": assets,
        # Reported positive, since "owed" reads better than a negative number.
        "liabilities_cents": -liabilities,
        "net_worth_cents": assets + liabilities,
        "account_count": len(accounts),
    }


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


def money_flow(session: Session, year: int, month: int) -> dict:
    """Where a month's money came from and where it went, as a flow graph.

    Income sources feed a single hub; the hub feeds spending categories. The
    two sides rarely match, so the difference becomes its own node — money not
    spent shows as "Unspent", and spending beyond income shows as drawn from
    savings. Without that the diagram would silently fail to balance, which is
    exactly the sort of quiet wrongness this app exists to avoid.

    Transfers are absent by construction: moving money between your own
    accounts is not income and not spending.
    """
    start, end = month_bounds(year, month)

    income_rows = session.execute(
        select(
            func.coalesce(Category.name, "Other income").label("name"),
            func.sum(Transaction.amount_cents).label("cents"),
        )
        .select_from(Transaction)
        .outerjoin(Category, Category.id == Transaction.category_id)
        .where(
            Transaction.type == "income",
            Transaction.occurred_on >= start,
            Transaction.occurred_on <= end,
        )
        .group_by(Category.name)
        .order_by(func.sum(Transaction.amount_cents).desc())
    ).all()

    spend_rows = session.execute(
        select(
            func.coalesce(Category.name, "Uncategorised").label("name"),
            (-func.sum(Transaction.amount_cents)).label("cents"),
        )
        .select_from(Transaction)
        .outerjoin(Category, Category.id == Transaction.category_id)
        .where(
            Transaction.type.in_(BUDGETED_TYPES),
            Transaction.occurred_on >= start,
            Transaction.occurred_on <= end,
        )
        .group_by(Category.name)
        .order_by((-func.sum(Transaction.amount_cents)).desc())
    ).all()

    over_budget = {
        line["category_name"]
        for line in monthly_budget_report(session, year, month)["categories"]
        if line["is_over"]
    }

    hub = "Budget"
    nodes: list[dict] = []
    links: list[dict] = []

    # `side` tells the chart which way to hang each label. Without it the
    # right-hand column's labels are drawn past the edge of the canvas and
    # clipped, leaving those nodes unnamed — and the labels are the only thing
    # identifying them, since the palette encodes direction rather than category.
    total_income = 0
    for row in income_rows:
        if row.cents <= 0:
            continue
        total_income += row.cents
        nodes.append({"name": row.name, "role": "income", "side": "left"})
        links.append({"source": row.name, "target": hub, "value": row.cents})

    nodes.append({"name": hub, "role": "hub", "side": "hub"})

    total_spend = 0
    for row in spend_rows:
        # A category can net out negative for a month if refunds exceeded
        # spending. It has no width in a flow diagram, so it is left out.
        if row.cents <= 0:
            continue
        total_spend += row.cents
        nodes.append(
            {
                "name": row.name,
                "role": "over" if row.name in over_budget else "expense",
                "side": "right",
            }
        )
        links.append({"source": hub, "target": row.name, "value": row.cents})

    difference = total_income - total_spend
    if difference > 0:
        nodes.append({"name": "Unspent", "role": "income", "side": "right"})
        links.append({"source": hub, "target": "Unspent", "value": difference})
    elif difference < 0:
        nodes.insert(0, {"name": "From savings", "role": "income", "side": "left"})
        links.insert(0, {"source": "From savings", "target": hub, "value": -difference})

    return {
        "year": year,
        "month": month,
        "nodes": nodes,
        "links": links,
        "total_income_cents": total_income,
        "total_spend_cents": total_spend,
        "difference_cents": difference,
    }


def net_worth_history(session: Session, months: int = 12, today: date | None = None) -> dict:
    """Net worth at the end of each of the last N months.

    Built by summing each month's movement and running a total forward, so a
    month with no transactions still gets a point carrying the previous
    balance rather than dropping out of the series and leaving a gap.
    """
    today = today or date.today()

    rows = session.execute(
        select(
            func.strftime("%Y-%m", Transaction.occurred_on).label("ym"),
            func.sum(Transaction.amount_cents).label("cents"),
        )
        .group_by("ym")
        .order_by("ym")
    ).all()

    if not rows:
        return {"points": []}

    movement = {row.ym: row.cents for row in rows}

    first_year, first_month = (int(part) for part in rows[0].ym.split("-"))
    cursor = date(first_year, first_month, 1)
    last = date(today.year, today.month, 1)

    running = 0
    series: list[dict] = []
    while cursor <= last:
        running += movement.get(cursor.strftime("%Y-%m"), 0)
        series.append(
            {
                "period": cursor.strftime("%Y-%m"),
                "label": cursor.strftime("%b %Y"),
                "net_worth_cents": running,
            }
        )
        total = cursor.year * 12 + cursor.month  # month index, avoids day arithmetic
        cursor = date(total // 12, total % 12 + 1, 1)

    return {"points": series[-months:]}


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
