"""The form layer, where money arrives as text and the sign is derived.

These go through the HTTP endpoints rather than calling services directly,
because the conversions being tested — dollars to cents, type to sign — only
happen at that boundary.
"""

from datetime import date

from sqlalchemy import func, select

from app.models import Budget, Transaction


def stored(session, description):
    return session.scalar(select(Transaction).where(Transaction.description == description))


def count(session):
    return session.scalar(select(func.count()).select_from(Transaction))


def test_an_expense_is_stored_negative_from_a_positive_input(session, client, make):
    """Typing "-82.40" invites mistakes when the type already implies the sign."""
    account = make.account()
    category = make.category("Groceries")

    response = client.post(
        "/forms/transaction",
        data={
            "type": "expense",
            "amount": "82.40",
            "occurred_on": "2026-08-06",
            "account_id": str(account.id),
            "category_id": str(category.id),
            "description": "Groceries",
        },
    )

    assert response.status_code == 200
    assert stored(session, "Groceries").amount_cents == -8_240


def test_income_and_refunds_are_stored_positive(session, client, make):
    account = make.account()
    salary = make.category("Salary", kind="income")
    groceries = make.category("Groceries")

    client.post(
        "/forms/transaction",
        data={
            "type": "income",
            "amount": "4200.00",
            "occurred_on": "2026-08-01",
            "account_id": str(account.id),
            "category_id": str(salary.id),
            "description": "Pay",
        },
    )
    client.post(
        "/forms/transaction",
        data={
            "type": "refund",
            "amount": "20.00",
            "occurred_on": "2026-08-08",
            "account_id": str(account.id),
            "category_id": str(groceries.id),
            "description": "Returned",
        },
    )

    assert stored(session, "Pay").amount_cents == 420_000
    assert stored(session, "Returned").amount_cents == 2_000


def test_an_adjustment_takes_its_sign_from_the_direction_control(session, client, make):
    account = make.account()

    client.post(
        "/forms/transaction",
        data={
            "type": "adjustment",
            "amount": "40.00",
            "occurred_on": "2026-08-06",
            "account_id": str(account.id),
            "direction": "decrease",
            "description": "Down",
        },
    )
    client.post(
        "/forms/transaction",
        data={
            "type": "adjustment",
            "amount": "40.00",
            "occurred_on": "2026-08-06",
            "account_id": str(account.id),
            "direction": "increase",
            "description": "Up",
        },
    )

    assert stored(session, "Down").amount_cents == -4_000
    assert stored(session, "Up").amount_cents == 4_000


def test_a_form_amount_survives_the_float_trap(session, client, make):
    """0.29 is one of the ~4.6% of cent values naive float conversion loses."""
    account = make.account()

    client.post(
        "/forms/transaction",
        data={
            "type": "expense",
            "amount": "0.29",
            "occurred_on": "2026-08-06",
            "account_id": str(account.id),
            "description": "Small",
        },
    )

    assert stored(session, "Small").amount_cents == -29


def test_a_rejected_form_writes_nothing_and_keeps_what_was_typed(session, client, make):
    """Losing a half-filled form to a typo is how a tool becomes unpleasant
    enough to stop using."""
    account = make.account()

    response = client.post(
        "/forms/transaction",
        data={
            "type": "expense",
            "amount": "not a number",
            "occurred_on": "2026-08-06",
            "account_id": str(account.id),
            "description": "Coffee at the good place",
        },
    )

    assert response.status_code == 200
    assert 'role="dialog"' in response.text
    assert "Coffee at the good place" in response.text
    assert count(session) == 0


def test_a_rejected_form_does_not_announce_a_change(session, client, make):
    """Panels must not refresh when nothing happened."""
    account = make.account()

    response = client.post(
        "/forms/transaction",
        data={
            "type": "expense",
            "amount": "0",
            "occurred_on": "2026-08-06",
            "account_id": str(account.id),
        },
    )

    assert "HX-Trigger" not in response.headers


def test_a_successful_write_announces_the_change_and_closes_the_dialog(session, client, make):
    account = make.account()

    response = client.post(
        "/forms/transaction",
        data={
            "type": "expense",
            "amount": "10.00",
            "occurred_on": "2026-08-06",
            "account_id": str(account.id),
        },
    )

    assert response.headers["HX-Trigger"] == "ledger-changed"
    assert response.text.strip() == "", "the empty body is what closes the dialog"


