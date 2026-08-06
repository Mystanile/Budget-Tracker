"""Balances, net worth, goal progress and the flow diagram."""

from datetime import date

from app.services.reporting import (
    account_balances,
    goal_progress,
    money_flow,
    net_worth,
    net_worth_history,
)

# ---------------------------------------------------------------------------
# Balances and net worth
# ---------------------------------------------------------------------------


def test_a_balance_is_the_sum_of_its_transactions(session, make):
    account = make.account("Chequing")
    make.transaction(account, "adjustment", 240_000, date(2026, 6, 1))
    make.transaction(account, "income", 420_000, date(2026, 7, 1))
    make.transaction(account, "expense", -145_000, date(2026, 7, 1))

    balances = {row["name"]: row["balance_cents"] for row in account_balances(session)}
    assert balances["Chequing"] == 515_000


def test_an_account_with_no_transactions_shows_zero_rather_than_vanishing(session, make):
    """Same outer-join trap as the budget report."""
    make.account("Brand New")

    balances = {row["name"]: row["balance_cents"] for row in account_balances(session)}
    assert balances == {"Brand New": 0}


def test_net_worth_is_a_plain_sum_because_liabilities_are_negative(session, make):
    """No sign flipping anywhere — that is the whole point of storing a card's
    balance negative."""
    chequing = make.account("Chequing")
    card = make.account("Visa", type="credit_card")
    make.transaction(chequing, "adjustment", 759_683, date(2026, 6, 1))
    make.transaction(card, "adjustment", -52_584, date(2026, 6, 1))

    worth = net_worth(session)

    assert worth["assets_cents"] == 759_683
    assert worth["liabilities_cents"] == 52_584, "reported positive; 'owed' reads better"
    assert worth["net_worth_cents"] == 707_099
    assert worth["account_count"] == 2


def test_a_credit_card_is_a_liability_and_everything_else_is_not(session, make):
    make.account("Chequing", type="chequing")
    make.account("Savings", type="savings")
    make.account("TFSA", type="investment")
    make.account("Visa", type="credit_card")

    classes = {row["name"]: row["is_liability"] for row in account_balances(session)}
    assert classes == {
        "Chequing": False,
        "Savings": False,
        "TFSA": False,
        "Visa": True,
    }


# ---------------------------------------------------------------------------
# Net worth over time
# ---------------------------------------------------------------------------


def test_history_carries_a_quiet_month_forward(session, make):
    """A month with no transactions must still get a point, or the series
    develops a gap and the chart draws a straight line through nothing."""
    account = make.account()
    make.transaction(account, "adjustment", 100_000, date(2026, 1, 15))
    # Nothing at all in February.
    make.transaction(account, "adjustment", 50_000, date(2026, 3, 10))

    points = net_worth_history(session, months=12, today=date(2026, 3, 31))["points"]
    by_period = {p["period"]: p["net_worth_cents"] for p in points}

    assert by_period["2026-01"] == 100_000
    assert by_period["2026-02"] == 100_000, "quiet month keeps the previous balance"
    assert by_period["2026-03"] == 150_000


def test_the_last_point_matches_the_live_net_worth(session, make):
    account = make.account()
    card = make.account("Visa", type="credit_card")
    make.transaction(account, "adjustment", 300_000, date(2026, 5, 1))
    make.transaction(card, "adjustment", -20_000, date(2026, 6, 1))

    points = net_worth_history(session, months=12, today=date(2026, 6, 30))["points"]

    assert points[-1]["net_worth_cents"] == net_worth(session)["net_worth_cents"]


def test_history_is_empty_when_there_is_nothing_to_plot(session):
    assert net_worth_history(session)["points"] == []


def test_history_is_capped_to_the_requested_window(session, make):
    account = make.account()
    for month in range(1, 13):
        make.transaction(account, "adjustment", 1_000, date(2026, month, 5))

    points = net_worth_history(session, months=3, today=date(2026, 12, 31))["points"]

    assert len(points) == 3
    assert [p["period"] for p in points] == ["2026-10", "2026-11", "2026-12"]


# ---------------------------------------------------------------------------
# Goal progress
# ---------------------------------------------------------------------------


