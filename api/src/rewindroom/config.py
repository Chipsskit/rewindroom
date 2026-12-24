"""Settings. Every value can come from the environment or from `.env`, as `REWINDROOM_<NAME>`."""

import secrets
from pathlib import Path
from typing import Any

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

API_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="REWINDROOM_", env_file=API_DIR.parent / ".env", extra="ignore")

    database_url: SecretStr = SecretStr("postgresql://rewindroom:rewindroom@localhost:5433/rewindroom")
    allowed_origins: list[str] = ["http://localhost:5173", "http://localhost:4173"]
    # Signs the sign-in tokens. Without one, each start makes its own, and everybody signs in again.
    token_secret: SecretStr = Field(default_factory=lambda: SecretStr(secrets.token_hex(32)), min_length=32)
    # Any server that speaks the OpenAI chat format. Without a model, the server cannot start live runs.
    llm_base_url: str = ""
    llm_api_key: SecretStr = SecretStr("")
    llm_model: str = ""
    llm_timeout_seconds: float = 60
    # Thinking counts as output for many models. With a small limit, they stop before they answer.
    llm_max_output_tokens: int = 4_000
    # US dollars per million tokens. An unknown price stays empty instead of being guessed.
    llm_input_price: float | None = None
    llm_output_price: float | None = None
    llm_extra_body: dict[str, Any] = Field(default_factory=dict)

    max_active_runs: int = 3
    max_steps: int = 60  # of one run in total, also after rewinds, so nobody can spend the quota on one run
    runs_per_day: int = 100
    migrations_dir: Path = API_DIR / "migrations"

    @property
    def has_model(self) -> bool:
        return bool(self.llm_base_url and self.llm_model)
