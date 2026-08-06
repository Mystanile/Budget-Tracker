"""Jinja setup, shared by every page route.

Lives here rather than in main.py so routers can import it without importing
the app itself, which would be a circular import.
"""

from pathlib import Path

from fastapi.templating import Jinja2Templates

from app.config import settings
from app.money import dollars_from_cents, format_cents

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"

templates = Jinja2Templates(directory=TEMPLATES_DIR)


def percent(value: float | None) -> str:
    """Format a percentage: 12.5 becomes '12.5%'."""
    if value is None:
        return "—"
    return f"{value:g}%"


def bar_width(value: float | None) -> str:
    """Clamp a percentage into a usable CSS bar width.

    Spending can exceed its limit and a goal can be overshot, so this number
    is not bounded by 100. A width over 100% would overflow the track, so the
    *bar* caps while the figure printed beside it still reports the truth —
    the visual stops at full, the number keeps counting.

    Returns a bare number so templates read `width: {{ x | bar_width }}%`.
    """
    if value is None:
        return "0"
    return f"{max(0.0, min(value, 100.0)):g}"


# Available in every template without each route having to pass it. Read
# through a lambda rather than captured now, so tests can toggle it.
templates.env.globals["auth_enabled"] = lambda: settings.auth_enabled

# Registering these as filters means templates can write `{{ x | money }}`
# instead of repeating the formatting everywhere.
templates.env.filters["money"] = format_cents
templates.env.filters["dollars"] = dollars_from_cents
templates.env.filters["percent"] = percent
templates.env.filters["bar_width"] = bar_width
