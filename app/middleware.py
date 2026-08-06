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


class SecurityHeaders(BaseHTTPMiddleware):
    """Headers that tell the browser how to treat this site.

    None of these fix a hole in the app; they narrow what a browser will do
    with a response if something else goes wrong. For a page showing bank
    balances that is worth the four lines.
    """

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        headers = response.headers

        # Never guess a content type from the bytes. MIME sniffing is how a
        # file that should be inert gets executed as a script.
        headers.setdefault("X-Content-Type-Options", "nosniff")

        # Clickjacking: without this, any site can put this app in an
        # invisible frame over their own buttons and harvest the clicks.
        headers.setdefault("X-Frame-Options", "DENY")

        # Do not hand the full URL to external sites. Paths here carry account
        # and category ids.
        headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")

        headers.setdefault("Content-Security-Policy", CSP)

        # Keyed off the actual request scheme rather than a config flag: a
        # browser is required to ignore HSTS received over plain http anyway,
        # so sending it from a local dev server is noise at best. uvicorn runs
        # with --proxy-headers in the container, so this sees https behind the
        # host's TLS termination.
        if request.url.scheme == "https":
            headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")

        return response


# 'unsafe-inline' is present for a reason rather than laziness: the theme is
# applied by an inline script in <head> (deferring it flashes the wrong theme
# on every load), dialogs close via inline onclick, and the templates set
# widths with style attributes. Jinja autoescapes, and no user input is ever
# rendered as HTML, so the injection surface this would otherwise cover is
# already closed.
CSP = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self' 'unsafe-inline' https://unpkg.com https://cdn.jsdelivr.net",
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data:",
        "connect-src 'self'",
        "form-action 'self'",
        "base-uri 'self'",
        "frame-ancestors 'none'",
        "object-src 'none'",
    ]
)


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
