# Budget Tracker

A personal budget tracker built as a local web app: multiple accounts across
asset and liability types, monthly category budgets, savings goals, and a visual
breakdown of where money actually goes.

> **Status:** early development. Phase 0 (setup) in progress.

## Why it exists

Most budgeting spreadsheets fall down in the same three places: they treat a
credit card like a bank account, they count a card payment as spending on top of
the purchase it repays, and they quietly rewrite last year's numbers when you
change this year's budget. This project is an attempt to get those right.

## Stack

Python · FastAPI · SQLAlchemy · SQLite · Jinja2 · HTMX · ECharts

## Running it

Requires [uv](https://docs.astral.sh/uv/). The Python version is pinned in
`.python-version`; uv installs it automatically if it is missing.

```bash
uv sync
uv run uvicorn app.main:app --reload
```

Then open <http://127.0.0.1:8000>.

Configuration is optional — every setting has a working default. Copy
`.env.example` to `.env` only if you need to override one.

## Development

```bash
uv run alembic upgrade head          # build/update the schema
uv run python -m scripts.seed        # load fake data (empty database only)
uv run python -m scripts.seed --reset # wipe and reload

uv run ruff format      # format
uv run ruff check --fix # lint
uv run pytest           # test
uv run alembic check    # detect model/schema drift before writing a migration
```

Tests build their own throwaway database from the migrations and never touch
`data/budget.db`.

The seed refuses to run against a database that already holds data unless
`--reset` is passed, so it cannot quietly destroy real records.

## Design decisions

The reasoning behind the data model, the money handling, and the stack is
documented in [docs/decisions.md](docs/decisions.md).

## Privacy

This repository never contains real financial data. All database files are
gitignored.
