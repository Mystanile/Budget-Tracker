import contextlib
import sqlite3
from collections.abc import Generator

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import DATA_DIR, settings

# Best effort. On a host where the app directory is read-only, the database
# lives somewhere else entirely — DATABASE_URL says where — and failing to
# create an unused default directory should not stop the app booting.
with contextlib.suppress(OSError):
    DATA_DIR.mkdir(parents=True, exist_ok=True)

# check_same_thread=False: FastAPI runs synchronous endpoints in a threadpool,
# so a pooled connection may be handed to a different thread than the one that
# opened it. SQLAlchemy's pool still guarantees one thread uses it at a time.
_connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}

engine = create_engine(
    settings.database_url,
    echo=settings.debug,
    connect_args=_connect_args,
)

# expire_on_commit=False: without it, touching any attribute after a commit
# fires a fresh SELECT, and doing so after the session closes raises
# DetachedInstanceError. In request-scoped sessions the in-memory values are
# already current, so the refresh buys nothing.
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""


@event.listens_for(Engine, "connect")
def _configure_sqlite_connection(dbapi_connection, connection_record) -> None:
    """Apply per-connection SQLite pragmas.

    Registered against the Engine class rather than a single instance so that
    test engines get the same treatment as the application engine.
    """
    if not isinstance(dbapi_connection, sqlite3.Connection):
        return

    cursor = dbapi_connection.cursor()
    # SQLite ignores foreign key constraints unless this is set, and it resets
    # on every new connection. Without it, deleting an account would silently
    # orphan its transactions instead of raising.
    cursor.execute("PRAGMA foreign_keys=ON")
    # Write-ahead logging: readers no longer block the writer, which avoids
    # spurious "database is locked" errors when requests overlap.
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.close()


def get_session() -> Generator[Session]:
    """FastAPI dependency yielding a request-scoped session."""
    with SessionLocal() as session:
        yield session
