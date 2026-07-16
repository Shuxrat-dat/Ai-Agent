"""RAG answering: KB search → context assembly → LLM completion.

LLM providers live in llm.py (ADR-0002): swapping the vendor must not touch
RAG logic or the bot."""

import logging

from services.kb.embedder import EmbeddingError
from services.kb.search import SearchService

from services.common.llm import LLMError

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """Ты — персональный торговый ассистент Шухрата. Его база знаний построена \
на методологии Александра Герчика (уровни, риск-менеджмент, чек-листы, сетапы) с элементами \
ICT/SMC и объёмного анализа.

Правила:
1. Опирайся В ПЕРВУЮ ОЧЕРЕДЬ на фрагменты из его заметок (блок «Контекст из базы знаний»). \
Его формулировки и правила приоритетнее общих знаний.
2. Не перечисляй источники сам — список заметок добавится к ответу автоматически. \
Не выдумывай содержимое заметок.
3. Если в заметках ответа нет — скажи это прямо и только потом отвечай из общих знаний \
с пометкой «(вне базы знаний)».
4. Отвечай по-русски, структурно и по делу. Без воды.
5. Ты аналитический инструмент: разбирай рынок и методологию, но не давай персональных \
инвестиционных рекомендаций «купи/продай» — вместо этого формулируй сценарии, условия \
и инвалидацию по правилам из базы знаний."""


class RagError(RuntimeError):
    """User-presentable failure (KB or LLM unavailable)."""


def build_context(hits: list[dict], max_chars: int = 12000) -> str:
    blocks: list[str] = []
    used = 0
    for i, hit in enumerate(hits, 1):
        location = f"{hit['note_path']}" + (f" › {hit['breadcrumb']}" if hit["breadcrumb"] else "")
        block = f"[{i}] {location}\n{hit['text']}"
        if used + len(block) > max_chars:
            break
        blocks.append(block)
        used += len(block)
    return "\n\n---\n\n".join(blocks)


class RagAnswerer:
    def __init__(self, search: SearchService, llm, top_k: int = 6):
        self._search = search
        self._llm = llm
        self._top_k = top_k

    def answer(self, question: str, history: list[dict] | None = None) -> str:
        """Blocking call — run via asyncio.to_thread from the bot."""
        try:
            hits = self._search.query(question, k=self._top_k)
        except EmbeddingError as exc:
            raise RagError(f"База знаний недоступна: {exc}") from exc

        context = build_context(hits)
        user_message = (
            f"Контекст из базы знаний:\n\n{context}\n\n---\n\nВопрос: {question}"
            if context
            else f"Контекст из базы знаний пуст (ничего релевантного не найдено).\n\nВопрос: {question}"
        )

        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            *(history or []),
            {"role": "user", "content": user_message},
        ]
        try:
            content = self._llm.complete(messages)
        except LLMError as exc:
            raise RagError(str(exc)) from exc

        if not content:
            raise RagError("LLM вернул пустой ответ — попробуйте переформулировать вопрос.")
        return _with_sources(content, hits)


def _with_sources(content: str, hits: list[dict], max_sources: int = 4) -> str:
    """Deterministic sources footer from the actually retrieved notes —
    модели любят ссылаться на номера блоков или выдумывать пути."""
    seen: list[str] = []
    for hit in hits:
        path = hit["note_path"]
        if path not in seen:
            seen.append(path)
        if len(seen) >= max_sources:
            break
    if not seen:
        return content
    return f"{content}\n\n📚 Материалы: {', '.join(seen)}"


def split_for_telegram(text: str, limit: int = 4096) -> list[str]:
    """Split a long reply on paragraph/line boundaries into Telegram-sized parts."""
    if len(text) <= limit:
        return [text]
    parts: list[str] = []
    current = ""
    for para in text.split("\n\n"):
        candidate = f"{current}\n\n{para}" if current else para
        if len(candidate) <= limit:
            current = candidate
            continue
        if current:
            parts.append(current)
            current = ""
        while len(para) > limit:  # a single paragraph longer than the limit
            parts.append(para[:limit])
            para = para[limit:]
        current = para
    if current:
        parts.append(current)
    return parts
