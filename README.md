# Budget Tracker

A budget tracker I built for myself, because every spreadsheet I tried got
credit cards wrong.

![The overview page](docs/screenshots/overview.png)

## Why it exists

Spreadsheets fall down in the same three places, and all three matter:

**Credit cards get treated like bank accounts.** A card balance
is money you *owe*, so it has to subtract from your net worth rather than add
to it.

**Paying the card counts as spending, again.** You already recorded the $80 of
groceries when you bought them. If the $500 payment also counts, you've
double-counted, and your spending totals are quietly inflated.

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
dangerous here: `int(float("0.29") * 100)` is `28`, not `29`. Across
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

## Signing in

Locally there's no login — with no password configured, the app doesn't ask
for one, which is what you want on your own machine.

Anywhere reachable from the internet, set a password:

```bash
uv run python -m scripts.hash_password
```

That prints an `AUTH_PASSWORD_HASH` and a `SESSION_SECRET` to set as
environment variables. Setting the hash is what switches login on. The app
refuses to start with a hash but no secret, since that combination would sign
cookies with a new key on every restart and log you straight back out.

![Signing in](docs/screenshots/login.png)

It's one password rather than user accounts, because there's one of me. Real
accounts would mean a `user_id` on every table and a scoping clause in every
query — a rewrite of the data layer for a capability nobody needs.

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

## Deploying it

It runs as a container with a mounted disk, so the SQLite file survives
restarts and deploys. `fly.toml` and the `Dockerfile` are set up for
[Fly.io](https://fly.io); any host that gives you a persistent volume works
the same way.

You don't need Docker locally — Fly builds remotely.

```bash
fly launch --no-deploy          # decline its offer to rewrite fly.toml
fly volumes create budget_data --size 1

uv run python -m scripts.hash_password
fly secrets set AUTH_PASSWORD_HASH='scrypt$...' SESSION_SECRET='...'

fly deploy
```

If you installed the CLI through winget rather than Fly's own installer, the
command is `flyctl` — no `fly` alias is created. And quote the secrets in
single quotes: the hash contains `$`, which most shells will otherwise try to
expand.

Migrations run at boot rather than as a separate release step. There's one
machine and one database file, so there's no window where two versions race
each other, and a deploy can never land code ahead of its schema.

**It stays on one machine deliberately.** SQLite expects a single writer, and
a volume can only be mounted by one machine anyway — so `min_machines_running`
is 0 and it scales to one, not out. It sleeps when idle and wakes on the next
request, which costs a second or two on the first page load.

**Back it up.** This is the only copy of your ledger. Fly snapshots volumes
daily, but pulling your own copy occasionally is worth the ten seconds:

```bash
fly ssh console -C "cat /data/budget.db" > backup.db   # keep this out of the repo
```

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
