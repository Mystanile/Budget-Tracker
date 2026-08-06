import secrets
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app.config import settings
from app.middleware import RequireLogin, SecurityHeaders
from app.routers import (
    accounts,
    auth,
    budgets,
    categories,
    forms,
    goals,
    pages,
    partials,
    reports,
    transactions,
    transfers,
)

BASE_DIR = Path(__file__).resolve().parent

app = FastAPI(title="Budget Tracker")
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")

# Middleware added later sits further out, so SessionMiddleware must come
# second: RequireLogin reads request.session, which does not exist until
# SessionMiddleware has run.
app.add_middleware(RequireLogin)
# Added after RequireLogin, so it wraps it — which means the headers land on
# the login redirects too, not only on pages that made it through.
app.add_middleware(SecurityHeaders)
app.add_middleware(
    SessionMiddleware,
    # A throwaway key when login is off — nothing is being protected, and
    # config.py already refuses to start if auth is on without a real one.
    secret_key=settings.session_secret or secrets.token_urlsafe(32),
    session_cookie="budget_session",
    max_age=settings.session_days * 24 * 60 * 60,
    same_site="lax",
    https_only=settings.cookie_secure,
)

for module in (
    auth,
    accounts,
    categories,
    transactions,
    transfers,
    budgets,
    goals,
    reports,
    forms,
    partials,
    pages,
):
    app.include_router(module.router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
