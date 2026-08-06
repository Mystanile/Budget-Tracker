"""Fill the database with realistic fake data.

Run with:

    uv run python -m scripts.seed            # only works on an empty database
    uv run python -m scripts.seed --reset    # wipes everything first

The reset flag is mandatory when data already exists. Once this database holds
real finances, an accidental `python -m scripts.seed` must not be able to
destroy it.

Deliberately written with plain SQL rather than ORM models: the models are
built in Phase 2, and the seed should not dictate what they look like.

The data is generated from a fixed random seed, so every run produces the same
ledger. That matters — debugging a budget calculation against data that changes
underneath you is miserable.
"""

import argparse
import random
import uuid
from datetime import date

from sqlalchemy import text

from app.db import engine

RANDOM_SEED = 20260805

# The seed data pretends "now" is early August 2026, mid-month, so the current
# month is deliberately incomplete.
TODAY = date(2026, 8, 5)
MONTHS = [(2026, 6), (2026, 7), (2026, 8)]
OPENED_ON = date(2026, 5, 31)

ACCOUNTS = [
    ("Chequing", "chequing"),
    ("Savings", "savings"),
    ("TFSA", "investment"),
    ("Visa", "credit_card"),
]

# A credit card opens owing money, so its balance is negative from day one.
OPENING_BALANCES = {
    "Chequing": 240_000,
    "Savings": 500_000,
    "TFSA": 1_200_000,
    "Visa": -42_000,
}

EXPENSE_CATEGORIES = [
    "Rent",
    "Groceries",
    "Utilities",
    "Transport",
    "Dining Out",
    "Subscriptions",
    "Misc",
]
INCOME_CATEGORIES = ["Salary", "Side Work"]

MONTHLY_BUDGETS = {
    "Rent": 145_000,
    "Groceries": 60_000,
    "Utilities": 15_000,
    "Transport": 12_000,
    "Dining Out": 20_000,
    "Subscriptions": 5_000,
    "Misc": 15_000,
}

# Both goals point at the same savings account on purpose. It is the case that
# breaks any design where goal progress is just an account balance.
GOALS = [
    ("Emergency Fund", 1_000_000, None, "Savings"),
    ("Japan Trip", 400_000, date(2027, 3, 1), "Savings"),
]

TABLES_IN_DELETE_ORDER = ["transactions", "budgets", "goals", "categories", "accounts"]


class Ledger:
    """Accumulates transaction rows before they are written."""

    def __init__(self, rng: random.Random) -> None:
        self.rng = rng
        self.rows: list[dict] = []

    def _add(self, **row) -> None:
        self.rows.append(
            {
                "category": None,
                "goal": None,
                "transfer_group_id": None,
                "description": None,
                **row,
            }
        )

    def _transfer_group_id(self) -> str:
        # uuid4() would make every run different. Derived from the seeded RNG
        # instead, so the whole dataset stays reproducible.
        return str(uuid.UUID(int=self.rng.getrandbits(128), version=4))

    def income(self, account: str, category: str, cents: int, on: date, description: str) -> None:
        self._add(
            account=account,
            type="income",
            amount_cents=abs(cents),
            occurred_on=on,
            category=category,
            description=description,
        )

    def expense(self, account: str, category: str, cents: int, on: date, description: str) -> None:
        self._add(
            account=account,
            type="expense",
            amount_cents=-abs(cents),
            occurred_on=on,
            category=category,
            description=description,
        )

    def adjustment(self, account: str, cents: int, on: date, description: str) -> None:
        if cents == 0:
            raise ValueError("an adjustment of zero is meaningless")
        self._add(
            account=account,
            type="adjustment",
            amount_cents=cents,
            occurred_on=on,
            description=description,
        )

    def transfer(
        self,
        source: str,
        destination: str,
        cents: int,
        on: date,
        description: str,
        goal: str | None = None,
    ) -> None:
        """Write both legs of a transfer.

        The goal tag goes on the arriving leg only — the money landing is what
        counts toward a goal, not the money leaving.
        """
        group = self._transfer_group_id()
        amount = abs(cents)
        self._add(
            account=source,
            type="transfer",
            amount_cents=-amount,
            occurred_on=on,
            description=description,
            transfer_group_id=group,
        )
        self._add(
            account=destination,
            type="transfer",
            amount_cents=amount,
            occurred_on=on,
            description=description,
            transfer_group_id=group,
            goal=goal,
        )


