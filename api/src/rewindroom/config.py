"""Settings. Every value can come from the environment or from `.env`, as `REWINDROOM_<NAME>`."""

import secrets
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

API_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="REWINDROOM_", env_file=API_DIR.parent / ".env", extra="ignore")

    database_url: SecretStr = SecretStr("postgresql://rewindroom:rewindroom@localhost:5433/rewindroom")
    allowed_origins: list[str] = ["http://localhost:5173", "http://localhost:4173"]
    # Signs the sign-in tokens. Without one, each start makes its own, and everybody signs in again.
    token_secret: SecretStr = Field(default_factory=lambda: SecretStr(secrets.token_hex(32)), min_length=32)
    runs_per_day: int = 100
    migrations_dir: Path = API_DIR / "migrations"
