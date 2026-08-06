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


settings = Settings()
