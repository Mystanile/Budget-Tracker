"""Every page and panel renders.

Shallow by design: these do not check numbers, only that no template raises.
A broken template is otherwise invisible until someone opens the page, and the
partials are especially easy to break — page and panel render the same file,
so a mistake shows up in two places at once or neither.
"""

import pytest

from app.config import settings


@pytest.mark.parametrize(
    "path",
    ["/", "/transactions", "/budgets", "/goals", "/accounts"],
)
def test_pages_render(client, path):
    response = client.get(path)
    assert response.status_code == 200
    assert "Budget Tracker" in response.text


@pytest.mark.parametrize(
    "path",
    [
        "/partials/overview/stats",
        "/partials/overview/budget",
        "/partials/flow",
        "/partials/net-worth",
        "/partials/recent",
        "/partials/transactions",
        "/partials/budgets",
        "/partials/goals",
        "/partials/accounts",
    ],
)
def test_panels_render_on_their_own(client, path):
    response = client.get(path)
    assert response.status_code == 200


@pytest.mark.parametrize(
    "path",
    [
        "/partials/overview/stats",
        "/partials/overview/budget",
        "/partials/flow",
        "/partials/net-worth",
        "/partials/recent",
        "/partials/transactions",
        "/partials/budgets",
        "/partials/goals",
        "/partials/accounts",
    ],
)
def test_panels_keep_their_own_refresh_subscription(client, path):
    """Panels swap with outerHTML, replacing their own attributes. A fragment
    that omitted them would refresh exactly once and then go inert — silently,
    with no error anywhere."""
    body = client.get(path).text
    assert 'hx-trigger="ledger-changed from:body"' in body
    assert 'hx-swap="outerHTML"' in body


@pytest.mark.parametrize(
    "path",
    ["/forms/transaction", "/forms/account", "/forms/goal", "/forms/category"],
)
def test_dialogs_render(client, path):
    response = client.get(path)
    assert response.status_code == 200
    assert 'role="dialog"' in response.text


def test_the_budget_dialog_renders(client):
    response = client.get("/forms/budgets?year=2026&month=8")
    assert response.status_code == 200
    assert 'role="dialog"' in response.text


def test_health_endpoint(client):
    assert client.get("/health").json() == {"status": "ok"}


@pytest.mark.parametrize(
    ("path", "status"),
    [
        ("/budgets?year=2026&month=13", 422),
        ("/transactions?type=nonsense", 422),
        ("/transactions?offset=-1", 422),
        ("/api/reports/budget?year=2026&month=0", 422),
    ],
)
def test_bad_query_parameters_are_rejected(client, path, status):
    assert client.get(path).status_code == status


def test_the_transactions_pager_never_links_at_a_fragment(client, make):
    """The panel template renders from two paths. Building links from
    request.url would point them at /partials after a refresh, and clicking one
    would replace the whole page with a bare fragment."""
    from datetime import date

    account = make.account()
    for day in range(1, 6):
        make.transaction(account, "expense", -100, date(2026, 8, day))

    body = client.get("/partials/transactions?limit=2").text
    assert "/partials/" not in body.split('<div class="pager">')[-1]


def test_tests_never_touch_the_development_database(engine):
    """A guard on the harness itself.

    If this ever fails, a test run is writing to real financial records.
    """
    assert str(engine.url) != settings.database_url
    assert "test" in str(engine.url)
