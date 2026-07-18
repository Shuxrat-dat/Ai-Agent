"""Фоновый воркер окна: держит AgentBrain в отдельном потоке, чтобы UI не подвисал
на обращениях к мосту/модели. Общается с окном через сигналы Qt."""

import logging

from PyQt6.QtCore import QObject, pyqtSignal, pyqtSlot

logger = logging.getLogger(__name__)


class AgentWorker(QObject):
    replyReady = pyqtSignal(str, str, str)  # text, kind, image_path
    busy = pyqtSignal(bool)
    statusUpdate = pyqtSignal(dict)  # {"mt5": bool, "llm": bool}

    def __init__(self, brain=None):
        super().__init__()
        self._brain = brain

    @pyqtSlot()
    def setup(self) -> None:
        # Тяжёлая сборка (LanceDB, клиенты) — уже в потоке воркера, не в UI.
        if self._brain is None:
            from services.control.brain import build_brain

            self._brain = build_brain()
        self.refresh_status()

    @pyqtSlot(str)
    def process(self, text: str) -> None:
        self.busy.emit(True)
        try:
            reply = self._brain.handle(text)
        except Exception as exc:  # noqa: BLE001 — окно не должно падать от одной команды
            logger.exception("brain failed")
            self.replyReady.emit(f"Внутренняя ошибка: {exc}", "error", "")
            return
        finally:
            self.busy.emit(False)
        self.replyReady.emit(reply.text, reply.kind, reply.image_path or "")

    @pyqtSlot()
    def refresh_status(self) -> None:
        mt5_ok = False
        try:
            mt5_ok = self._brain.operator.adapter.bridge.is_bridge_alive(probe_timeout=2.0)
        except Exception:  # noqa: BLE001
            mt5_ok = False
        self.statusUpdate.emit({"mt5": mt5_ok, "llm": _llm_alive(self._brain.llm)})


def _llm_alive(llm) -> bool:
    """Реальная проверка провайдера: для локальной модели — пинг Ollama, для облака —
    наличие клиента (проверять квоту каждые 15с не будем)."""
    name = getattr(llm, "name", "")
    if name.startswith("ollama"):
        try:
            import ollama

            host = getattr(llm, "_client", None)
            client = host if host is not None else ollama.Client()
            client.list()
            return True
        except Exception:  # noqa: BLE001
            return False
    return bool(name)  # openai/иной облачный клиент сконструирован
