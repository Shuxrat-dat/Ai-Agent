"""Embeddings via a local Ollama daemon (GPU). Kept behind a small interface so the
model/backend can be swapped without touching the pipeline (see ADR-0001)."""

import logging
import time

from ollama import Client, ResponseError

logger = logging.getLogger(__name__)


class EmbeddingError(RuntimeError):
    pass


class OllamaEmbedder:
    def __init__(self, host: str, model: str, batch_size: int = 16):
        self._client = Client(host=host)
        self._host = host
        self.model = model
        self.batch_size = batch_size
        self._ready = False

    def ensure_ready(self) -> None:
        if self._ready:
            return
        try:
            available = {m.model for m in self._client.list().models}
        except Exception as exc:
            raise EmbeddingError(
                f"Ollama недоступна на {self._host}: {exc}. Запустите Ollama и повторите."
            ) from exc
        base = self.model.split(":")[0]
        if not any(name.split(":")[0] == base for name in available):
            raise EmbeddingError(
                f"Модель '{self.model}' не найдена в Ollama. Выполните: ollama pull {self.model}"
            )
        self._ready = True

    def wait_ready(self, timeout: float = 180.0, interval: float = 5.0) -> None:
        """Дождаться готовности Ollama до `timeout` секунд, а не падать сразу.
        Нужно при автозапуске: сервис может стартовать раньше Ollama (гонка при
        загрузке Windows). По истечении таймаута пробрасывает последнюю ошибку."""
        deadline = time.time() + timeout
        while True:
            try:
                self.ensure_ready()
                return
            except EmbeddingError as exc:
                if time.time() >= deadline:
                    raise
                logger.warning("Ollama ещё не готова — жду %.0fс (%s)", interval, exc)
                time.sleep(interval)

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self.batch_size):
            batch = texts[start : start + self.batch_size]
            response = self._with_retry(lambda b=batch: self._client.embed(model=self.model, input=b))
            vectors.extend(response.embeddings)
        if len(vectors) != len(texts):
            raise EmbeddingError(
                f"Ollama вернула {len(vectors)} векторов на {len(texts)} текстов"
            )
        return vectors

    def embed_query(self, query: str) -> list[float]:
        return self.embed_texts([query])[0]

    @staticmethod
    def _with_retry(fn, attempts: int = 3):
        """Retry transient failures only: a 4xx from Ollama is a permanent
        request/config error and is surfaced immediately."""
        for attempt in range(attempts):
            try:
                return fn()
            except ResponseError as exc:
                status = getattr(exc, "status_code", None)
                if status is not None and 400 <= status < 500:
                    raise EmbeddingError(
                        f"Ollama отклонила запрос ({status}): {exc}"
                    ) from exc
                if attempt == attempts - 1:
                    raise EmbeddingError(f"Ошибка эмбеддинга через Ollama: {exc}") from exc
                time.sleep(1.5 * (attempt + 1))
            except Exception as exc:
                if attempt == attempts - 1:
                    raise EmbeddingError(f"Ошибка эмбеддинга через Ollama: {exc}") from exc
                time.sleep(1.5 * (attempt + 1))
