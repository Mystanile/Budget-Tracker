"""Login and logout."""

import time
from typing import Annotated

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.responses import Response

from app.config import settings
from app.middleware import SESSION_KEY
from app.security import verify_password
from app.templating import templates

router = APIRouter(tags=["Auth"], include_in_schema=False)

# Added on top of the time scrypt already takes. Not a substitute for a strong
# password — on a serverless host every instance would need its own counter, so
# a real attempt limiter cannot be held in memory. A slow endpoint plus a long
# password is the honest defence here.
FAILED_ATTEMPT_DELAY_SECONDS = 0.25


def _safe_next(candidate: str | None) -> str:
    """Only ever redirect somewhere inside this app.

    Without this check, `/login?next=https://example.com` would turn the login
    page into an open redirect — a link that looks like it goes to your app and
    lands somewhere else.
    """
    if not candidate or not candidate.startswith("/") or candidate.startswith("//"):
        return "/"
    return candidate


@router.get("/login", response_class=HTMLResponse)
def login_form(request: Request, next: str | None = None) -> Response:
    if not settings.auth_enabled or request.session.get(SESSION_KEY):
        return RedirectResponse(_safe_next(next), status_code=303)

    return templates.TemplateResponse(
        request, "login.html", {"next": _safe_next(next), "error": None}
    )


@router.post("/login", response_class=HTMLResponse)
def login(
    request: Request,
    password: Annotated[str, Form()] = "",
    next: Annotated[str, Form()] = "/",
) -> Response:
    destination = _safe_next(next)

    if verify_password(password, settings.auth_password_hash):
        # A fresh session id on login, so a cookie captured beforehand cannot
        # be reused afterwards.
        request.session.clear()
        request.session[SESSION_KEY] = True
        return RedirectResponse(destination, status_code=303)

    time.sleep(FAILED_ATTEMPT_DELAY_SECONDS)
    return templates.TemplateResponse(
        request,
        "login.html",
        {"next": destination, "error": "That password is not right."},
        status_code=401,
    )


@router.post("/logout")
def logout(request: Request) -> Response:
    request.session.clear()
    return Response(status_code=204, headers={"HX-Redirect": "/login"})
