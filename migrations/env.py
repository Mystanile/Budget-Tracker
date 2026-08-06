from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

from app import models  # noqa: F401  — import registers models on Base.metadata
from app.config import settings

# Importing app.db registers the connect-event listener that switches foreign
# keys on, and it applies to every engine — including the one built below and
# the throwaway ones tests create.
from app.db import Base

# Alembic Config object, providing access to values in alembic.ini.
config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# The database location normally comes from app/config.py so there is one
# source of truth for it — but a caller that has already supplied a URL wins.
# That is what lets the test suite run these migrations against a temporary
# file instead of the real database.
if not config.get_main_option("sqlalchemy.url", ""):
    config.set_main_option("sqlalchemy.url", settings.database_url)

database_url = config.get_main_option("sqlalchemy.url")

target_metadata = Base.metadata

# SQLite cannot ALTER TABLE for most operations — dropping a column, changing a
# type, or adding a constraint all fail. Batch mode rewrites those as a
# create-copy-drop-rename sequence, which is the only way such migrations can
# run on this database.
BATCH_OPTIONS = {"render_as_batch": True}


def run_migrations_offline() -> None:
    """Emit SQL to stdout without connecting to a database."""
    context.configure(
        url=database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        **BATCH_OPTIONS,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations against a live connection.

    The engine is built from the resolved URL rather than imported from
    app.db, so the same migrations can target the real database or a test one.
    The foreign-key pragma still applies: app.db's listener is registered
    against the Engine class, not one instance.
    """
    engine = create_engine(database_url, poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            **BATCH_OPTIONS,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