def test_two_goals_funded_from_one_account_report_separately(session, make):
    """The case that breaks any design where progress is an account balance."""
    chequing = make.account("Chequing")
    savings = make.account("Savings", type="savings")
    emergency = make.goal("Emergency Fund", target_cents=1_000_000, account=savings)
    trip = make.goal("Japan Trip", target_cents=400_000, account=savings)

    make.transaction(savings, "adjustment", 500_000, date(2026, 6, 1))
    make.transaction(
        savings, "transfer", 150_000, date(2026, 7, 2), goal=emergency, transfer_group_id="g1"
    )
    make.transaction(chequing, "transfer", -150_000, date(2026, 7, 2), transfer_group_id="g1")
    make.transaction(
        savings, "transfer", 50_000, date(2026, 7, 16), goal=trip, transfer_group_id="g2"
    )
    make.transaction(chequing, "transfer", -50_000, date(2026, 7, 16), transfer_group_id="g2")

    progress = {row["name"]: row for row in goal_progress(session)}

    assert progress["Emergency Fund"]["contributed_cents"] == 150_000
    assert progress["Japan Trip"]["contributed_cents"] == 50_000
    assert progress["Emergency Fund"]["account_balance_cents"] == 700_000
    assert progress["Japan Trip"]["account_balance_cents"] == 700_000


def test_untagged_money_in_the_linked_account_does_not_count(session, make):
    savings = make.account("Savings", type="savings")
    goal = make.goal("Emergency Fund", target_cents=1_000_000, account=savings)
    make.transaction(savings, "adjustment", 500_000, date(2026, 6, 1))
    make.transaction(savings, "income", 20_000, date(2026, 7, 1), goal=goal)

    row = goal_progress(session, goal_id=goal.id)[0]

    assert row["contributed_cents"] == 20_000
    assert row["account_balance_cents"] == 520_000


def test_progress_past_the_target_is_not_capped(session, make):
    """Overshooting should read as 130%, not a suspiciously tidy 100%."""
    savings = make.account("Savings", type="savings")
    goal = make.goal("New Bike", target_cents=100_000, account=savings)
    make.transaction(savings, "income", 130_000, date(2026, 8, 1), goal=goal)

    row = goal_progress(session, goal_id=goal.id)[0]

    assert row["percent_complete"] == 130.0
    assert row["is_complete"] is True
    assert row["remaining_cents"] == -30_000, "negative shows the surplus"


def test_a_goal_with_no_contributions_still_appears(session, make):
    goal = make.goal("Untouched", target_cents=500_000)

    row = goal_progress(session, goal_id=goal.id)[0]

    assert row["contributed_cents"] == 0
    assert row["percent_complete"] == 0.0
    assert row["is_complete"] is False


def test_a_goal_with_no_linked_account_has_no_balance(session, make):
    """Null rather than zero — zero would read as a real, empty account."""
    goal = make.goal("Standalone", target_cents=100_000)

    row = goal_progress(session, goal_id=goal.id)[0]
    assert row["account_balance_cents"] is None


def test_the_countdown_only_exists_when_asked_for(session, make):
    """`today` is a parameter so the calculation stays a pure function of the
    ledger; leaving it out means no clock dependency at all."""
    goal = make.goal("Trip", target_cents=100_000, target_date=date(2026, 9, 1))

    assert goal_progress(session, goal_id=goal.id)[0]["days_remaining"] is None
    dated = goal_progress(session, goal_id=goal.id, today=date(2026, 8, 6))[0]
    assert dated["days_remaining"] == 26


def test_a_passed_target_date_counts_backwards(session, make):
    goal = make.goal("Late", target_cents=100_000, target_date=date(2026, 8, 1))

    row = goal_progress(session, goal_id=goal.id, today=date(2026, 8, 6))[0]
    assert row["days_remaining"] == -5


# ---------------------------------------------------------------------------
# Money flow
# ---------------------------------------------------------------------------


def test_the_flow_diagram_balances_at_the_hub(session, make):
    """Income rarely equals spending, so the difference becomes its own node.
    Without it the two sides silently disagree."""
    account = make.account()
    salary = make.category("Salary", kind="income")
    rent = make.category("Rent")

    make.transaction(account, "income", 420_000, date(2026, 7, 1), category=salary)
    make.spend(account, rent, 145_000, date(2026, 7, 1))

    flow = money_flow(session, 2026, 7)
    into_hub = sum(link["value"] for link in flow["links"] if link["target"] == "Budget")
    out_of_hub = sum(link["value"] for link in flow["links"] if link["source"] == "Budget")

    assert into_hub == out_of_hub
    assert "Unspent" in {node["name"] for node in flow["nodes"]}