def build_ledger(rng: random.Random) -> Ledger:
    ledger = Ledger(rng)

    # Opening balances are adjustments, not a column on the account.
    for account, cents in OPENING_BALANCES.items():
        ledger.adjustment(account, cents, OPENED_ON, "Opening balance")

    for year, month in MONTHS:
        ledger.income("Chequing", "Salary", 420_000, date(year, month, 1), "Monthly salary")
        ledger.expense("Chequing", "Rent", 145_000, date(year, month, 1), "Rent")
        ledger.transfer(
            "Chequing",
            "Savings",
            50_000,
            date(year, month, 2),
            "Monthly savings",
            goal="Emergency Fund",
        )
        ledger.expense(
            "Chequing",
            "Utilities",
            rng.randrange(11_000, 16_000),
            date(year, month, 4),
            "Hydro and internet",
        )
        ledger.expense(
            "Visa", "Subscriptions", 4_200, date(year, month, 8), "Streaming and cloud storage"
        )
        ledger.income(
            "Chequing",
            "Side Work",
            rng.randrange(40_000, 90_000),
            date(year, month, 15),
            "Freelance invoice",
        )
        ledger.transfer(
            "Chequing",
            "Savings",
            25_000,
            date(year, month, 16),
            "Trip fund",
            goal="Japan Trip",
        )
        ledger.transfer(
            "Chequing", "TFSA", 30_000, date(year, month, 17), "Monthly TFSA contribution"
        )
        # The case a naive tracker gets wrong: this repays purchases already
        # recorded as expenses, so it must not count as spending again.
        ledger.transfer(
            "Chequing",
            "Visa",
            rng.randrange(45_000, 70_000),
            date(year, month, 20),
            "Credit card payment",
        )
        # An investment account moves with the market, with no transaction
        # behind it. This is why the adjustment type exists.
        ledger.adjustment(
            "TFSA",
            rng.choice([-1, 1]) * rng.randrange(5_000, 45_000),
            date(year, month, 28),
            "Market movement",
        )

        for day in (3, 9, 14, 21, 27):
            ledger.expense(
                "Visa",
                "Groceries",
                rng.randrange(6_000, 14_000),
                date(year, month, day),
                "Groceries",
            )
        for day in (6, 13, 22):
            ledger.expense(
                "Visa",
                "Dining Out",
                rng.randrange(2_500, 7_500),
                date(year, month, day),
                "Dinner out",
            )
        for day in (10, 24):
            ledger.expense(
                "Chequing", "Transport", rng.randrange(4_000, 9_000), date(year, month, day), "Fuel"
            )
        ledger.expense(
            "Chequing", "Misc", rng.randrange(3_000, 18_000), date(year, month, 19), "Household"
        )

    # The current month is only partly through. Both legs of a transfer share a
    # date, so this never splits a pair.
    ledger.rows = [row for row in ledger.rows if row["occurred_on"] <= TODAY]
    return ledger


def database_is_empty(conn) -> bool:
    return all(
        conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar() == 0
        for table in TABLES_IN_DELETE_ORDER
    )


def wipe(conn) -> None:
    for table in TABLES_IN_DELETE_ORDER:
        conn.execute(text(f"DELETE FROM {table}"))


