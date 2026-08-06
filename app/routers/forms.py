"""Form handling for the HTML interface.

Every route here returns an HTML *fragment* rather than a page. HTMX swaps the
fragment into the page, which is how a form can report an error without a
reload and without losing what was typed.

On success the response carries an `HX-Redirect` header, so the browser
reloads the page it was on and picks up the new data. That is deliberately the
simplest thing that is correct — deciding whether these should be partial
updates instead is Task 20, and it is a real architectural question rather
than a detail.

Note the direction of conversion here: forms take a **positive** amount and
this layer derives the sign from the transaction type. Making someone type
"-82.40" for an expense invites mistakes, and the sign is already implied by
the type they picked. The stored value is still signed — the derivation
happens once, here, at the edge.
"""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Form, HTTPException, Request, Response, status
from fastapi.responses import HTMLResponse
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError

from app.dependencies import SessionDep
from app.money import cents_from_input
from app.schemas import (
    AccountCreate,
    BudgetCreate,
    BudgetUpdate,
    CategoryCreate,
    GoalCreate,
    TransactionCreate,
    TransferCreate,
)
from app.services import accounts, budgets, categories, goals, reporting, transactions, transfers
from app.templating import templates

router = APIRouter(prefix="/forms", tags=["Forms"], include_in_schema=False)

# Types the quick-add dialog offers. "transfer" is here as a UI convenience but
# takes a different path, since it writes two rows rather than one.
DIALOG_TYPES = ("expense", "income", "refund", "transfer", "adjustment")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _blank_to_none(value: str | None) -> str | None:
    """An unselected <select> submits an empty string, not nothing."""
    value = (value or "").strip()
    return value or None


def _int_or_none(value: str | None) -> int | None:
    text = _blank_to_none(value)
    if text is None:
        return None
    try:
        return int(text)
    except ValueError:
        return None


def _field_errors(exc: ValidationError) -> dict[str, str]:
    """Turn a Pydantic error into {field: message} the template can show.

    Errors raised by a model_validator have no field location, so they land
    under "_" and render above the form as a whole-form problem.
    """
    found: dict[str, str] = {}
    for error in exc.errors():
        location = error.get("loc") or ()
        field = str(location[-1]) if location else "_"
        message = error["msg"].removeprefix("Value error, ")
        found.setdefault(field, message[0].upper() + message[1:])
    return found


def _saved() -> HTMLResponse:
    """Close the dialog and tell the page something changed.

    The empty body is swapped into #modal, which is what closes the dialog —
    no JavaScript needed for that. The `HX-Trigger` header then fires
    `ledger-changed` on the document, and every panel subscribed to it
    re-fetches itself.

    This is the whole point of the event: nothing here knows which panels
    exist. A page could add a fifth panel tomorrow and this function would not
    change.
    """
    return HTMLResponse("", headers={"HX-Trigger": "ledger-changed"})


def _transaction_context(session, values: dict, errors: dict) -> dict:
    return {
        "values": values,
        "errors": errors,
        "types": DIALOG_TYPES,
        "accounts": reporting.account_balances(session),
        "categories": categories.list_all(session),
        "goals": goals.list_all(session, active_only=True),
        "today": date.today(),
    }


def _render_transaction_form(request: Request, session, values, errors) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "partials/transaction_form.html",
        _transaction_context(session, values, errors),
    )


# ---------------------------------------------------------------------------
# Add a transaction (or a transfer)
# ---------------------------------------------------------------------------


@router.get("/transaction", response_class=HTMLResponse)
def new_transaction(request: Request, session: SessionDep) -> HTMLResponse:
    return _render_transaction_form(
        request,
        session,
        values={
            "type": "expense",
            "occurred_on": date.today().isoformat(),
            "direction": "increase",
        },
        errors={},
    )


@router.post("/transaction/preview", response_class=HTMLResponse)
def preview_transaction(
    request: Request,
    session: SessionDep,
    type: Annotated[str, Form()] = "expense",
    amount: Annotated[str, Form()] = "",
    occurred_on: Annotated[str, Form()] = "",
    description: Annotated[str, Form()] = "",
    account_id: Annotated[str, Form()] = "",
    to_account_id: Annotated[str, Form()] = "",
    category_id: Annotated[str, Form()] = "",
    goal_id: Annotated[str, Form()] = "",
    direction: Annotated[str, Form()] = "increase",
) -> HTMLResponse:
    """Re-render the form after the type changes, validating nothing.

    A transfer needs two account pickers, an adjustment needs a direction, and
    only some types take a category. Asking the server to redraw keeps those
    rules defined once instead of duplicated in JavaScript — and it costs one
    request that the user never notices.
    """
    return _render_transaction_form(
        request,
        session,
        values={
            "type": type if type in DIALOG_TYPES else "expense",
            "amount": amount,
            "occurred_on": occurred_on or date.today().isoformat(),
            "description": description,
            "account_id": _int_or_none(account_id),
            "to_account_id": _int_or_none(to_account_id),
            "category_id": _int_or_none(category_id),
            "goal_id": _int_or_none(goal_id),
            "direction": direction,
        },
        errors={},
    )


