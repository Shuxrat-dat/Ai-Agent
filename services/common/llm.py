"""LLM providers behind one tiny interface (ADR-0002), shared by all services:
swapping the vendor must not touch consumers. `complete(messages) -> str`."""

import logging
import re
from pathlib import Path

import ollama
from openai import OpenAI, OpenAIError
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
_THINK_RE = re.compile(r"<think>.*?</think>\s*", re.DOTALL)


class LLMSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # "openai" (основной, ADR-0002) или "ollama" (локальный резерв без затрат)
    llm_provider: str = "openai"
    openai_api_key: str = ""
    openai_model: str = "gpt-5.4-mini"
    ollama_host: str = "http://127.0.0.1:11434"
    ollama_chat_model: str = "qwen3:8b"


class LLMError(RuntimeError):
    pass


class OpenAIChat:
    def __init__(self, api_key: str, model: str):
        self._client = OpenAI(api_key=api_key)
        self.model = model
        self.name = f"openai/{model}"

    def complete(self, messages: list[dict]) -> str:
        try:
            response = self._client.chat.completions.create(
                model=self.model, messages=messages
            )
        except OpenAIError as exc:
            logger.warning("OpenAI error: %s", exc)
            raise LLMError(_openai_message(exc)) from exc
        return (response.choices[0].message.content or "").strip()


class OllamaChat:
    def __init__(self, host: str, model: str):
        self._client = ollama.Client(host=host)
        self.model = model
        self.name = f"ollama/{model}"

    def complete(self, messages: list[dict]) -> str:
        try:
            try:
                response = self._client.chat(model=self.model, messages=messages, think=False)
            except TypeError:  # older client without `think`
                response = self._client.chat(model=self.model, messages=messages)
        except Exception as exc:
            logger.warning("Ollama chat error: %s", exc)
            raise LLMError(
                f"Локальная модель недоступна: {exc}. Проверьте, что Ollama запущена "
                f"и модель скачана (ollama pull {self.model})."
            ) from exc
        content = (response.message.content or "").strip()
        # qwen3 и другие thinking-модели могут вернуть <think>-блок — убираем.
        return _THINK_RE.sub("", content).strip()


def _openai_message(exc: OpenAIError) -> str:
    text = str(exc)
    if "insufficient_quota" in text:
        return (
            "На аккаунте OpenAI закончились API-кредиты (это отдельный от ChatGPT Plus "
            "баланс). Пополните на platform.openai.com → Billing, либо переключитесь на "
            "локальную модель: LLM_PROVIDER=ollama в .env."
        )
    return f"LLM недоступен: {text}"


def build_llm(settings: LLMSettings | None = None):
    settings = settings or LLMSettings()
    if settings.llm_provider.lower() == "ollama":
        return OllamaChat(settings.ollama_host, settings.ollama_chat_model)
    return OpenAIChat(settings.openai_api_key, settings.openai_model)
