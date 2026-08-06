"""What the database itself refuses to store.

These are the invariants that hold even if every line of application code is
wrong. They matter most for the sign convention: `balance = SUM(amount_cents)`
is only true while an expense cannot be positive.
"""

from datetime import date

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError


def rejected(session, sql, **params):
    """Assert a statement is refused, then leave the session usable."""
    with pytest.raises(IntegrityError):
        session.execute(text(sql), params)
        session.flush()
    session.rollback()


@pytest.fixture
def seeded(session, make):
    account = make.account("Chequing")
    category = make.category("Groceries")
    return {"account": account.id, "category": category.id}


# ---------------------------------------------------------------------------
# The sign convention
# ---------------------------------------------------------------------------


def test_an_expense_cannot_be_positive(session, seeded):
    rejected(
        session,
        "INSERT INTO transactions (account_id, type, amount_cents, occurred_on)"
        " VALUES (:a, 'expense', 5000, '2026-08-06')",
        a=seeded["account"],
    )


def test_income_cannot_be_negative(session, seeded):
    rejected(
        session,
        "INSERT INTO transactions (account_id, type, amount_cents, occurred_on)"
        " VALUES (:a, 'income', -5000, '2026-08-06')",
        a=seeded["account"],
    )


def test_a_refund_cannot_be_negative(session, seeded):
    rejected(
        session,
        "INSERT INTO transactions (account_id, type, amount_cents, occurred_on)"
        " VALUES (:a, 'refund', -5000, '2026-08-06')",
        a=seeded["account"],
    )


def test_an_adjustment_may_go_either_way(session, seeded):
    """The one type whose sign is not implied by the type."""
    for amount in (5_000, -5_000):
        session.execute(
            text(
                "INSERT INTO transactions (account_id, type, amount_cents, occurred_on)"
                " VALUES (:a, 'adjustment', :amount, '2026-08-06')"
            ),
            {"a": seeded["account"], "amount": amount},
        )
    session.commit()


def test_a_zero_value_transaction_is_always_a_mistake(session, seeded):
    rejected(
        session,
        "INSERT INTO transactions (account_id, type, amount_cents, occurred_on)"
        " VALUES (:a, 'adjustment', 0, '2026-08-06')",
        a=seeded["account"],
    )


# ---------------------------------------------------------------------------
# Type rules
# ---------------------------------------------------------------------------


def test_an_unknown_transaction_type_is_rejected(session, seeded):
    rejected(
        session,
        "INSERT INTO transactions (account_id, type, amount_cents, occurred_on)"
        " VALUES (:a, 'rebate', 5000, '2026-08-06')",
        a=seeded["account"],
    )


def test_a_transfer_must_carry_a_group(session, seeded):
    rejected(
        session,
        "INSERT INTO transactions (account_id, type, amount_cents, occurred_on)"
        " VALUES (:a, 'transfer', -5000, '2026-08-06')",
        a=seeded["account"],
    )


def test_only_a_transfer_may_carry_a_group(session, seeded):
    rejected(
        session,
        "INSERT INTO transactions"
        " (account_id, type, amount_cents, occurred_on, transfer_group_id)"
        " VALUES (:a, 'adjustment', 5000, '2026-08-06', 'abc')",
        a=seeded["account"],
    )


def test_a_transfer_cannot_be_categorised(session, seeded):
    """Transfers are movements, not spending."""
    rejected(
        session,
        "INSERT INTO transactions"
        " (account_id, type, amount_cents, occurred_on, category_id, transfer_group_id)"
        " VALUES (:a, 'transfer', -5000, '2026-08-06', :c, 'abc')",
        a=seeded["account"],
        c=seeded["category"],
    )


def test_an_adjustment_cannot_be_categorised(session, seeded):
    rejected(
        session,
        "INSERT INTO transactions"
        " (account_id, type, amount_cents, occurred_on, category_id)"
        " VALUES (:a, 'adjustment', 5000, '2026-08-06', :c)",
        a=seeded["account"],
        c=seeded["category"],
    )


# ---------------------------------------------------------------------------
# Referential integrity
# ---------------------------------------------------------------------------


