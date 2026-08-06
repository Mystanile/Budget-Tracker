# Design decisions

A running log of the decisions behind this project and why they were made.
Written as they are locked, so the reasoning survives.

---

## v1 scope

**In:**

- Multiple accounts, each classed as an **asset** (chequing, savings, investment)
  or a **liability** (credit card).
- Categories with **per-month spending limits**.
- Four transaction types: `income`, `expense`, `transfer`, `adjustment`.
- An **allocation template** for splitting income across accounts.
- **Savings goals** with a target amount.
- Month-end **underbudget prompt**.
- Reporting: spend vs. budget, net worth, and a Sankey view of money flow.

**Explicitly deferred:** authentication and multi-user, recurring transactions,
CSV import/export, multi-currency, cross-machine sync, mobile polish,
packaging as a standalone desktop app.

---

## Money and balances

**Money is stored as integer cents.** Never floats. `12.34` is stored as `1234`.

How badly float fails here is worth stating precisely, because the usual
hand-wave understates it: `int(float("0.29") * 100)` is **28**, not 29. Across
the first 200,000 cent values, **9,174 of them** — about one in twenty-two —
convert to the wrong number that way. Frequent enough to corrupt a ledger,
scattered enough that hand-picked test cases miss it.

**Every transaction carries a signed `amount`, and an account's balance is
always `SUM(amount)` for that account.** Expenses are negative, income positive,
adjustments either. There is no type-dependent balance math anywhere.

**Liability accounts hold naturally negative balances.** A credit card with
$1,240 owing stores `-124000`. Net worth is therefore a plain `SUM(amount)`
across every transaction in the database — one rule, no sign flipping. The UI
formats a negative card balance as "$1,240 owed"; that is a display concern
only.

**Paying a credit card is a transfer, not an expense.** The expense was already
recorded when the purchase was made. Counting the payment again would
double-count it.

**Currency is CAD only.** Multi-currency requires FX rates and historical
conversion; a foreign-denominated account should be recorded at its CAD value
via adjustments.

---

## Transaction types

| Type | Sign | Moves a balance | Counts toward budgets |
|---|---|---|---|
| `income` | positive | yes | no (it is not spending) |
| `expense` | negative | yes | yes |
| `refund` | positive | yes | yes, **reducing** spend |
| `transfer` | either | yes | **no** |
| `adjustment` | either | yes | no |

**`refund` is its own type rather than a positive `expense`.** Returning $40 of
groceries has to reduce that category's spend, but it is not income — it is not
new money. Keeping it separate preserves both numbers: "$600 spent, $40 back"
rather than only a net $560, and `income` keeps meaning genuinely new money,
which matters for the flow chart.

The cost is that every query measuring spend must include *both* `expense` and
`refund`. Forgetting one silently overstates spending, so the pair lives in a
single constant, `BUDGETED_TYPES`, and nothing hard-codes `"expense"`.

`adjustment` exists because some balances change without a real-world
transaction — most importantly investment accounts moving with the market. It
also covers opening balances and corrections.

**Opening balances are `adjustment` transactions, not a column on the account.**
That keeps `balance = SUM(amount)` universally true and removes any chance of a
stored balance drifting from the ledger behind it.

---

## Budgets

**No rollover.** Underspending in one month does not increase next month's
limit. Each month is an independent calculation, which keeps budget math a pure
function of one month's data and makes it straightforward to test.

**A budget is one row per category per month** — `(category_id, year, month,
limit_cents)`.

Rejected: a single `monthly_limit` column on the category. It looks simpler, but
raising a limit today would retroactively rewrite every past month's report. The
value of this tool is trustworthy history, so history has to be immutable.

A missing row means the category is untracked that month, which is meaningfully
different from a limit of zero.

**Categories are flat.** No parent/child hierarchy.

**Spending exactly the limit is not over budget.** The comparison is
`spent > limit`, not `>=`.

