"""Тесты ожидания готовности Ollama (устойчивость к гонке при автозапуске)."""

import pytest

from services.kb.embedder import EmbeddingError, OllamaEmbedder


def _embedder() -> OllamaEmbedder:
    # Конструктор только создаёт клиента, без сети.
    return OllamaEmbedder(host="http://127.0.0.1:11434", model="bge-m3")


def test_wait_ready_retries_then_succeeds(monkeypatch):
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise EmbeddingError("Ollama ещё не готова")

    emb = _embedder()
    monkeypatch.setattr(emb, "ensure_ready", flaky)
    monkeypatch.setattr("time.sleep", lambda *_: None)
    emb.wait_ready(timeout=10, interval=0.01)
    assert calls["n"] == 3  # две неудачи, третья успешна


def test_wait_ready_raises_after_timeout(monkeypatch):
    def always_fail():
        raise EmbeddingError("Ollama недоступна")

    emb = _embedder()
    monkeypatch.setattr(emb, "ensure_ready", always_fail)
    monkeypatch.setattr("time.sleep", lambda *_: None)
    with pytest.raises(EmbeddingError):
        emb.wait_ready(timeout=0.05, interval=0.01)
