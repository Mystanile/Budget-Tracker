"""Full page routes.

Each page is a thin shell: it builds context and includes its panels. The same
panel templates also serve themselves from /partials, so a page load and a
panel refresh render identical markup from identical context.

Context assembly lives in app/views.py precisely so these two routers cannot
drift apart.
"""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query, Request
from fastapi.responses import HTMLResponse

from app import views
from app.dependencies import SessionDep
from app.schemas import TransactionType
from app.templating import templates

router = APIRouter(tags=["Pages"], include_in_schema=False)


@router.get("/", response_class=HTMLResponse)
def overview(
    request: Request,
    session: SessionDep,
    year: int | None = None,
    month: Annotated[int | None, Query(ge=1, le=12)] = None,
) -> HTMLResponse:
    """The dashboard.

    The month defaults to the current one but can be overridden with
    `?year=2026&month=7`.
    """
    period = views.month_period(year, month)

    return templates.TemplateResponse(
        request,
        "overview.html",
        {
            "active_tab": "overview",
            **views.overview_stats(session, period),
            **views.overview_budget(session, period),
            **views.money_flow(session, period),
            **views.net_worth_history(session),
            **views.recent_transactions(session),
        },
    )


@router.get("/transactions", response_class=HTMLResponse)
def transaction_list(
    request: Request,
    session: SessionDep,
    account_id: int | None = None,
    category_id: int | None = None,
    type: TransactionType | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> HTMLResponse:
    """The full ledger, filterable."""
    return templates.TemplateResponse(
        request,
        "transactions.html",
        {
            "active_tab": "transactions",
            **views.transaction_page(
                session,
                account_id=account_id,
                category_id=category_id,
                type=type,
                date_from=date_from,
                date_to=date_to,
                limit=limit,
                offset=offset,
            ),
        },
    )


@router.get("/budgets", response_class=HTMLResponse)
def budget_page(
    request: Request,
    session: SessionDep,
    year: int | None = None,
    month: Annotated[int | None, Query(ge=1, le=12)] = None,
) -> HTMLResponse:
    """Spend against limit for one month, in full."""
    period = views.month_period(year, month)
    return templates.TemplateResponse(
        request,
        "budgets.html",
        {"active_tab": "budgets", **views.budget_page(session, period)},
    )


@router.get("/goals", response_class=HTMLResponse)
def goal_page(request: Request, session: SessionDep) -> HTMLResponse:
    """Progress toward every savings goal."""
    return templates.TemplateResponse(
        request, "goals.html", {"active_tab": "goals", **views.goal_page(session)}
    )


@router.get("/accounts", response_class=HTMLResponse)
def account_page(request: Request, session: SessionDep) -> HTMLResponse:
    """Every account and what it holds."""
    return templates.TemplateResponse(
        request, "accounts.html", {"active_tab": "accounts", **views.account_page(session)}
    )
