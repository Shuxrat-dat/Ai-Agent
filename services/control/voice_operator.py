"""«Джарвис» — всегда-включённый голосовой оператор на ПК (без окна).

Тонкий слой над общими компонентами: MicListener (микрофон+VAD+Whisper) → слово
активации/окно продолжения → AgentBrain (та же маршрутизация, что у окна и бота) →
локальная озвучка (SAPI5). Вся «умная» логика — в AgentBrain, здесь только голос.

Запуск: uv run python -m services.control.voice_operator
Настройки: JARVIS_ENERGY (порог голоса), JARVIS_FOLLOWUP (окно продолжения, сек).
Микрофон/динамики я проверить в песочнице не могу — тестируется на машине пользователя."""

import logging
import os
import re
import time

from services.common.stt import Transcriber

from .brain import AgentBrain, build_brain
from .intent import parse as parse_intent
from .mic import MicListener
from .wake import extract_command

logger = logging.getLogger(__name__)

FOLLOWUP_SECONDS = float(os.getenv("JARVIS_FOLLOWUP", "8"))


class VoiceAssistant:
    def __init__(self, brain: AgentBrain | None = None):
        self._transcriber = Transcriber("small")
        self._brain = brain or build_brain()
        self._tts = _make_tts()
        self._listener: MicListener | None = None
        self._followup_until = 0.0

    def run(self) -> None:
        self._listener = MicListener(self._transcriber, self._on_transcript)
        self.say("На связи. Скажите: Джарвис — и команду.")
        logger.info("Слушаю микрофон. Активация: «Джарвис». Ctrl+C — выход.")
        try:
            self._listener.run()  # блокирующий цикл
        except KeyboardInterrupt:
            logger.info("Остановлено.")
        finally:
            self._listener.stop()

    # -- обработка фразы (вызывается из потока микрофона) ---------------------

    def _on_transcript(self, transcript: str) -> None:
        logger.info("расслышал: %s", transcript)

        # 1. подтверждение ожидающей команды — принимаем «да/нет» без активации
        if self._brain.has_pending:
            command = extract_command(transcript)
            self._reply(command if command is not None else transcript)
            return

        # 2. слово активации / окно продолжения
        command = extract_command(transcript)
        if command is None:
            # в окне продолжения принимаем ТОЛЬКО команды графика,
            # случайную речь в LLM не шлём
            if time.time() < self._followup_until and parse_intent(transcript) is not None:
                self._reply(transcript)
            return
        if not command:
            self.say("Да, слушаю.")
            self._followup_until = time.time() + FOLLOWUP_SECONDS
            return

        self._reply(command)

    def _reply(self, text: str) -> None:
        reply = self._brain.handle(text)
        if reply.kind != "none":
            self.say(reply.text)
        self._followup_until = time.time() + FOLLOWUP_SECONDS

    # -- озвучка --------------------------------------------------------------

    def say(self, text: str) -> None:
        clean = re.sub(r"[✅⚠️❓📊🟢🔴⚪ℹ️👁]", "", text).strip()
        logger.info("говорю: %s", clean[:150])
        if self._tts is None:
            return
        if self._listener is not None:
            self._listener.muted = True  # не записываем собственный голос из колонок
        try:
            self._tts(clean)
        except Exception:  # noqa: BLE001
            logger.exception("TTS failed")
        finally:
            if self._listener is not None:
                self._listener.drain()
                self._listener.muted = False


def _make_tts():
    """Локальная озвучка через SAPI5 (pyttsx3) — без сети."""
    try:
        import pyttsx3

        engine = pyttsx3.init()
        for voice in engine.getProperty("voices"):
            if "russ" in voice.name.lower() or "ru" in (voice.id or "").lower():
                engine.setProperty("voice", voice.id)
                break

        def speak(text: str) -> None:
            engine.say(text)
            engine.runAndWait()

        return speak
    except Exception:  # noqa: BLE001
        logger.warning("pyttsx3 недоступен — отвечаю только в лог")
        return None


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    VoiceAssistant().run()


if __name__ == "__main__":
    main()