def test_a_transfer_through_the_form_writes_both_legs(session, client, make):
    source = make.account("Chequing")
    destination = make.account("Savings", type="savings")

    client.post(
        "/forms/transaction",
        data={
            "type": "transfer",
            "amount": "125.00",
            "occurred_on": "2026-08-06",
            "account_id": str(source.id),
            "to_account_id": str(destination.id),
            "description": "Move",
        },
    )

    legs = session.scalars(select(Transaction).where(Transaction.description == "Move")).all()
    assert len(legs) == 2
    assert sum(leg.amount_cents for leg in legs) == 0


def test_an_opening_balance_becomes_an_adjustment_not_a_column(session, client):
    """Same rule as everywhere: a balance is the sum of its transactions."""
    response = client.post(
        "/forms/account",
        data={"name": "New Card", "type": "credit_card", "opening_balance": "300.00"},
    )
    assert response.headers.get("HX-Trigger") == "ledger-changed"

    opening = session.scalar(select(Transaction))
    assert opening.type == "adjustment"
    assert opening.amount_cents == -30_000, "a liability opens owing money"


def test_an_asset_opening_balance_is_positive(session, client):
    client.post(
        "/forms/account",
        data={"name": "New Savings", "type": "savings", "opening_balance": "1,500.00"},
    )

    assert session.scalar(select(Transaction)).amount_cents == 150_000


def test_a_blank_budget_limit_removes_the_row_rather_than_storing_zero(session, client, make):
    """Untracked and "you may spend nothing" are different statements."""
    category = make.category("Groceries")

    def budget_rows() -> int:
        return session.scalar(select(func.count()).select_from(Budget))

    client.post(
        "/forms/budgets",
        data={"year": "2026", "month": "9", f"limit_{category.id}": "300.00"},
    )
    assert budget_rows() == 1

    client.post(
        "/forms/budgets",
        data={"year": "2026", "month": "9", f"limit_{category.id}": ""},
    )
    assert budget_rows() == 0


def test_deleting_one_leg_of_a_transfer_is_refused_over_http(session, client, make):
    source = make.account("Chequing")
    destination = make.account("Savings", type="savings")
    client.post(
        "/forms/transaction",
        data={
            "type": "transfer",
            "amount": "50.00",
            "occurred_on": "2026-08-06",
            "account_id": str(source.id),
            "to_account_id": str(destination.id),
        },
    )
    leg = session.scalar(select(Transaction))

    response = client.post(f"/forms/transaction/{leg.id}/delete")

    assert response.status_code == 409
    assert count(session) == 2


def test_deleting_the_whole_transfer_removes_both(session, client, make):
    source = make.account("Chequing")
    destination = make.account("Savings", type="savings")
    client.post(
        "/forms/transaction",
        data={
            "type": "transfer",
            "amount": "50.00",
            "occurred_on": "2026-08-06",
            "account_id": str(source.id),
            "to_account_id": str(destination.id),
        },
    )
    group_id = session.scalar(select(Transaction)).transfer_group_id

    response = client.post(f"/forms/transfer/{group_id}/delete")

    assert response.headers.get("HX-Trigger") == "ledger-changed"
    assert count(session) == 0


def test_changing_type_redraws_the_form_without_validating(session, client, make):
    """A transfer needs two account pickers; an adjustment needs a direction.
    Those rules live in one place rather than being duplicated in JavaScript."""
    make.account()

    response = client.post("/forms/transaction/preview", data={"type": "transfer", "amount": "50"})

    assert 'name="to_account_id"' in response.text
    assert 'name="category_id"' not in response.text
    assert 'value="50"' in response.text, "what was typed must survive the redraw"
    assert count(session) == 0


def test_a_future_date_is_accepted(session, client, make):
    """The decision was to count everything dated in the month, so nothing
    rejects a future date."""
    account = make.account()

    client.post(
        "/forms/transaction",
        data={
            "type": "expense",
            "amount": "10.00",
            "occurred_on": "2099-01-01",
            "account_id": str(account.id),
            "description": "Later",
        },
    )

    assert stored(session, "Later").occurred_on == date(2099, 1, 1)
