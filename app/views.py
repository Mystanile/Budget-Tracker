"""Context builders shared by full pages and their refreshable panels.

Every panel is rendered two ways: inlined when the page first loads, and alone
when something changed and it re-fetched itself. Both need identical context,
so it is assembled here once instead of being duplicated across two routers —
otherwise the two copies drift and a panel starts showing different numbers
after a refresh than it did on load.
"""

from datetime import date

from sqlalchemy.orm import Session

from app.services import categories, reporting, transactions


def month_period(year: int | None, month: int | None) -> date:
    """The month a page is showing, defaulting to the current one."""
    today = date.today()
    return date(year or today.year, month or today.month, 1)


def shift_month(period: date, delta: int) -> date:
    """Move a month forward or back, wrapping the year correctly.

    Counting in months rather than adding days avoids every 28/30/31 edge case.
    """
    total = period.year * 12 + (period.month - 1) + delta
    return date(total // 12, total % 12 + 1, 1)


def overview_stats(session: Session, period: date) -> dict:
    return {
        "period": period,
        "worth": reporting.net_worth(session),
        "budget": reporting.monthly_budget_report(session, period.year, period.month),
    }


def overview_budget(session: Session, period: date) -> dict:
    report = reporting.monthly_budget_report(session, period.year, period.month)
    return {"period": period, "budget": report, "budget_lines": report["categories"]}


def money_flow(session: Session, period: date) -> dict:
    return {"period": period, "flow": reporting.money_flow(session, period.year, period.month)}


def net_worth_history(session: Session, months: int = 12) -> dict:
    return {"history": reporting.net_worth_history(session, months=months)}


def recent_transactions(session: Session, limit: int = 6) -> dict:
    items, _ = transactions.list_all(session, limit=limit)
    return {"recent": items}


def transaction_page(
    session: Session,
    account_id: int | None = None,
    category_id: int | None = None,
    type: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict:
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
    return {
        "items": items,
        "total": total,
        "limit": limit,
        "offset": offset,
        "accounts": reporting.account_balances(session),
        "categories": categories.list_all(session),
        "filters": {
            "account_id": account_id,
            "category_id": category_id,
            "type": type,
            "date_from": date_from,
            "date_to": date_to,
        },
        "any_filter": any(
            value is not None for value in (account_id, category_id, type, date_from, date_to)
        ),
    }


def budget_page(session: Session, period: date) -> dict:
    report = reporting.monthly_budget_report(session, period.year, period.month)
    return {
        "period": period,
        "previous_period": shift_month(period, -1),
        "next_period": shift_month(period, 1),
        "budget": report,
        "budget_lines": report["categories"],
    }


def goal_page(session: Session) -> dict:
    return {"goals": reporting.goal_progress(session, today=date.today())}


def account_page(session: Session) -> dict:
    return {
        "accounts": reporting.account_balances(session),
        "worth": reporting.net_worth(session),
    }