**A month's spend counts every transaction dated in that month, including any
dated in the future.** The alternative — counting only up to today — would make
the same query return different answers depending on when it ran, and would
force every test to fake the current date. This way budget math is a pure
function of `(year, month)` with no dependency on the clock.

---

## Underbudget handling

Being under budget does not move money by itself — the surplus is still sitting
in the chequing account. So at month end the app reports the surplus and asks
where it should go, offering to create a real transfer to a savings or
investment account. Choosing "keep it where it is" creates no transaction at
all.

Deliberately **not** supported: earmarking a surplus inside an account without
moving it. That is envelope accounting, which is the rollover behaviour
excluded above. The rule stays blunt: if you want to save it, move it.

---

## Savings goals

A goal is a **target amount** plus a name, with an optional target date.

**Progress is the sum of transactions tagged with that goal**, not the balance
of a linked account. Linking progress to an account balance would break as soon
as one savings account holds two goals.

A goal may reference an account for context so the UI can display contributed
progress alongside that account's actual balance.

---

## Transfers

**A transfer is two linked transaction rows** sharing a `transfer_group_id`: a
negative leg in the source account and a positive leg in the destination.

Rejected: a single row with `from_account_id` and `to_account_id`. That models
the real-world event more literally, but it forces every balance query into a
type-dependent `CASE`, breaking the single `SUM(amount)` rule. Balances get
computed in a dozen places; transfers get created in one. Optimise the reads.

The cost is an invariant to protect: both legs must be written inside one
database transaction, and every transfer group must contain exactly two legs
summing to zero. That invariant gets a test.

Side benefit: viewing an account's ledger naturally shows only its own leg,
which is how a real bank statement reads.

When a transfer funds a savings goal, the `goal_id` tag goes on the **positive
leg** — the money arriving.

---

## Schema notes

**Categories have a `kind`** — `expense` or `income`. Only expense categories
carry budget limits. Income categories exist so money can be attributed to a
source rather than appearing from nowhere, which is what makes the income side
of the flow chart meaningful.

**Constraints enforce the rules, not just convention.** The database rejects an
expense with a positive amount, income with a negative one, any zero-value
transaction, a transfer without a transfer group, a non-transfer *with* one, and
a category on a transfer or adjustment. These are the invariants the whole
application depends on, so they are guaranteed by the schema rather than by
remembering to check.

**Foreign key delete behaviour differs by relationship, deliberately:**

| Relationship | On delete | Why |
|---|---|---|
| transaction → account | reject | Deleting an account with history should fail loudly |
| transaction → category | reject | Same — history must not silently lose its meaning |
| budget → category | cascade | A budget without its category is meaningless |
| transaction → goal | set null | The money still moved; it just stops counting toward a goal |
| goal → account | set null | The goal survives its reference account |

**`occurred_on`, not `date`** — when the money actually moved, as opposed to
`created_at` when the row was written. Named to avoid colliding with SQL's
`date()` function in raw queries.

**The seed data is deterministic.** `scripts/seed.py` generates from a fixed
random seed, so every run produces an identical ledger. Debugging a budget
calculation against data that shifts underneath you is miserable, and a stable
dataset means expected values can be written into tests later.

It also refuses to run against a non-empty database without `--reset`. Once
this database holds real finances, a stray `python -m scripts.seed` must not be
able to erase them.

**Deferred: allocation template tables.** The income-splitting template is in
v1 scope but has no tables yet. Adding new tables later is purely additive and
costs nothing, so there is no reason to design them before building the feature.

---

## Interface

**The home screen is a dashboard**, not a ledger — net worth, budget meters,
goal progress, money flow, and recent activity on one page. Logging happens
through a quick-add dialog reachable from anywhere rather than an always-present
form.

The trade-off accepted: logging costs one extra interaction compared with an
inline entry row, and this page consumes nearly every Phase 2 endpoint at once.
It is built in the order that earns something usable earliest — stat row and
recent transactions, then budget meters, then goals, then the flow chart.

