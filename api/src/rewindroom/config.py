"""Settings. Every value can come from the environment or from `.env`, as `REWINDROOM_<NAME>`."""

from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

API_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="REWINDROOM_", env_file=API_DIR.parent / ".env", extra="ignore")

    database_url: SecretStr = SecretStr("postgresql://rewindroom:rewindroom@localhost:5433/rewindroom")
    allowed_origins: list[str] = ["http://localhost:5173", "http://localhost:4173"]
