# Budget Tracker

A budget tracker I built for myself, because every spreadsheet I tried got
credit cards wrong.

![The overview page](docs/screenshots/overview.png)

## Why it exists

Spreadsheets fall down in the same three places, and all three matter:

**Credit cards get treated like bank accounts.** They aren't — a card balance
is money you *owe*, so it has to subtract from your net worth rather than add
to it.

**Paying the card counts as spending, again.** You already recorded the $80 of
groceries when you bought them. If the $500 payment also counts, you've
double-counted, and your spending totals are quietly inflated forever.

**Changing this year's budget rewrites last year's numbers.** If your grocery
limit lives in one cell and every month points at it, raising it in June makes
March look like it went fine. Historical figures should be immutable.

This app is an attempt to get those right, and the data model is built around
them rather than patched afterwards.

## What it does

- Multiple accounts across asset types (chequing, savings, investment) and
  liabilities (credit cards), with net worth derived from both
- Monthly spending limits per category, with no rollover
- Transfers between your own accounts, which never count as spending
- Refunds, which reduce spending rather than counting as income
- Savings goals, funded by tagging the transfers that pay into them
- A flow diagram of where each month's money actually went, plus net worth
  over time

![Transactions](docs/screenshots/transactions.png)

## The parts worth looking at

If you're reading this as a code sample, these are the decisions that took the
most thought. All of them are written up properly in
[docs/decisions.md](docs/decisions.md).

**Money is stored as integer cents, and parsed with `Decimal`.** Floats are
genuinely dangerous here: `int(float("0.29") * 100)` is `28`, not `29`. Across
the first 200,000 cent values, 9,174 of them convert wrongly that way — about
one in twenty-two. Frequent enough to corrupt a ledger, scattered enough that
hand-picked test cases miss it.

**A balance is always `SUM(amount_cents)`.** There is no stored balance column
anywhere, so nothing can drift out of agreement with the transactions behind
it. Liabilities hold naturally negative balances, which makes net worth a
plain sum with no sign-flipping special case.

**A transfer is two linked rows summing to zero.** That keeps the balance rule
above universally true, at the cost of an invariant to protect: every transfer
group must hold exactly two legs. One module can write them, single legs can't
be edited, and a test asserts the invariant holds even after a *failed* write.

**Budget limits are one row per category per month.** A single limit per
category would be simpler, but changing it would retroactively rewrite every
past month's report — which is the third spreadsheet problem above.

**Business logic doesn't know HTTP exists.** Services take a session and plain
data. The HTML routes and the JSON API call the same functions, so the view
layer could be replaced without touching the application.

![Savings goals](docs/screenshots/goals.png)

## Running it

You need [uv](https://docs.astral.sh/uv/). The Python version is pinned in
`.python-version` and uv will fetch it if you don't have it.

```bash
uv sync
uv run alembic upgrade head          # build the database
uv run python -m scripts.seed        # optional: load realistic fake data
uv run uvicorn app.main:app --reload
```

Then open <http://127.0.0.1:8000>. There's an interactive API browser at
<http://127.0.0.1:8000/docs>.

Configuration is optional — every setting has a working default. Copy
`.env.example` to `.env` if you want to change one.

## Development

```bash
uv run pytest           # 165 tests, about 1.5 seconds
uv run ruff format
uv run ruff check --fix
uv run alembic check    # catches model/schema drift before you write a migration
```

Tests build their own throwaway database from the migrations and never touch
your real one. One of them asserts exactly that, because a test suite that
writes to real financial records would be a bad thing to discover late.

`scripts/seed.py` generates a fixed, realistic dataset — the screenshots above
are from it. It refuses to run against a database that already has data unless
you pass `--reset`.

## Layout

```
app/
  models.py          SQLAlchemy models — mirror the migrations, don't create them
  schemas.py         Pydantic: what may cross the HTTP boundary
  services/          the actual logic; imports no web framework
  routers/           HTTP — pages, JSON API, forms, refreshable panels
  templates/         Jinja, with each panel in partials/
  money.py           the only place dollars and cents convert
migrations/          Alembic; the source of truth for the schema
tests/
docs/decisions.md    why everything is the way it is
```

## Built with

Python, FastAPI, SQLAlchemy, SQLite, Jinja, HTMX and ECharts. No frontend build
step and no Node toolchain — the interactivity is server-rendered HTML swapped
in place.

## What it deliberately doesn't do

No accounts or login; it runs locally against a SQLite file. Single currency
(CAD). No recurring transactions, no bank import, no mobile layout beyond
basic responsiveness. Those were cut to keep the first version finishable, not
because they'd be hard to add.

## A note on privacy

Every database file is gitignored, and the screenshots in this README are from
generated fake data rather than my actual finances. If you fork this, keep it
that way — git history remembers what you delete.
