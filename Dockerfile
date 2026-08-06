# The database is a file on a mounted volume, so this image only has to carry
# the app and its dependencies — no database server, no connection pooling
# service, nothing to keep in sync.

FROM python:3.13-slim

# gosu drops privileges cleanly while still forwarding signals, which `su`
# does not. Without correct signal forwarding the container ignores SIGTERM
# and gets killed rather than shutting down when the host redeploys.
RUN apt-get update \
    && apt-get install -y --no-install-recommends gosu \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH"

# Dependencies first and on their own layer: they change far less often than
# the code, so edits to the app do not reinstall the world.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY alembic.ini ./
COPY migrations ./migrations
COPY scripts ./scripts
COPY app ./app

# The app runs as a normal user. The volume arrives owned by root, so the
# entrypoint fixes that as root before stepping down.
RUN useradd --create-home --uid 10001 app

EXPOSE 8080

# Migrations run at boot rather than as a separate release step. There is one
# machine and one SQLite file, so there is no window where two versions race
# each other, and it means a deploy can never land code ahead of its schema.
#
# Written inline rather than as a shell script on purpose: a .sh file authored
# on Windows picks up CRLF line endings, and `/bin/sh` fails on the stray
# carriage return with an error that says nothing useful.
CMD ["/bin/sh", "-c", "\
mkdir -p /data && chown -R app:app /data && \
gosu app alembic upgrade head && \
exec gosu app uvicorn app.main:app \
  --host 0.0.0.0 --port 8080 \
  --proxy-headers --forwarded-allow-ips='*'"]
