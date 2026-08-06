"""Spend against limit — the calculation the whole app exists to get right."""

from datetime import date

from app.services.reporting import month_bounds, monthly_budget_report


def line_for(report, name):
    return next(line for line in report["categories"] if line["category_name"] == name)


# ---------------------------------------------------------------------------
# The boundary
# ---------------------------------------------------------------------------


def test_spending_exactly_the_limit_is_not_over(session, make):
    """The decision was `spent > limit`, not `>=`."""
    account = make.account()
    groceries = make.category("Groceries")
    make.budget(groceries, 2026, 7, 60_000)
    make.spend(account, groceries, 60_000, date(2026, 7, 10))

    line = line_for(monthly_budget_report(session, 2026, 7), "Groceries")

    assert line["spent_cents"] == 60_000
    assert line["remaining_cents"] == 0
    assert line["is_over"] is False


def test_one_cent_over_the_limit_is_over(session, make):
    account = make.account()
    groceries = make.category("Groceries")
    make.budget(groceries, 2026, 7, 60_000)
    make.spend(account, groceries, 60_001, date(2026, 7, 10))

    line = line_for(monthly_budget_report(session, 2026, 7), "Groceries")

    assert line["is_over"] is True
    assert line["remaining_cents"] == -1


# ---------------------------------------------------------------------------
# The LEFT JOIN trap
# ---------------------------------------------------------------------------


def test_a_budgeted_category_with_no_spending_still_appears(session, make):
    """The bug this guards against produces no error, just a missing row.

    The filters on the transaction join have to live in its ON clause. Moved
    to a WHERE, they discard the null rows the outer join invented, silently
    turning it into an inner join — and every category you did not spend in
    vanishes from the report.
    """
    make.budget(make.category("Groceries"), 2026, 7, 60_000)

    report = monthly_budget_report(session, 2026, 7)
    line = line_for(report, "Groceries")

    assert line["spent_cents"] == 0
    assert line["remaining_cents"] == 60_000
    assert line["is_over"] is False


def test_categories_spent_in_other_months_still_show_zero(session, make):
    """A near miss of the same bug: the date filter must not drop the row."""
    account = make.account()
    groceries = make.category("Groceries")
    make.budget(groceries, 2026, 7, 60_000)
    make.spend(account, groceries, 5_000, date(2026, 6, 30))

    line = line_for(monthly_budget_report(session, 2026, 7), "Groceries")
    assert line["spent_cents"] == 0


# ---------------------------------------------------------------------------
# What counts as spending
# ---------------------------------------------------------------------------


def test_a_refund_reduces_spend_rather_than_adding_income(session, make):
    account = make.account()
    groceries = make.category("Groceries")
    make.budget(groceries, 2026, 7, 60_000)
    make.spend(account, groceries, 50_000, date(2026, 7, 5))
    make.transaction(account, "refund", 4_000, date(2026, 7, 8), category=groceries)

    line = line_for(monthly_budget_report(session, 2026, 7), "Groceries")
    assert line["spent_cents"] == 46_000


def test_a_transfer_never_counts_as_spending(session, make):
    """Paying a credit card repays purchases already recorded as expenses.

    Counting the payment again is the double-count this data model exists to
    prevent.
    """
    chequing = make.account("Chequing")
    card = make.account("Visa", type="credit_card")
    groceries = make.category("Groceries")
    make.budget(groceries, 2026, 7, 60_000)
    make.spend(card, groceries, 20_000, date(2026, 7, 5))

    make.transaction(chequing, "transfer", -20_000, date(2026, 7, 20), transfer_group_id="g1")
    make.transaction(card, "transfer", 20_000, date(2026, 7, 20), transfer_group_id="g1")

    report = monthly_budget_report(session, 2026, 7)
    assert line_for(report, "Groceries")["spent_cents"] == 20_000
    assert report["total_spent_cents"] == 20_000


def test_income_and_adjustments_do_not_count_as_spending(session, make):
    account = make.account()
    groceries = make.category("Groceries")
    salary = make.category("Salary", kind="income")
    make.budget(groceries, 2026, 7, 60_000)

    make.spend(account, groceries, 10_000, date(2026, 7, 5))
    make.transaction(account, "income", 400_000, date(2026, 7, 1), category=salary)
    make.transaction(account, "adjustment", 25_000, date(2026, 7, 28))

    report = monthly_budget_report(session, 2026, 7)
    assert report["total_spent_cents"] == 10_000


# ---------------------------------------------------------------------------
# Untracked spending
# ---------------------------------------------------------------------------


def test_a_category_with_no_limit_is_unbudgeted_not_zero(session, make):
    """No budget row means untracked, which is not the same as a limit of zero."""
    account = make.account()
    gifts = make.category("Gifts")
    make.spend(account, gifts, 7_500, date(2026, 7, 12))

    report = monthly_budget_report(session, 2026, 7)

    assert [line["category_name"] for line in report["categories"]] == []
    assert report["unbudgeted"] == [
        {"category_id": gifts.id, "category_name": "Gifts", "spent_cents": 7_500}
    ]


