"""Shared test fixtures.

Two rules shape everything here.

**Tests never touch the development database.** Every run builds a throwaway
SQLite file in a temp directory. Pointing the suite at the real database would
mean a test could delete real money records, and a passing suite would depend
on whatever happened to be seeded.

**The schema comes from the migrations, not from `create_all`.** Building it
from the models would test a schema nothing in production ever produces — and
would quietly stop exercising the migrations, which are the thing that has to
work on another machine.
"""

import os

# Set before anything imports app.config, which reads settings once at import.
# Session cookies are HTTPS-only in production and the test client speaks
# plain http, so without this the cookie is silently dropped and no test could
# ever log in.
os.environ.setdefault("COOKIE_SECURE", "false")

from datetime import date

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.config import PROJECT_ROOT
from app.db import get_session
from app.main import app
from app.models import Account, Budget, Category, Goal, Transaction


@pytest.fixture(scope="session")
def engine(tmp_path_factory):
    """A temporary database with the real migrations applied."""
    database = tmp_path_factory.mktemp("db") / "test.db"
    url = f"sqlite:///{database.as_posix()}"

    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    # env.py only defaults the URL when one has not been supplied, so this wins.
    config.set_main_option("sqlalchemy.url", url)
    command.upgrade(config, "head")

    engine = create_engine(url, connect_args={"check_same_thread": False})
    yield engine
    engine.dispose()


# Child tables first: the foreign keys are enforced, so the order matters.
TABLES_IN_DELETE_ORDER = ("transactions", "budgets", "goals", "categories", "accounts")


@pytest.fixture
def session(engine):
    """A clean database and a session onto it.

    Isolation is by emptying the tables before each test rather than by
    rolling back a wrapping transaction. The neater rollback approach needs
    SAVEPOINTs, and pysqlite's implicit transaction handling means those do
    not nest the way they do on other databases — the code under test calls
    `commit()` and the data survives. Seven DELETEs are unglamorous and
    obviously correct.

    Wiping *before* rather than after means a test that dies mid-way cannot
    poison the next one.
    """
    with engine.begin() as connection:
        for table in TABLES_IN_DELETE_ORDER:
            connection.execute(text(f"DELETE FROM {table}"))

    # expire_on_commit=False matches the application's SessionLocal, so tests
    # exercise the same post-commit behaviour the app has.
    with Session(bind=engine, expire_on_commit=False) as session:
        yield session


@pytest.fixture
def client(session):
    """A test client wired to the same throwaway session as the test."""
    from fastapi.testclient import TestClient

    app.dependency_overrides[get_session] = lambda: session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# Factories
#
# Deliberately tiny and explicit. A shared "realistic" fixture would make every
# test depend on data it does not care about, and a change to that data would
# break tests for unrelated reasons.
# ---------------------------------------------------------------------------


@pytest.fixture
def make(session):
    return Factory(session)


class Factory:
    def __init__(self, session: Session) -> None:
        self.session = session
        self._n = 0

    def _next(self) -> int:
        self._n += 1
        return self._n

    def account(self, name: str | None = None, type: str = "chequing") -> Account:
        account = Account(name=name or f"Account {self._next()}", type=type)
        self.session.add(account)
        # Committed, not just flushed: a test that provokes an IntegrityError
        # has to roll back afterwards, and a rollback would discard anything
        # merely flushed. The outer transaction still discards it all at the end.
        self.session.commit()
        return account

    def category(self, name: str | None = None, kind: str = "expense") -> Category:
        category = Category(name=name or f"Category {self._next()}", kind=kind)
        self.session.add(category)
        # Committed, not just flushed: a test that provokes an IntegrityError
        # has to roll back afterwards, and a rollback would discard anything
        # merely flushed. The outer transaction still discards it all at the end.
        self.session.commit()
        return category

    def budget(self, category: Category, year: int, month: int, limit_cents: int) -> Budget:
        budget = Budget(category_id=category.id, year=year, month=month, limit_cents=limit_cents)
        self.session.add(budget)
        # Committed, not just flushed: a test that provokes an IntegrityError
        # has to roll back afterwards, and a rollback would discard anything
        # merely flushed. The outer transaction still discards it all at the end.
        self.session.commit()
        return budget

    def goal(
        self,
        name: str | None = None,
        target_cents: int = 100_000,
        account: Account | None = None,
        target_date: date | None = None,
    ) -> Goal:
        goal = Goal(
            name=name or f"Goal {self._next()}",
            target_cents=target_cents,
            account_id=account.id if account else None,
            target_date=target_date,
        )
        self.session.add(goal)
        # Committed, not just flushed: a test that provokes an IntegrityError
        # has to roll back afterwards, and a rollback would discard anything
        # merely flushed. The outer transaction still discards it all at the end.
        self.session.commit()
        return goal

    def transaction(
        self,
        account: Account,
        type: str,
        amount_cents: int,
        occurred_on: date,
        category: Category | None = None,
        goal: Goal | None = None,
        transfer_group_id: str | None = None,
        description: str | None = None,
    ) -> Transaction:
        transaction = Transaction(
            account_id=account.id,
            type=type,
            amount_cents=amount_cents,
            occurred_on=occurred_on,
            category_id=category.id if category else None,
            goal_id=goal.id if goal else None,
            transfer_group_id=transfer_group_id,
            description=description,
        )
        self.session.add(transaction)
        # Committed, not just flushed: a test that provokes an IntegrityError
        # has to roll back afterwards, and a rollback would discard anything
        # merely flushed. The outer transaction still discards it all at the end.
        self.session.commit()
        return transaction

    def spend(
        self,
        account: Account,
        category: Category,
        cents: int,
        occurred_on: date,
    ) -> Transaction:
        """An expense, taking a positive amount and storing it negative."""
        return self.transaction(account, "expense", -abs(cents), occurred_on, category=category)
