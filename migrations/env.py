from logging.config import fileConfig

from alembic import context

from app import models  # noqa: F401  — import registers models on Base.metadata
from app.config import settings
from app.db import Base, engine

# Alembic Config object, providing access to values in alembic.ini.
config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# The database location lives in app/config.py, not alembic.ini, so there is
# exactly one source of truth for it.
config.set_main_option("sqlalchemy.url", settings.database_url)

target_metadata = Base.metadata

# SQLite cannot ALTER TABLE for most operations — dropping a column, changing a
# type, or adding a constraint all fail. Batch mode rewrites those as a
# create-copy-drop-rename sequence, which is the only way such migrations can
# run on this database.
BATCH_OPTIONS = {"render_as_batch": True}


def run_migrations_offline() -> None:
    """Emit SQL to stdout without connecting to a database."""
    context.configure(
        url=settings.database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        **BATCH_OPTIONS,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations against a live connection.

    Reuses the application's engine so migrations run under exactly the same
    connection settings as the app — including the foreign-key pragma.
    """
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
