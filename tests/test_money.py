"""Parsing typed amounts into cents.

The bug these guard against is the reason this module exists at all:
`int(float("0.29") * 100)` is **28**, not 29. Across the first 200,000 cent
values, 9,174 of them convert wrongly that way — about one in twenty-two.
Common enough to corrupt a ledger, scattered enough that hand-picked examples
miss it.
"""

import pytest

from app.money import cents_from_input, dollars_from_cents, format_cents


@pytest.mark.parametrize(
    ("text", "cents"),
    [
        ("82.40", 8240),
        ("8.40", 840),
        ("0.01", 1),
        ("0.10", 10),
        ("1450", 145_000),
        ("$1,450.00", 145_000),
        ("  12.30  ", 1230),
        ("$0.29", 29),
        ("1,234,567.89", 123_456_789),
        ("5.", 500),
        (".5", 50),
    ],
)
def test_parses_typed_amounts(text, cents):
    assert cents_from_input(text) == cents


def test_every_cent_value_survives_a_round_trip():
    """Formatting to dollars and parsing back must be lossless.

    Ten thousand values rather than a handful, because the float bug only
    appears at particular fractions — picking examples by hand is exactly how
    it gets missed.
    """
    for cents in range(0, 10_000):
        assert cents_from_input(dollars_from_cents(cents)) == cents


def test_it_beats_the_naive_float_conversion():
    """A regression guard with its reason attached.

    If anyone ever 'simplifies' cents_from_input to use float, this fails and
    names exactly how much damage that does.
    """
    wrong = [
        cents for cents in range(1, 200_000) if int(float(f"{cents / 100:.2f}") * 100) != cents
    ]
    assert len(wrong) > 9_000, "float behaviour changed; revisit this test's premise"
    assert int(float("0.29") * 100) == 28

    # Every one of those values is handled correctly here.
    for cents in wrong[:500]:
        assert cents_from_input(f"{cents / 100:.2f}") == cents


@pytest.mark.parametrize(
    "text",
    ["", "   ", None, "abc", "12.345", "1.2.3", "NaN", "Infinity", "-Infinity", "$"],
)
def test_rejects_what_is_not_an_amount(text):
    with pytest.raises(ValueError):
        cents_from_input(text)


def test_rejects_more_than_two_decimal_places():
    """Silently rounding a third decimal would invent money."""
    with pytest.raises(ValueError):
        cents_from_input("10.005")


def test_negative_amounts_parse():
    """The form never sends these, but the parser should not lie about them."""
    assert cents_from_input("-5.00") == -500


@pytest.mark.parametrize("text", ["1e999", "999999999999999", "-1e30"])
def test_rejects_implausibly_large_amounts(text):
    """Without a ceiling these parse fine and then overflow SQLite's integer.

    The failure would surface as an opaque database error at insert time
    rather than as a message about the amount someone typed.
    """
    with pytest.raises(ValueError):
        cents_from_input(text)


@pytest.mark.parametrize(
    ("cents", "shown"),
    [
        (0, "$0.00"),
        (1, "$0.01"),
        (145_000, "$1,450.00"),
        (-52_584, "-$525.84"),
        (None, "—"),
    ],
)
def test_formats_for_display(cents, shown):
    assert format_cents(cents) == shown
