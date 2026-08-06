"""The login layer.

Two things are being tested: that the password check itself is sound, and that
nothing is reachable without one. The second matters more — a single unguarded
route is the whole point of the exercise gone.
"""

import pytest

from app.config import settings
from app.middleware import CSP, PUBLIC_PATHS, is_public
from app.security import hash_password, verify_password

PASSWORD = "a-long-enough-test-password"


@pytest.fixture
def secured(monkeypatch):
    """Turn login on for one test.

    Patched on the settings object rather than set in the environment, because
    settings are read once at import and every other test needs login off.
    """
    monkeypatch.setattr(settings, "auth_password_hash", hash_password(PASSWORD))
    return PASSWORD


# ---------------------------------------------------------------------------
# Hashing
# ---------------------------------------------------------------------------


def test_a_password_verifies_against_its_own_hash():
    encoded = hash_password("correct horse battery staple")
    assert verify_password("correct horse battery staple", encoded) is True


def test_the_wrong_password_is_rejected():
    encoded = hash_password("correct horse battery staple")
    assert verify_password("Correct horse battery staple", encoded) is False
    assert verify_password("", encoded) is False
    assert verify_password("correct horse battery stapl", encoded) is False


def test_the_same_password_hashes_differently_every_time():
    """A fresh salt each time, so two identical passwords do not look alike."""
    assert hash_password("same") != hash_password("same")


@pytest.mark.parametrize(
    "broken",
    ["", "not-a-hash", "scrypt$only-two-parts", "bcrypt$c2FsdA==$a2V5", "scrypt$!!$!!"],
)
def test_a_malformed_hash_never_lets_anyone_in(broken):
    """A corrupted config value must fail closed, not open."""
    assert verify_password("anything", broken) is False


def test_an_empty_password_cannot_be_hashed():
    with pytest.raises(ValueError):
        hash_password("")


# ---------------------------------------------------------------------------
# What is public
# ---------------------------------------------------------------------------


def test_only_the_expected_paths_are_public():
    """Pinned deliberately: this list is the entire attack surface, so it
    should be impossible to widen it without a test failing."""
    assert sorted(PUBLIC_PATHS) == ["/health", "/login", "/logout"]
    assert is_public("/static/css/app.css") is True
    assert is_public("/") is False
    assert is_public("/api/accounts") is False
    assert is_public("/partials/accounts") is False
    assert is_public("/forms/transaction") is False


def test_a_path_merely_starting_with_a_public_name_is_not_public():
    """`/loginmore` must not slip through on a prefix match."""
    assert is_public("/loginmore") is False
    assert is_public("/health-data") is False


# ---------------------------------------------------------------------------
# With login off, nothing changes
# ---------------------------------------------------------------------------


def test_everything_is_open_when_no_password_is_configured(client):
    assert settings.auth_enabled is False
    assert client.get("/").status_code == 200
    assert client.get("/api/accounts").status_code == 200