@router.post("/transaction", response_class=HTMLResponse)
def create_transaction(
    request: Request,
    session: SessionDep,
    type: Annotated[str, Form()] = "expense",
    amount: Annotated[str, Form()] = "",
    occurred_on: Annotated[str, Form()] = "",
    description: Annotated[str, Form()] = "",
    account_id: Annotated[str, Form()] = "",
    to_account_id: Annotated[str, Form()] = "",
    category_id: Annotated[str, Form()] = "",
    goal_id: Annotated[str, Form()] = "",
    direction: Annotated[str, Form()] = "increase",
) -> Response:
    values = {
        "type": type,
        "amount": amount,
        "occurred_on": occurred_on,
        "description": description,
        "account_id": _int_or_none(account_id),
        "to_account_id": _int_or_none(to_account_id),
        "category_id": _int_or_none(category_id),
        "goal_id": _int_or_none(goal_id),
        "direction": direction,
    }
    errors: dict[str, str] = {}

    if type not in DIALOG_TYPES:
        errors["type"] = "Pick a transaction type."

    cents = 0
    try:
        cents = cents_from_input(amount)
        if cents <= 0:
            errors["amount"] = "Enter an amount greater than zero."
    except ValueError as exc:
        errors["amount"] = str(exc)

    try:
        when = date.fromisoformat(occurred_on)
    except ValueError:
        errors["occurred_on"] = "Pick a date."
        when = date.today()

    if errors:
        return _render_transaction_form(request, session, values, errors)

    try:
        if type == "transfer":
            payload = TransferCreate(
                from_account_id=values["account_id"] or 0,
                to_account_id=values["to_account_id"] or 0,
                amount_cents=cents,
                occurred_on=when,
                description=_blank_to_none(description),
                goal_id=values["goal_id"],
            )
            transfers.create(session, payload)
        else:
            # The sign is derived from the type, which is the whole reason the
            # form can ask for a plain positive number.
            signed = -cents if type == "expense" else cents
            if type == "adjustment" and direction == "decrease":
                signed = -cents

            payload = TransactionCreate(
                account_id=values["account_id"] or 0,
                type=type,
                amount_cents=signed,
                occurred_on=when,
                description=_blank_to_none(description),
                category_id=values["category_id"] if type != "adjustment" else None,
                goal_id=values["goal_id"],
            )
            transactions.create(session, payload)

    except ValidationError as exc:
        return _render_transaction_form(request, session, values, _field_errors(exc))
    except IntegrityError:
        session.rollback()
        return _render_transaction_form(
            request,
            session,
            values,
            {"_": "That account, category or goal no longer exists."},
        )

    return _saved()


@router.post("/transaction/{transaction_id}/delete")
def delete_transaction(request: Request, session: SessionDep, transaction_id: int) -> Response:
    """Delete a single transaction.

    A transfer leg cannot be removed this way — the service refuses, because
    deleting one leg would strand the other.
    """
    try:
        deleted = transactions.delete(session, transaction_id)
    except transactions.TransferLegNotEditable:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Delete the whole transfer instead of one of its legs.",
        ) from None

    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Already gone.")
    return _saved()