**The visual system follows Figma.** Neutral grey canvas with floating panels,
dense 11–12px type, tight radii (5–6px controls, 10–12px panels), and a single
blue accent (`#0D99FF`) carrying every emphasis. Green and red are reserved
strictly for under and over budget — never decoration.

**Dark mode re-picks each step rather than inverting the light palette**, so the
accent stays legible on a dark panel.

Figma itself uses Inter. Bundling it is a later decision; the system UI font is
close in spirit on both Windows and macOS.

---

## Charts

**Chart colours are a separate set from the UI accents**, and both modes were
run through a colourblind-separation validator rather than eyeballed. Light
(`#14AE5C` / `#0D99FF` / `#F24822`) passes all checks with a contrast warning,
which is permitted only because every mark is directly labelled and a data
table sits under each chart. Dark had to be **re-stepped**, not reused — the
light values sit above the lightness band a dark surface needs — giving
`#189E60` / `#2782CC` / `#C94A38`.

**Colour encodes direction, not category.** Green is money arriving, blue is
money leaving, red is a category past its limit. Seven categorical hues would
have fought the single-accent design and pushed adjacent pairs below the
separation floor; identity comes from the node labels instead, which a Sankey
always shows.

**The flow diagram balances at the hub.** Income rarely equals spending, so the
difference becomes its own node — surplus reads as "Unspent", overspend as
"From savings". Without it the two sides would silently disagree.

**Nodes carry a `side` field so labels hang outward.** ECharts places node
labels to the right by default, which puts the right-hand column's labels past
the edge of the canvas where they are clipped — with no error, just unnamed
nodes. Since the palette relies on those labels for identity, losing them
breaks the chart's readability entirely.

**Charts read their colours from CSS custom properties** rather than hard-coded
values, so light and dark are defined once in the stylesheet instead of twice
in two languages. A theme change disposes and rebuilds them, because the
colours cannot be tinted after the fact.

**Every chart ships with a data table** in a `<details>` beneath it, and an
`aria-label` describing what it shows.

---

## State management

**Panels subscribe; writers announce.** A write emits a single
`ledger-changed` event via an `HX-Trigger` header. Every panel carries
`hx-trigger="ledger-changed from:body"` and re-fetches itself from
`/partials/…` when it hears one.

The alternative was out-of-band swaps, where the form response returns updated
markup for each affected panel. That is one request instead of several, but it
requires the form handler to know which panels exist on which page. Adding a
panel would then mean editing every writer that could affect it — and
forgetting one produces a stale number rather than an error. Under the event
model, `_saved()` in `app/routers/forms.py` knows nothing about the UI at all.

**One event, not several.** Granular events (`transaction-changed`,
`budget-changed`) would let panels subscribe more precisely, at the risk of
missing a dependency and quietly showing stale data. Refreshing a few extra
panels locally costs nothing; being wrong costs trust in the numbers.

**Panels re-declare their own `hx-*` attributes.** They swap with `outerHTML`,
which replaces the element itself — so a fragment that omitted them would
refresh exactly once and then go inert, with no error. Page and panel render
the *same* template, so this holds automatically.

**Context assembly lives in `app/views.py`**, shared by the page routes and the
panel routes. Duplicating it would let the two drift, and a panel would start
showing different numbers after a refresh than it did on load.

**A failed write emits no event.** It returns the re-rendered form instead, so
nothing refreshes and the dialog stays open with what was typed.

---

## Authentication

**One password, not user accounts.** There is one person using this. Real
accounts would mean a `user_id` on every table and a scoping clause in every
query — a rewrite of the data layer for a capability nobody needs.

**Login is off unless a password hash is configured.** Local development needs
no setup, and a deployment that forgets to set one fails in the direction you
notice immediately — it asks for no password — rather than the direction you
discover months later.

**The app refuses to start with a password hash but no session secret.** That
pair would sign cookies with a fresh random key on every restart, logging you
out constantly and looking like a bug rather than a misconfiguration.

