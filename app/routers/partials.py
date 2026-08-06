"""Panel routes — each returns one refreshable region of a page.

This is the other half of the state strategy. Rather than the form handler
knowing which panels exist and pushing updates into them, every panel declares
its own dependency:

    hx-get="/partials/…"  hx-trigger="ledger-changed from:body"

A write emits `ledger-changed`; whichever panels are on screen hear it and
re-fetch themselves. The form code stays completely ignorant of the UI, so
adding a panel later means adding one template — no change to any writer.

Each panel swaps with `outerHTML`, which means the returned fragment has to
carry its own hx-* attributes or it would refresh exactly once and then go
inert. Since the page and the panel render the *same* template, that happens
for free.
"""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query, Request
from fastapi.responses import HTMLResponse

from app import views
from app.dependencies import SessionDep
from app.schemas import TransactionType
from app.templating import templates

router = APIRouter(prefix="/partials", tags=["Partials"], include_in_schema=False)


@router.get("/overview/stats", response_class=HTMLResponse)
def overview_stats(
    request: Request,
    session: SessionDep,
    year: int | None = None,
    month: Annotated[int | None, Query(ge=1, le=12)] = None,
) -> HTMLResponse:
    period = views.month_period(year, month)
    return templates.TemplateResponse(
        request, "partials/overview_stats.html", views.overview_stats(session, period)
    )


@router.get("/overview/budget", response_class=HTMLResponse)
def overview_budget(
    request: Request,
    session: SessionDep,
    year: int | None = None,
    month: Annotated[int | None, Query(ge=1, le=12)] = None,
) -> HTMLResponse:
    period = views.month_period(year, month)
    return templates.TemplateResponse(
        request, "partials/overview_budget.html", views.overview_budget(session, period)
    )


@router.get("/flow", response_class=HTMLResponse)
def flow(
    request: Request,
    session: SessionDep,
    year: int | None = None,
    month: Annotated[int | None, Query(ge=1, le=12)] = None,
) -> HTMLResponse:
    period = views.month_period(year, month)
    return templates.TemplateResponse(
        request, "partials/flow_panel.html", views.money_flow(session, period)
    )


@router.get("/net-worth", response_class=HTMLResponse)
def net_worth(request: Request, session: SessionDep) -> HTMLResponse:
    return templates.TemplateResponse(
        request, "partials/networth_panel.html", views.net_worth_history(session)
    )


@router.get("/recent", response_class=HTMLResponse)
def recent(request: Request, session: SessionDep) -> HTMLResponse:
    return templates.TemplateResponse(
        request, "partials/recent_panel.html", views.recent_transactions(session)
    )


@router.get("/transactions", response_class=HTMLResponse)
def transaction_panel(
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
    return templates.TemplateResponse(
        request,
        "partials/transactions_panel.html",
        views.transaction_page(
            session,
            account_id=account_id,
            category_id=category_id,
            type=type,
            date_from=date_from,
            date_to=date_to,
            limit=limit,
            offset=offset,
        ),
    )


@router.get("/budgets", response_class=HTMLResponse)
def budget_panel(
    request: Request,
    session: SessionDep,
    year: int | None = None,
    month: Annotated[int | None, Query(ge=1, le=12)] = None,
) -> HTMLResponse:
    period = views.month_period(year, month)
    return templates.TemplateResponse(
        request, "partials/budget_panel.html", views.budget_page(session, period)
    )


@router.get("/goals", response_class=HTMLResponse)
def goal_panel(request: Request, session: SessionDep) -> HTMLResponse:
    return templates.TemplateResponse(
        request, "partials/goals_panel.html", views.goal_page(session)
    )


@router.get("/accounts", response_class=HTMLResponse)
def account_panel(request: Request, session: SessionDep) -> HTMLResponse:
    return templates.TemplateResponse(
        request, "partials/accounts_panel.html", views.account_page(session)
    )