@router.post("/transfer/{group_id}/delete")
def delete_transfer(request: Request, session: SessionDep, group_id: str) -> Response:
    """Delete both legs of a transfer."""
    if not transfers.delete_group(session, group_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Already gone.")
    return _saved()


# ---------------------------------------------------------------------------
# Budget limits — the whole month is edited in one form
# ---------------------------------------------------------------------------


@router.get("/budgets", response_class=HTMLResponse)
def edit_budgets(
    request: Request,
    session: SessionDep,
    year: int,
    month: int,
) -> HTMLResponse:
    """Every expense category with its current limit, if it has one."""
    report = reporting.monthly_budget_report(session, year, month)
    limits = {line["category_id"]: line["limit_cents"] for line in report["categories"]}

    return templates.TemplateResponse(
        request,
        "partials/budget_form.html",
        {
            "period": date(year, month, 1),
            "categories": categories.list_all(session, kind="expense"),
            "limits": limits,
            "errors": {},
        },
    )


@router.post("/budgets", response_class=HTMLResponse)
async def save_budgets(request: Request, session: SessionDep) -> Response:
    """Create, update or remove a month's limits in one pass.

    A blank field means no limit — the row is deleted rather than set to zero,
    because "untracked this month" and "you may spend nothing" are different
    statements and the schema keeps them distinct.
    """
    form = await request.form()
    year = int(form["year"])
    month = int(form["month"])

    existing = {b.category_id: b for b in budgets.list_all(session, year=year, month=month)}
    errors: dict[str, str] = {}

    for key, raw in form.multi_items():
        if not key.startswith("limit_"):
            continue
        category_id = int(key.removeprefix("limit_"))
        text = (raw or "").strip()

        if not text:
            if category_id in existing:
                budgets.delete(session, existing[category_id].id)
            continue

        try:
            cents = cents_from_input(text)
        except ValueError as exc:
            errors[key] = str(exc)
            continue

        if cents < 0:
            errors[key] = "A limit cannot be negative."
            continue

        if category_id in existing:
            budgets.update(session, existing[category_id].id, BudgetUpdate(limit_cents=cents))
        else:
            budgets.create(
                session,
                BudgetCreate(category_id=category_id, year=year, month=month, limit_cents=cents),
            )

    if errors:
        report = reporting.monthly_budget_report(session, year, month)
        return templates.TemplateResponse(
            request,
            "partials/budget_form.html",
            {
                "period": date(year, month, 1),
                "categories": categories.list_all(session, kind="expense"),
                "limits": {
                    line["category_id"]: line["limit_cents"] for line in report["categories"]
                },
                "errors": errors,
            },
        )

    return _saved()


# ---------------------------------------------------------------------------
# Accounts, goals, categories
# ---------------------------------------------------------------------------


@router.get("/account", response_class=HTMLResponse)
def new_account(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request, "partials/account_form.html", {"values": {}, "errors": {}}
    )


@router.post("/account", response_class=HTMLResponse)
def create_account(
    request: Request,
    session: SessionDep,
    name: Annotated[str, Form()] = "",
    type: Annotated[str, Form()] = "",
    opening_balance: Annotated[str, Form()] = "",
) -> Response:
    values = {"name": name, "type": type, "opening_balance": opening_balance}

    try:
        payload = AccountCreate(name=name.strip(), type=type)
    except ValidationError as exc:
        return templates.TemplateResponse(
            request,
            "partials/account_form.html",
            {"values": values, "errors": _field_errors(exc)},
        )

    opening_cents = 0
    if opening_balance.strip():
        try:
            opening_cents = cents_from_input(opening_balance)
        except ValueError as exc:
            return templates.TemplateResponse(
                request,
                "partials/account_form.html",
                {"values": values, "errors": {"opening_balance": str(exc)}},
            )

    try:
        account = accounts.create(session, payload)
    except IntegrityError:
        session.rollback()
        return templates.TemplateResponse(
            request,
            "partials/account_form.html",
            {"values": values, "errors": {"name": "An account with that name already exists."}},
        )

    if opening_cents:
        # An opening balance is an adjustment, never a column — that is what
        # keeps balance = SUM(amount_cents) true without exceptions.
        signed = -opening_cents if account.is_liability else opening_cents
        transactions.create(
            session,
            TransactionCreate(
                account_id=account.id,
                type="adjustment",
                amount_cents=signed,
                occurred_on=date.today(),
                description="Opening balance",
            ),
        )

    return _saved()


@router.get("/goal", response_class=HTMLResponse)
def new_goal(request: Request, session: SessionDep) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "partials/goal_form.html",
        {"values": {}, "errors": {}, "accounts": reporting.account_balances(session)},
    )


@router.post("/goal", response_class=HTMLResponse)
def create_goal(
    request: Request,
    session: SessionDep,
    name: Annotated[str, Form()] = "",
    target: Annotated[str, Form()] = "",
    target_date: Annotated[str, Form()] = "",
    account_id: Annotated[str, Form()] = "",
) -> Response:
    values = {
        "name": name,
        "target": target,
        "target_date": target_date,
        "account_id": _int_or_none(account_id),
    }

    def again(errors):
        return templates.TemplateResponse(
            request,
            "partials/goal_form.html",
            {"values": values, "errors": errors, "accounts": reporting.account_balances(session)},
        )

    try:
        target_cents = cents_from_input(target)
    except ValueError as exc:
        return again({"target": str(exc)})

    try:
        payload = GoalCreate(
            name=name.strip(),
            target_cents=target_cents,
            target_date=date.fromisoformat(target_date) if target_date.strip() else None,
            account_id=values["account_id"],
        )
    except ValidationError as exc:
        return again(_field_errors(exc))
    except ValueError:
        return again({"target_date": "That date isn't valid."})

    try:
        goals.create(session, payload)
    except IntegrityError:
        session.rollback()
        return again({"name": "A goal with that name already exists."})

    return _saved()


@router.get("/category", response_class=HTMLResponse)
def new_category(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request, "partials/category_form.html", {"values": {}, "errors": {}}
    )


@router.post("/category", response_class=HTMLResponse)
def create_category(
    request: Request,
    session: SessionDep,
    name: Annotated[str, Form()] = "",
    kind: Annotated[str, Form()] = "expense",
) -> Response:
    values = {"name": name, "kind": kind}

    try:
        payload = CategoryCreate(name=name.strip(), kind=kind)
    except ValidationError as exc:
        return templates.TemplateResponse(
            request,
            "partials/category_form.html",
            {"values": values, "errors": _field_errors(exc)},
        )

    try:
        categories.create(session, payload)
    except IntegrityError:
        session.rollback()
        return templates.TemplateResponse(
            request,
            "partials/category_form.html",
            {
                "values": values,
                "errors": {"name": f"A {kind} category called that already exists."},
            },
        )

    return _saved()