def seed(conn) -> None:
    rng = random.Random(RANDOM_SEED)

    conn.execute(
        text("INSERT INTO accounts (name, type) VALUES (:name, :type)"),
        [{"name": name, "type": type_} for name, type_ in ACCOUNTS],
    )
    conn.execute(
        text("INSERT INTO categories (name, kind) VALUES (:name, :kind)"),
        [{"name": name, "kind": "expense"} for name in EXPENSE_CATEGORIES]
        + [{"name": name, "kind": "income"} for name in INCOME_CATEGORIES],
    )

    account_ids = dict(conn.execute(text("SELECT name, id FROM accounts")).all())
    category_ids = dict(conn.execute(text("SELECT name, id FROM categories")).all())

    conn.execute(
        text(
            "INSERT INTO goals (name, target_cents, target_date, account_id)"
            " VALUES (:name, :target, :target_date, :account_id)"
        ),
        [
            {
                "name": name,
                "target": target,
                "target_date": target_date.isoformat() if target_date else None,
                "account_id": account_ids[account],
            }
            for name, target, target_date, account in GOALS
        ],
    )
    goal_ids = dict(conn.execute(text("SELECT name, id FROM goals")).all())

    conn.execute(
        text(
            "INSERT INTO budgets (category_id, year, month, limit_cents)"
            " VALUES (:category_id, :year, :month, :limit_cents)"
        ),
        [
            {
                "category_id": category_ids[category],
                "year": year,
                "month": month,
                "limit_cents": limit_cents,
            }
            for year, month in MONTHS
            for category, limit_cents in MONTHLY_BUDGETS.items()
        ],
    )

    ledger = build_ledger(rng)
    conn.execute(
        text(
            "INSERT INTO transactions"
            " (account_id, type, amount_cents, occurred_on, description,"
            "  category_id, goal_id, transfer_group_id)"
            " VALUES (:account_id, :type, :amount_cents, :occurred_on, :description,"
            "         :category_id, :goal_id, :transfer_group_id)"
        ),
        [
            {
                "account_id": account_ids[row["account"]],
                "type": row["type"],
                "amount_cents": row["amount_cents"],
                # Passed as a string: Python 3.12 deprecated sqlite3's built-in
                # date adapters.
                "occurred_on": row["occurred_on"].isoformat(),
                "description": row["description"],
                "category_id": category_ids[row["category"]] if row["category"] else None,
                "goal_id": goal_ids[row["goal"]] if row["goal"] else None,
                "transfer_group_id": row["transfer_group_id"],
            }
            for row in ledger.rows
        ],
    )


def money(cents: int) -> str:
    return f"${cents / 100:,.2f}"


def report(conn) -> None:
    print("\nAccounts")
    rows = conn.execute(
        text(
            "SELECT a.name, a.type, COALESCE(SUM(t.amount_cents), 0) AS balance"
            " FROM accounts a LEFT JOIN transactions t ON t.account_id = a.id"
            " GROUP BY a.id ORDER BY a.id"
        )
    ).all()
    for name, type_, balance in rows:
        note = " owed" if balance < 0 else ""
        print(f"  {name:<10} {type_:<12} {money(abs(balance)):>13}{note}")

    net_worth = conn.execute(text("SELECT SUM(amount_cents) FROM transactions")).scalar()
    print(f"  {'':<10} {'net worth':<12} {money(net_worth):>13}")

    print("\nGoals (both funded from the same savings account)")
    savings_balance = conn.execute(
        text(
            "SELECT COALESCE(SUM(t.amount_cents), 0) FROM transactions t"
            " JOIN accounts a ON a.id = t.account_id WHERE a.name = 'Savings'"
        )
    ).scalar()
    for name, target, progress in conn.execute(
        text(
            "SELECT g.name, g.target_cents, COALESCE(SUM(t.amount_cents), 0)"
            " FROM goals g LEFT JOIN transactions t ON t.goal_id = g.id"
            " GROUP BY g.id ORDER BY g.id"
        )
    ).all():
        pct = progress / target * 100
        print(f"  {name:<16} {money(progress):>11} of {money(target):>11}  ({pct:.0f}%)")
    print(f"  {'Savings balance':<16} {money(savings_balance):>11}  <- not either goal's number")

    print("\nJuly 2026 budget vs. actual")
    for category, limit_cents, spent in conn.execute(
        text(
            "SELECT c.name, b.limit_cents,"
            "   COALESCE(-SUM(CASE WHEN t.type = 'expense' THEN t.amount_cents END), 0)"
            " FROM budgets b"
            " JOIN categories c ON c.id = b.category_id"
            " LEFT JOIN transactions t ON t.category_id = c.id"
            "   AND strftime('%Y', t.occurred_on) = '2026'"
            "   AND strftime('%m', t.occurred_on) = '07'"
            " WHERE b.year = 2026 AND b.month = 7"
            " GROUP BY b.id ORDER BY c.name"
        )
    ).all():
        if spent > limit_cents:
            state = "over"
        elif spent == limit_cents:
            state = "exactly at limit"
        else:
            state = "under"
        print(f"  {category:<14} {money(spent):>11} of {money(limit_cents):>11}  {state}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed the database with fake data.")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="delete all existing data first (required if the database is not empty)",
    )
    args = parser.parse_args()

    with engine.begin() as conn:
        if not database_is_empty(conn):
            if not args.reset:
                raise SystemExit(
                    "The database already contains data. Re-run with --reset to "
                    "erase it and start over."
                )
            wipe(conn)
        seed(conn)
        report(conn)


if __name__ == "__main__":
    main()
