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

    # "openai" (основной, ADR-0002) или "ollama" (локальный резерв, пока нет API-кредитов)
    llm_provider: str = "openai"

    openai_api_key: str = ""
    openai_model: str = "gpt-5.4-mini"

    ollama_host: str = "http://127.0.0.1:11434"
    ollama_chat_model: str = "qwen3:8b"

    rag_top_k: int = 6
    # How many last (user, assistant) exchanges to keep per chat
    history_turns: int = 6

    def allowed_ids(self) -> frozenset[int]:
        ids = set()
        for part in self.tg_allowed_user_ids.replace(";", ",").split(","):
            part = part.strip()
            if part.isdigit():
                ids.add(int(part))
        return frozenset(ids)


def get_settings() -> Settings:
    return Settings()
