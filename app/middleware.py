"""Require a login for everything that isn't explicitly public.

A middleware rather than a dependency on each route, deliberately. A dependency
protects the routes someone remembered to decorate; this protects everything
and names the handful of exceptions in one visible list. Adding a new page
cannot accidentally leave it open.
"""

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse, Response

from app.config import settings

SESSION_KEY = "authenticated"

# Everything else needs a session.
PUBLIC_PATHS = frozenset({"/login", "/logout", "/health"})
PUBLIC_PREFIXES = ("/static/",)


def is_public(path: str) -> bool:
    return path in PUBLIC_PATHS or path.startswith(PUBLIC_PREFIXES)


class RequireLogin(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        # Read at request time rather than when the middleware is added, so
        # configuration is not baked in at import.
        if not settings.auth_enabled:
            return await call_next(request)

        if is_public(request.url.path) or request.session.get(SESSION_KEY):
            return await call_next(request)

        return _rejection(request)


def _rejection(request: Request) -> Response:
    """Turn "not logged in" into whatever the caller can actually use."""
    # An API caller wants a status code, not a login page.
    if request.url.path.startswith("/api/"):
        return JSONResponse({"detail": "Not authenticated."}, status_code=401)

    login_url = f"/login?next={request.url.path}"

    # HTMX follows a redirect and swaps the result into whatever target the
    # request named — which would paste a login page inside a panel. This
    # header tells it to navigate the whole window instead.
    if request.headers.get("HX-Request"):
        return Response(status_code=204, headers={"HX-Redirect": login_url})

    return RedirectResponse(login_url, status_code=303)
