"""Settings for the Telegram bot service. Env names match .env keys exactly
(no prefix): TG_BOT_TOKEN, TG_ALLOWED_USER_IDS, OPENAI_API_KEY, OPENAI_MODEL."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    tg_bot_token: str = ""
    # Comma-separated Telegram user ids. Empty = deny everyone (bot only echoes ids).
    tg_allowed_user_ids: str = ""

    # Настройки LLM-провайдера живут в services.common.llm.LLMSettings

    rag_top_k: int = 6
    # How many last (user, assistant) exchanges to keep per chat
    history_turns: int = 6

    def allowed_ids_ordered(self) -> list[int]:
        """ID в порядке из .env: первый — владелец (ему идут алерты)."""
        ids: list[int] = []
        for part in self.tg_allowed_user_ids.replace(";", ",").split(","):
            part = part.strip()
            if part.isdigit() and int(part) not in ids:
                ids.append(int(part))
        return ids

    def allowed_ids(self) -> frozenset[int]:
        return frozenset(self.allowed_ids_ordered())


def get_settings() -> Settings:
    return Settings()
