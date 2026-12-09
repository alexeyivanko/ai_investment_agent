from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # Telegram
    telegram_bot_token: str
    telegram_allowed_user_ids: str = ""
    telegram_proxy: str | None = None
    telegram_request_timeout: float = 30.0

    # LLM (OpenAI-совместимый API)
    llm_base_url: str = "https://openrouter.ai/api/v1"
    llm_api_key: str
    llm_model: str
    llm_temperature: float = 0.2
    llm_timeout: float = 120.0
    llm_max_tool_iterations: int = 12
    llm_http_referer: str | None = None
    llm_app_title: str | None = None

    # БД
    database_url: str

    # Прочее
    log_level: str = "INFO"
    history_max_messages: int = 40
    app_timezone: str = "UTC"
    documentation_dir: Path = PROJECT_ROOT / "documentation"
    migrations_dir: Path = PROJECT_ROOT / "migrations"

    @field_validator("llm_http_referer", "llm_app_title", "telegram_proxy", mode="before")
    @classmethod
    def _empty_to_none(cls, value):
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @property
    def allowed_user_ids(self) -> set[int]:
        ids: set[int] = set()
        for part in self.telegram_allowed_user_ids.split(","):
            part = part.strip()
            if part:
                ids.add(int(part))
        return ids

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.app_timezone)


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