**Protection is middleware, not a per-route dependency.** A dependency guards
the routes someone remembered to decorate. Middleware guards everything and
names the exceptions in one visible list, so adding a page cannot leave it
open by omission. The public list is pinned by a test.

**scrypt from the standard library, not a plaintext password in an
environment variable.** The hash is deliberately slow, which both raises the
cost of guessing and rate-limits the login endpoint for free. Verification
uses `compare_digest`, since a plain `==` returns early on the first differing
byte and leaks how much of a guess was right.

**A malformed hash fails closed.** `verify_password` returns False rather than
raising, so a corrupted configuration value cannot become a way in.

**`?next=` is validated.** Without the check, `/login?next=https://evil.example`
turns the login page into an open redirect — a link that looks like it goes to
this app and lands somewhere else.

**Rejection is shaped to the caller**: 401 for `/api/*`, `HX-Redirect` for
HTMX requests, and a 303 for everything else. An HTMX request that followed an
ordinary redirect would paste the login page inside whatever panel asked.

Not solved here: a real attempt limiter. On a serverless host each instance
has its own memory, so an in-process counter is close to useless. The defence
is a slow hash and a long password, and that is worth being honest about.

---

## Testing

**Tests never touch the development database.** Each run builds a throwaway
SQLite file in a temp directory, and one test asserts that fact about the
harness itself — if it ever fails, a test run is writing to real records.

**The test schema comes from the migrations, not `create_all`.** Building it
from the models would exercise a schema nothing in production produces, and
would stop testing the migrations, which are the thing that has to work on
another machine.

**Isolation is by emptying the tables between tests**, not by wrapping each in
a transaction that gets rolled back. The neater approach needs SAVEPOINTs, and
pysqlite's implicit transaction handling means those do not nest the way they
do elsewhere — code under test calls `commit()` and the data survives anyway.
Seven `DELETE`s are unglamorous and obviously correct.

**`migrations/env.py` only defaults the database URL.** It previously imported
the application's engine unconditionally, which made it impossible to point
migrations anywhere else. A caller-supplied URL now wins, which is what lets
the suite build its own database.

---

## Forms

**Typed amounts are parsed with `Decimal`, never `float`** — see the figures
under *Money and balances* for how often the naive conversion is wrong. All
parsing goes through `app/money.py`, which also rejects `NaN`, `Infinity`,
more than two decimal places, and amounts large enough to overflow SQLite's
64-bit integer.

**Forms take a positive amount and derive the sign from the type.** Asking
someone to type "-82.40" for an expense invites mistakes when the sign is
already implied by the type they picked. Storage stays signed; the derivation
happens once, at the edge. Adjustments are the exception — they can go either
way, so they carry an explicit direction control.

**Validation failures re-render the form with the submitted values intact.**
Losing a half-filled form to a mistyped amount is the fastest way to make a
tool unpleasant enough to abandon.

**Changing the transaction type asks the server to redraw the form.** A
transfer needs two account pickers, an adjustment needs a direction, and only
some types take a category. Keeping those rules in the template means one
definition rather than a duplicate set in JavaScript, at the cost of one
request nobody notices.

**On success the response sends `HX-Redirect` and the page reloads.** This is
deliberately the simplest correct thing. Whether these should be partial
updates instead is a real architectural question, and it is Task 20's.

**An account's opening balance is created as an `adjustment` transaction**, not
written to a column — the same rule as everywhere else, so a balance is always
the sum of its transactions.

**A blank budget limit deletes the row rather than storing zero**, preserving
the distinction between "untracked this month" and "you may spend nothing".

---

## Goal progress

**Progress counts only transactions tagged with the goal**, never the balance
of a linked account. Two goals funded from one savings account is the case that
breaks any balance-based design, and the seed data contains exactly that: a
$7,000 savings account holding a $1,500 emergency fund and a $500 trip fund.

Any *tagged* transaction counts, not only transfers. The schema permits tagging
income — a bonus paid straight into savings — and silently ignoring it would be
a confusing gap. The tag is what expresses intent.