def test_overspending_shows_as_drawn_from_savings(session, make):
    account = make.account()
    salary = make.category("Salary", kind="income")
    rent = make.category("Rent")

    make.transaction(account, "income", 100_000, date(2026, 7, 1), category=salary)
    make.spend(account, rent, 145_000, date(2026, 7, 1))

    flow = money_flow(session, 2026, 7)
    names = {node["name"] for node in flow["nodes"]}
    into_hub = sum(link["value"] for link in flow["links"] if link["target"] == "Budget")
    out_of_hub = sum(link["value"] for link in flow["links"] if link["source"] == "Budget")

    assert "From savings" in names
    assert into_hub == out_of_hub


def test_transfers_never_appear_in_the_flow(session, make):
    chequing = make.account("Chequing")
    savings = make.account("Savings", type="savings")
    salary = make.category("Salary", kind="income")
    make.transaction(chequing, "income", 100_000, date(2026, 7, 1), category=salary)
    make.transaction(chequing, "transfer", -50_000, date(2026, 7, 2), transfer_group_id="g1")
    make.transaction(savings, "transfer", 50_000, date(2026, 7, 2), transfer_group_id="g1")

    flow = money_flow(session, 2026, 7)

    assert flow["total_spend_cents"] == 0
    assert flow["total_income_cents"] == 100_000


def test_every_node_knows_which_side_it_hangs_on(session, make):
    """Without `side`, right-hand labels are drawn past the canvas edge and
    clipped — silently, leaving those nodes unnamed."""
    account = make.account()
    salary = make.category("Salary", kind="income")
    rent = make.category("Rent")
    make.transaction(account, "income", 420_000, date(2026, 7, 1), category=salary)
    make.spend(account, rent, 145_000, date(2026, 7, 1))

    nodes = {node["name"]: node for node in money_flow(session, 2026, 7)["nodes"]}

    assert nodes["Salary"]["side"] == "left"
    assert nodes["Budget"]["side"] == "hub"
    assert nodes["Rent"]["side"] == "right"
    assert nodes["Unspent"]["side"] == "right"


def test_an_over_budget_category_is_flagged_in_the_flow(session, make):
    account = make.account()
    salary = make.category("Salary", kind="income")
    utilities = make.category("Utilities")
    make.budget(utilities, 2026, 7, 15_000)
    make.transaction(account, "income", 420_000, date(2026, 7, 1), category=salary)
    make.spend(account, utilities, 15_612, date(2026, 7, 4))

    nodes = {node["name"]: node for node in money_flow(session, 2026, 7)["nodes"]}
    assert nodes["Utilities"]["role"] == "over"


def test_every_link_points_at_a_node_that_exists(session, make):
    """A dangling link makes the chart library fail in a way that is hard to
    trace back to the data."""
    account = make.account()
    salary = make.category("Salary", kind="income")
    rent = make.category("Rent")
    make.transaction(account, "income", 420_000, date(2026, 7, 1), category=salary)
    make.spend(account, rent, 145_000, date(2026, 7, 1))

    flow = money_flow(session, 2026, 7)
    names = {node["name"] for node in flow["nodes"]}

    for link in flow["links"]:
        assert link["source"] in names
        assert link["target"] in names
        assert link["value"] > 0, "a zero-width flow has nothing to draw"


def test_a_net_refunded_category_is_left_out_of_the_flow(session, make):
    """It has no width, so drawing it would mean a zero or negative flow."""
    account = make.account()
    salary = make.category("Salary", kind="income")
    groceries = make.category("Groceries")
    make.transaction(account, "income", 420_000, date(2026, 7, 1), category=salary)
    make.spend(account, groceries, 1_000, date(2026, 7, 5))
    make.transaction(account, "refund", 3_000, date(2026, 7, 8), category=groceries)

    flow = money_flow(session, 2026, 7)
    assert "Groceries" not in {node["name"] for node in flow["nodes"]}
