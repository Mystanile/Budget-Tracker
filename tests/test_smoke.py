"""Minimal checks that the app boots and the tooling is wired correctly.

The real test suite arrives in Phase 4 (Tasks 23-25); this exists so that
`pytest` has something to run and the pythonpath config is actually verified.
"""

from fastapi.testclient import TestClient

from app.config import settings
from app.main import app

client = TestClient(app)


def test_health_endpoint_returns_ok():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_index_page_renders():
    response = client.get("/")
    assert response.status_code == 200
    assert "Budget Tracker" in response.text


def test_settings_default_to_a_sqlite_url():
    assert settings.database_url.startswith("sqlite:///")