**The linked account's balance is reported alongside**, so the difference
between "what I set aside for this" and "what is actually in the account" stays
visible instead of being conflated. It is null rather than zero when no account
is linked, since zero would read as a real balance.

**Percentages are uncapped.** Overshooting reads as 130%, not a suspiciously
tidy 100%, and `remaining_cents` goes negative so the surplus is legible.

**`today` is a parameter, not a call to `date.today()` inside the
calculation.** It is used only for the days-remaining countdown; leaving it
unset keeps the function a pure result of the ledger, which is what tests want.

---

## Transfer handling

**The API takes a positive amount and derives both signs.** Direction is
expressed once — by which account is source and which is destination — rather
than twice. No caller can get the two legs pointing the same way.

**Both legs are written under a single commit**, so a failure part-way leaves
nothing rather than a stranded half-transfer.

**Transfers cannot be edited, only deleted and recreated.** Editing in place
would mean re-deriving both legs from a partial payload, with several ways to
end up inconsistent. Replacement has none of them.

**Deletes operate on the whole group.** Single-leg edits and deletes through
`/api/transactions` are refused with a 409, so the two-legs-summing-to-zero
invariant has exactly one module that can break it.

**A transfer reads as one event, not two rows.** `GET /api/transfers` returns
source, destination and a positive amount; the two-row storage is an
implementation detail the API does not leak. Pagination counts *groups*, so a
page boundary can never fall between two legs of the same transfer.

**A malformed group raises rather than being quietly patched over.** If the
invariant is ever violated, that is a bug worth seeing immediately, not
smoothing away.

---

## Budget reporting

**Categories with no budget row are untracked per-category, but their spending
still counts against the overall total.** The report lists them separately
under `unbudgeted` so the per-category view stays honest about what was
actually measured, while the monthly total remains a true reflection of what
was spent.

**The whole per-category breakdown is one query, driven off `categories`
rather than `budgets`.** Starting from budgets would require a second lookup
for spending in categories that have no limit; starting from categories gets
both in one pass, with a null limit marking the unbudgeted ones.

**The transaction filters live in the JOIN's ON clause, not a WHERE.** This is
the trap in the whole calculation. A `LEFT JOIN` invents a null row for
categories with no matching transactions; a `WHERE` clause on those columns
then discards those invented rows, silently converting the outer join to an
inner one. The visible symptom is categories with zero spending vanishing from
the report entirely — no error, just a missing line.

**Spend is read from `BUDGETED_TYPES`, never a hard-coded `"expense"`**, so
refunds are always included.

**Uncategorised spending gets its own total.** The category-driven query
structurally cannot see transactions with a null `category_id`, so they are
summed separately. Leaving them out would make the report disagree with the
ledger.

---

## API design

**Layering.** `routers/` speaks HTTP and nothing else. `services/` holds the
logic and imports no web framework. `schemas.py` defines what may cross the
boundary; `models.py` defines what a database row looks like. The point of the
split is that the view layer could be replaced without touching the
application.

**Amounts are signed at the API boundary too**, matching storage: expenses
negative, income positive. The API could have accepted positive numbers and
derived the sign from the type, but that adds a translation step where a sign
could silently flip. Pydantic rejects a wrong sign with a readable message, so
the strictness costs nothing.

**Transfers are readable but not writable through `/api/transactions`.** A
transfer is two rows that must be written together; a generic create could
leave half of one behind, and editing or deleting a single leg would strand the
other. Those requests are refused with a 409 pointing at the dedicated transfer
endpoint. `WritableTransactionType` excludes `transfer` at the schema level, so
it is rejected before reaching any logic.

**Transaction type is not editable.** Switching between income and expense
flips the required sign; a delete and re-create is easier to reason about than
a partial edit that has to re-validate everything.

**Models declare their indexes even though migrations create them.** Alembic
compares models against the database, so an index missing from the model looks
like one that should be dropped — `alembic revision --autogenerate` would
quietly write a migration deleting it. `uv run alembic check` catches this
class of drift and is worth running before generating any migration.

