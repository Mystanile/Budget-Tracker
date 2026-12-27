# Budget Tracker

A self-hosted web app that tracks accounts, monthly budgets and savings goals. I built it because my spreadsheets counted credit card purchases twice: once when I bought something, and again when I paid the card.

Python, FastAPI, SQLAlchemy, SQLite and HTMX. 203 tests.

![The overview page](docs/screenshots/overview.png)

*The screenshot uses generated data.*

## Design decisions

- **Money is stored as whole cents.** Floats lose money: in Python, `int(float("0.29") * 100)` is 28. Input goes through `Decimal`, and one file does every conversion.
- **Balances are never stored.** A balance is always the sum of the account's transactions, so the two cannot disagree. Credit card balances are negative, so net worth is also a plain sum.
- **A transfer is two linked rows that add up to zero.** A card payment is a transfer, so it never counts as spending. Both rows are written in one database transaction, and neither can be edited or deleted alone.
- **Each month has its own budget row.** With one limit per category, a change in June would also change the report for March.
- **The database enforces the rules.** Constraints reject an expense with a positive amount or a transfer without its group, even if the app code has a bug.
- **The logic does not import the web framework.** The HTML pages and the JSON API call the same functions in `app/services`.
- **Login covers every page by default.** It is middleware with a short list of public pages, so a new page cannot be left open by mistake. There is one password because the app has one user.

[docs/decisions.md](docs/decisions.md) has the full reasoning, with the options I rejected.

## Run it

You need [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run alembic upgrade head       # create the database
uv run python -m scripts.seed     # optional: add sample data
uv run uvicorn app.main:app
```

Open <http://127.0.0.1:8000>. The API docs are at `/docs`. Run the tests with `uv run pytest`.

## Deploy it

The `Dockerfile` and `fly.toml` are set up for one small machine on [Fly.io](https://fly.io) with a disk for the SQLite file. Keep it at one machine, because SQLite allows one writer at a time.

Set a password before you put it online. Without one, the app has no login.

```bash
fly launch --no-deploy                    # keep the existing fly.toml
fly volumes create budget_data --size 1
uv run python -m scripts.hash_password    # prints the two values below
fly secrets set AUTH_PASSWORD_HASH='...' SESSION_SECRET='...'
fly deploy
```

## Limits

One user, Canadian dollars only, no bank import and no recurring transactions.