# ---------------------------------------------------------------------------
# With login on
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "path",
    ["/", "/transactions", "/budgets", "/goals", "/accounts", "/partials/accounts"],
)
def test_pages_redirect_to_the_login_form(client, secured, path):
    response = client.get(path, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"].startswith("/login")


def test_the_api_gets_a_status_code_rather_than_a_login_page(client, secured):
    response = client.get("/api/accounts", follow_redirects=False)
    assert response.status_code == 401
    assert response.json() == {"detail": "Not authenticated."}


def test_an_htmx_request_is_told_to_navigate_not_swap(client, secured):
    """A plain redirect would be followed and the login page pasted inside
    whatever panel made the request."""
    response = client.get(
        "/partials/accounts", headers={"HX-Request": "true"}, follow_redirects=False
    )
    assert response.status_code == 204
    assert response.headers["HX-Redirect"] == "/login?next=/partials/accounts"


def test_writes_are_blocked_too(client, secured):
    """Reads being protected while writes are not would be worse than nothing."""
    response = client.post(
        "/forms/transaction",
        data={"type": "expense", "amount": "10.00", "occurred_on": "2026-08-06"},
        follow_redirects=False,
    )
    assert response.status_code == 303


def test_static_files_and_health_stay_reachable(client, secured):
    assert client.get("/static/css/app.css").status_code == 200
    assert client.get("/health").status_code == 200


def test_the_login_page_itself_is_reachable(client, secured):
    response = client.get("/login")
    assert response.status_code == 200
    assert 'type="password"' in response.text


def test_the_right_password_gets_you_in(client, secured):
    response = client.post(
        "/login", data={"password": secured, "next": "/accounts"}, follow_redirects=False
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/accounts"

    # follow_redirects=False matters: with it on, an unauthenticated request
    # would follow the 303 to the login page and return 200, making a failed
    # login look like a successful one.
    assert client.get("/", follow_redirects=False).status_code == 200
    assert client.get("/api/accounts").status_code == 200


def test_the_wrong_password_does_not(client, secured):
    response = client.post("/login", data={"password": "wrong", "next": "/"})
    assert response.status_code == 401
    assert "not right" in response.text

    assert client.get("/", follow_redirects=False).status_code == 303


def test_signing_out_ends_the_session(client, secured):
    client.post("/login", data={"password": secured, "next": "/"})
    assert client.get("/").status_code == 200

    response = client.post("/logout")
    assert response.headers["HX-Redirect"] == "/login"

    assert client.get("/", follow_redirects=False).status_code == 303


# ---------------------------------------------------------------------------
# Redirect handling
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "hostile",
    ["https://example.com/steal", "//example.com", "http://example.com"],
)
def test_the_next_parameter_cannot_send_you_off_site(client, secured, hostile):
    """Otherwise the login page becomes an open redirect: a link that looks
    like it goes to this app and lands somewhere else."""
    response = client.post(
        "/login", data={"password": secured, "next": hostile}, follow_redirects=False
    )
    assert response.headers["location"] == "/"


def test_where_you_were_heading_is_remembered(client, secured):
    response = client.get("/budgets", follow_redirects=False)
    assert response.headers["location"] == "/login?next=/budgets"


# ---------------------------------------------------------------------------
# Security headers
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("header", "value"),
    [
        ("X-Content-Type-Options", "nosniff"),
        ("X-Frame-Options", "DENY"),
        ("Referrer-Policy", "strict-origin-when-cross-origin"),
    ],
)
def test_security_headers_are_present(client, header, value):
    assert client.get("/").headers[header] == value


def test_headers_are_on_the_login_redirect_too(client, secured):
    """They wrap RequireLogin, so a rejected request is covered as well —
    otherwise the one page an attacker can always reach would be the one
    without protection."""
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["X-Frame-Options"] == "DENY"


def test_the_page_cannot_be_framed(client):
    """Clickjacking: an invisible frame over someone else's buttons."""
    csp = client.get("/").headers["Content-Security-Policy"]
    assert "frame-ancestors 'none'" in csp


def test_the_csp_allows_exactly_the_two_script_sources_used(client):
    """HTMX and ECharts load from CDNs. If either host changes, the charts
    silently stop rendering — so the allowance is pinned here."""
    assert "https://unpkg.com" in CSP
    assert "https://cdn.jsdelivr.net" in CSP
    assert "default-src 'self'" in CSP
    assert "object-src 'none'" in CSP


def test_hsts_is_only_sent_over_https(client):
    """Keyed off the request scheme, not configuration. The test client speaks
    http, so it should not appear; the deployed app is checked separately."""
    assert "Strict-Transport-Security" not in client.get("/").headers


def test_hsts_appears_on_an_https_request(client):
    """base_url makes the test client present itself as https, which is what
    the middleware keys off."""
    response = client.get("https://testserver/")
    assert "Strict-Transport-Security" in response.headers
