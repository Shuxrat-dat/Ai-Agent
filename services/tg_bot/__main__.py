"""Entry point: uv run python -m services.tg_bot"""

import asyncio
import logging
import sys

from services.kb.factory import build_search_service

from .bot import BotApp
from .config import get_settings
from .llm import build_llm
from .rag import RagAnswerer


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    settings = get_settings()
    if not settings.tg_bot_token:
        sys.exit("TG_BOT_TOKEN не задан в .env")
    if settings.llm_provider.lower() == "openai" and not settings.openai_api_key:
        sys.exit("OPENAI_API_KEY не задан в .env (или установите LLM_PROVIDER=ollama)")

    kb_settings, store, search = build_search_service()
    # Fail fast с понятной ошибкой, если Ollama не запущена или модель не скачана.
    search.embedder.ensure_ready()

    llm = build_llm(settings)
    logging.getLogger(__name__).info("LLM-провайдер: %s", llm.name)
    answerer = RagAnswerer(search, llm, top_k=settings.rag_top_k)
    app = BotApp(settings, answerer, store)
    asyncio.run(app.run())


if __name__ == "__main__":
    main()