---

## Database connection

**Foreign key enforcement is switched on explicitly.** SQLite ignores foreign
key constraints by default, and the setting resets on every new connection — so
it is applied from a SQLAlchemy `connect` event listener rather than once at
startup. Without it, deleting an account would silently orphan its transactions
instead of raising. In a ledger, a loud error beats quiet corruption.

The listener is registered against the `Engine` *class*, not one instance, so
test engines are configured identically to the application engine.

**Write-ahead logging (`journal_mode=WAL`).** Readers stop blocking the writer,
which avoids spurious "database is locked" errors when requests overlap.

**`check_same_thread=False`.** FastAPI runs synchronous endpoints in a
threadpool, so a pooled connection can be handed to a different thread than the
one that opened it. SQLAlchemy's pool still guarantees only one thread uses a
given connection at a time.

**`expire_on_commit=False`.** By default SQLAlchemy expires every object after
commit, so reading any attribute fires a fresh SELECT — and doing so after the
session closes raises `DetachedInstanceError`. In request-scoped sessions the
in-memory values are already current, so that refresh buys nothing.

**Alembic runs in batch mode (`render_as_batch=True`).** SQLite cannot
`ALTER TABLE` for most operations — dropping a column, changing a type, adding
a constraint all fail. Batch mode rewrites them as create-copy-drop-rename.
Without it, the first schema change beyond adding a column would be blocked.

The database URL is set in `migrations/env.py` from `app/config.py`, and
`alembic.ini` leaves `sqlalchemy.url` blank, so the location has one source of
truth. Migrations reuse the application engine and therefore run under the same
pragmas as the app.

---

## Stack

| Layer | Choice | Note |
|---|---|---|
| Language | Python 3.13 | Pinned in `.python-version` for cross-machine parity |
| Web framework | FastAPI | Written **synchronously** — plain `def` endpoints |
| Templating | Jinja2 | Server-rendered |
| Interactivity | HTMX | No build step, no client-side state layer |
| CSS | Pico.css + custom | |
| Charts | ECharts | Framework-agnostic, has a built-in Sankey |
| Database | SQLite | |
| ORM | SQLAlchemy 2.0 | |
| Migrations | Alembic | First migration hand-written, rest generated |
| Validation | Pydantic | |
| Tests | pytest | |
| Lint + format | Ruff | |
| Env + deps | uv | |

**Rejected: a React frontend.** The Sankey and other charts are drawn by a
JavaScript charting library regardless of what renders the surrounding page, so
React buys nothing there. What it would cost is a Node toolchain, a second dev
server, and a second language to learn during the phase of this project that is
least about learning. React earns its keep on heavily stateful client-side UIs;
this is a form-and-table app with charts.

To keep that reversible, **business logic lives in a service layer that knows
nothing about HTTP**. HTML routes and any future JSON API call the same
functions, so swapping the view layer later would not touch the application.

---

## Deployment

**A container with a mounted disk, not a serverless function.** Vercel was the
first idea and it does not fit: its filesystem is read-only apart from `/tmp`,
which is wiped between cold starts, so SQLite has nowhere to live. Making it
work would have meant migrating to hosted Postgres — a database migration
taken on purely to satisfy the host, not because anything about the
application wanted it. A host with a real volume runs the same SQLite the
development machine does, and nothing had to change.

**One machine, deliberately.** SQLite expects a single writer and a volume can
only be mounted by one machine, so this scales up rather than out. That is a
correctness constraint, not a cost decision.

**Migrations run at boot**, not as a separate release step. With one machine
and one file there is no window where two versions race each other, and a
deploy cannot land code ahead of its schema.

**Real data is never committed.** `.gitignore` excludes every database file
and `.dockerignore` keeps them out of image layers too — an image gets pushed
to a registry and its layers are kept, so it has the same "it is in the
history forever" problem as git.

If a public demo is ever wanted, it should be a **separate deployment seeded
with fabricated data**, never the instance holding real records.
