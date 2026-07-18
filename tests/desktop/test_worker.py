"""Тесты проверки статуса LLM в десктоп-воркере (без Qt-цикла и без реальной модели)."""

from services.desktop.worker import _llm_alive


class FakeClient:
    def __init__(self, raises: bool):
        self._raises = raises

    def list(self):
        if self._raises:
            raise RuntimeError("ollama down")
        return {"models": []}


class FakeOllamaLLM:
    def __init__(self, alive: bool):
        self.name = "ollama/qwen3:8b"
        self._client = FakeClient(raises=not alive)


class FakeOpenAILLM:
    name = "openai/gpt-5.4-mini"


def test_ollama_alive_pings_client():
    assert _llm_alive(FakeOllamaLLM(alive=True)) is True


def test_ollama_down_is_detected():
    assert _llm_alive(FakeOllamaLLM(alive=False)) is False


def test_openai_client_considered_up():
    assert _llm_alive(FakeOpenAILLM()) is True


def test_unknown_llm_is_down():
    assert _llm_alive(object()) is False
