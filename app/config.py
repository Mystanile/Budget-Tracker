from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"

# as_posix() matters here: a Windows path with backslashes is not a valid
# SQLAlchemy URL. Forward slashes work on Windows and macOS alike.
DEFAULT_DATABASE_URL = f"sqlite:///{(DATA_DIR / 'budget.db').as_posix()}"


class Settings(BaseSettings):
    """Application settings, overridable by environment variables or a .env file.

    Every field has a working default, so the app runs with no configuration
    at all. A .env file is only needed to deviate from those defaults.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = DEFAULT_DATABASE_URL
    debug: bool = False

    # ----------------------------------------------------------------- auth
    #
    # Login is off unless a password hash is configured. That means local
    # development needs no setup, and — more importantly — a deployment that
    # forgets to set one fails closed in the obvious direction: you notice
    # immediately that it is asking for no password, rather than discovering
    # months later that it never was.
    #
    # Generate a hash with:  uv run python -m scripts.hash_password
    auth_password_hash: str = ""

    # Signs the session cookie. Must be set wherever auth is on, or logins
    # would not survive a restart. Generate with:
    #   python -c "import secrets; print(secrets.token_urlsafe(48))"
    session_secret: str = ""

    # Cookies are HTTPS-only in anything but local development.
    cookie_secure: bool = True

    session_days: int = 14

    @property
    def auth_enabled(self) -> bool:
        return bool(self.auth_password_hash)


settings = Settings()

if settings.auth_enabled and not settings.session_secret:
    raise RuntimeError(
        "AUTH_PASSWORD_HASH is set but SESSION_SECRET is not. Without a stable "
        "secret every restart would sign cookies differently and log you "
        "straight back out. Generate one with:\n"
        '  python -c "import secrets; print(secrets.token_urlsafe(48))"'
    )