def test_a_transaction_needs_a_real_account(session):
    """Foreign keys are off by default in SQLite; this proves they are on."""
    rejected(
        session,
        "INSERT INTO transactions (account_id, type, amount_cents, occurred_on)"
        " VALUES (999999, 'adjustment', 5000, '2026-08-06')",
    )


def test_an_account_with_history_cannot_be_deleted(session, make):
    account = make.account("Chequing")
    make.transaction(account, "adjustment", 1_000, date(2026, 8, 1))

    rejected(session, "DELETE FROM accounts WHERE id = :a", a=account.id)


def test_a_category_with_transactions_cannot_be_deleted(session, make):
    account = make.account()
    category = make.category("Groceries")
    make.spend(account, category, 1_000, date(2026, 8, 1))

    rejected(session, "DELETE FROM categories WHERE id = :c", c=category.id)


def test_deleting_a_category_takes_its_budgets_with_it(session, make):
    """A limit for a category that no longer exists is noise."""
    category = make.category("Gifts")
    make.budget(category, 2026, 8, 10_000)

    session.execute(text("DELETE FROM categories WHERE id = :c"), {"c": category.id})
    session.commit()

    remaining = session.execute(text("SELECT COUNT(*) FROM budgets")).scalar()
    assert remaining == 0


def test_deleting_a_goal_keeps_the_money_that_funded_it(session, make):
    """The transfer still happened; it just stops counting toward a goal."""
    account = make.account()
    goal = make.goal("Trip")
    transaction = make.transaction(account, "income", 5_000, date(2026, 8, 1), goal=goal)

    session.execute(text("DELETE FROM goals WHERE id = :g"), {"g": goal.id})
    session.commit()

    row = session.execute(
        text("SELECT goal_id FROM transactions WHERE id = :t"), {"t": transaction.id}
    ).one()
    assert row.goal_id is None


# ---------------------------------------------------------------------------
# Uniqueness and ranges
# ---------------------------------------------------------------------------


def test_account_names_are_unique(session, make):
    make.account("Chequing")
    rejected(session, "INSERT INTO accounts (name, type) VALUES ('Chequing', 'savings')")


def test_a_category_name_may_repeat_across_kinds(session, make):
    """ "Other" is a plausible name for both an expense and an income category."""
    make.category("Other", kind="expense")
    make.category("Other", kind="income")

    count = session.execute(text("SELECT COUNT(*) FROM categories WHERE name = 'Other'")).scalar()
    assert count == 2


def test_a_category_cannot_be_budgeted_twice_in_one_month(session, make):
    category = make.category("Groceries")
    make.budget(category, 2026, 8, 60_000)

    rejected(
        session,
        "INSERT INTO budgets (category_id, year, month, limit_cents) VALUES (:c, 2026, 8, 1)",
        c=category.id,
    )


def test_the_same_category_may_be_budgeted_in_different_months(session, make):
    category = make.category("Groceries")
    make.budget(category, 2026, 8, 60_000)
    make.budget(category, 2026, 9, 65_000)

    count = session.execute(text("SELECT COUNT(*) FROM budgets")).scalar()
    assert count == 2


@pytest.mark.parametrize("month", [0, 13, -1])
def test_a_budget_month_must_be_a_real_month(session, make, month):
    category = make.category("Groceries")
    rejected(
        session,
        "INSERT INTO budgets (category_id, year, month, limit_cents) VALUES (:c, 2026, :m, 1000)",
        c=category.id,
        m=month,
    )


def test_a_budget_limit_cannot_be_negative(session, make):
    category = make.category("Groceries")
    rejected(
        session,
        "INSERT INTO budgets (category_id, year, month, limit_cents) VALUES (:c, 2026, 8, -1)",
        c=category.id,
    )


def test_a_goal_target_must_be_positive(session):
    rejected(session, "INSERT INTO goals (name, target_cents) VALUES ('Nothing', 0)")


def test_an_unknown_account_type_is_rejected(session):
    rejected(session, "INSERT INTO accounts (name, type) VALUES ('Crypto', 'wallet')")


def test_an_unknown_category_kind_is_rejected(session):
    rejected(session, "INSERT INTO categories (name, kind) VALUES ('Odd', 'savings')")