def test_unbudgeted_spending_counts_against_the_monthly_total(session, make):
    """The decision was that untracked categories still eat the overall total."""
    account = make.account()
    groceries = make.category("Groceries")
    gifts = make.category("Gifts")
    make.budget(groceries, 2026, 7, 60_000)
    make.spend(account, groceries, 20_000, date(2026, 7, 5))
    make.spend(account, gifts, 7_500, date(2026, 7, 12))

    report = monthly_budget_report(session, 2026, 7)

    assert report["total_limit_cents"] == 60_000
    assert report["budgeted_spent_cents"] == 20_000
    assert report["unbudgeted_spent_cents"] == 7_500
    assert report["total_spent_cents"] == 27_500
    assert report["total_remaining_cents"] == 32_500


def test_spending_with_no_category_at_all_is_still_counted(session, make):
    """The category-driven query cannot see these rows, so they are summed
    separately. Leaving them out would make the report disagree with the ledger."""
    account = make.account()
    make.transaction(account, "expense", -3_300, date(2026, 7, 9))

    report = monthly_budget_report(session, 2026, 7)

    assert report["uncategorised_spent_cents"] == 3_300
    assert report["total_spent_cents"] == 3_300


def test_the_totals_always_reconcile(session, make):
    account = make.account()
    tracked = make.category("Groceries")
    untracked = make.category("Gifts")
    make.budget(tracked, 2026, 7, 60_000)
    make.spend(account, tracked, 12_345, date(2026, 7, 3))
    make.spend(account, untracked, 6_789, date(2026, 7, 4))
    make.transaction(account, "expense", -1_111, date(2026, 7, 5))

    report = monthly_budget_report(session, 2026, 7)

    assert (
        report["budgeted_spent_cents"] + report["unbudgeted_spent_cents"]
        == report["total_spent_cents"]
    )
    assert (
        report["total_limit_cents"] - report["total_spent_cents"] == report["total_remaining_cents"]
    )


# ---------------------------------------------------------------------------
# Month boundaries
# ---------------------------------------------------------------------------


def test_month_bounds_cover_the_whole_month():
    assert month_bounds(2026, 7) == (date(2026, 7, 1), date(2026, 7, 31))
    assert month_bounds(2026, 2) == (date(2026, 2, 1), date(2026, 2, 28))
    assert month_bounds(2024, 2) == (date(2024, 2, 1), date(2024, 2, 29))
    assert month_bounds(2026, 12) == (date(2026, 12, 1), date(2026, 12, 31))


def test_the_first_and_last_day_are_both_inside_the_month(session, make):
    """An off-by-one here loses a day's spending at one end or the other."""
    account = make.account()
    groceries = make.category("Groceries")
    make.budget(groceries, 2026, 7, 100_000)

    make.spend(account, groceries, 1_000, date(2026, 6, 30))
    make.spend(account, groceries, 2_000, date(2026, 7, 1))
    make.spend(account, groceries, 4_000, date(2026, 7, 31))
    make.spend(account, groceries, 8_000, date(2026, 8, 1))

    line = line_for(monthly_budget_report(session, 2026, 7), "Groceries")
    assert line["spent_cents"] == 6_000


def test_february_in_a_leap_year_includes_the_29th(session, make):
    account = make.account()
    groceries = make.category("Groceries")
    make.budget(groceries, 2024, 2, 100_000)
    make.spend(account, groceries, 5_000, date(2024, 2, 29))

    line = line_for(monthly_budget_report(session, 2024, 2), "Groceries")
    assert line["spent_cents"] == 5_000


def test_a_future_dated_transaction_in_the_month_counts(session, make):
    """The decision was to count everything dated in the month, so the report
    is a pure function of (year, month) and never depends on today."""
    account = make.account()
    groceries = make.category("Groceries")
    make.budget(groceries, 2099, 1, 100_000)
    make.spend(account, groceries, 9_900, date(2099, 1, 25))

    line = line_for(monthly_budget_report(session, 2099, 1), "Groceries")
    assert line["spent_cents"] == 9_900


# ---------------------------------------------------------------------------
# Degenerate cases
# ---------------------------------------------------------------------------


def test_a_zero_limit_has_no_meaningful_percentage(session, make):
    """percent_used must be null rather than a division by zero, and the
    template renders `width: 0%` from it rather than `width: none%`."""
    account = make.account()
    groceries = make.category("Groceries")
    make.budget(groceries, 2026, 7, 0)
    make.spend(account, groceries, 500, date(2026, 7, 5))

    line = line_for(monthly_budget_report(session, 2026, 7), "Groceries")
    assert line["percent_used"] is None
    assert line["is_over"] is True


def test_a_month_with_nothing_in_it_returns_zeroes(session):
    report = monthly_budget_report(session, 2020, 1)

    assert report["categories"] == []
    assert report["unbudgeted"] == []
    assert report["total_spent_cents"] == 0
    assert report["total_limit_cents"] == 0
    assert report["is_over"] is False


def test_refunds_exceeding_spend_leave_the_category_negative(session, make):
    """Not an error: you can be net-refunded in a month."""
    account = make.account()
    groceries = make.category("Groceries")
    make.budget(groceries, 2026, 7, 60_000)
    make.spend(account, groceries, 1_000, date(2026, 7, 5))
    make.transaction(account, "refund", 3_000, date(2026, 7, 8), category=groceries)

    line = line_for(monthly_budget_report(session, 2026, 7), "Groceries")
    assert line["spent_cents"] == -2_000
    assert line["is_over"] is False
