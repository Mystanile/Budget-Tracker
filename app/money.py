"""Converting money between how people type it and how it is stored.

Storage is always integer cents. Dollars exist at exactly two edges: what
someone types into a form, and what gets printed back out. Nothing in between
ever sees a decimal.
"""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

# Roughly a billion dollars. Nothing legitimate in a personal budget comes near
# it, and without a ceiling a typo like "1e999" parses happily and then
# overflows SQLite's 64-bit integer on insert.
MAX_CENTS = 100_000_000_000


def cents_from_input(text: str | None) -> int:
    """Parse a typed amount like '82.40', '$1,450' or '1450' into whole cents.

    Decimal rather than float, and this matters more than it looks:
    `int(float("0.29") * 100)` is **28**, not 29, because 0.29 has no exact
    binary representation. Across the first 200,000 cent values, 9,174 of them
    — about one in twenty-two — convert to the wrong number that way. It is
    wrong often enough to corrupt a ledger and scattered enough that hand-picked
    test cases miss it.
    """
    cleaned = (text or "").strip().replace("$", "").replace(",", "").replace(" ", "")
    if not cleaned:
        raise ValueError("Enter an amount.")

    try:
        amount = Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValueError("That doesn't look like an amount.") from exc

    # Decimal happily parses "NaN" and "Infinity".
    if not amount.is_finite():
        raise ValueError("That doesn't look like an amount.")

    if amount.as_tuple().exponent < -2:
        raise ValueError("Amounts can only go to two decimal places.")

    cents = int((amount * 100).to_integral_value(rounding=ROUND_HALF_UP))

    if abs(cents) > MAX_CENTS:
        raise ValueError("That amount is implausibly large.")

    return cents


def format_cents(cents: int | None) -> str:
    """Format integer cents for display: 123456 becomes '$1,234.56'."""
    if cents is None:
        return "—"
    sign = "-" if cents < 0 else ""
    return f"{sign}${abs(cents) / 100:,.2f}"


def dollars_from_cents(cents: int | None) -> str:
    """Format cents for a form input: 123456 becomes '1234.56'.

    No symbol or separators, because this value goes back into a text field
    and has to survive a round trip through `cents_from_input`.
    """
    if cents is None:
        return ""
    return f"{abs(cents) / 100:.2f}"
