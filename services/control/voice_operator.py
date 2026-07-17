"""«Джарвис» — всегда-включённый голосовой оператор на ПК.

Слушает микрофон, детектит речь энергетическим VAD, расшифровывает фразу локальным
Whisper, и если она начинается со слова активации («Джарвис …») — выполняет команду
графика (ControlOperator), живой анализ рынка (M4) или отвечает из базы знаний (RAG),
проговаривая ответ вслух.

Запуск: uv run python -m services.control.voice_operator
Настройки через переменные окружения: JARVIS_ENERGY (порог голоса, default 0.010),
JARVIS_FOLLOWUP (окно продолжения в секундах, default 8).

Микрофон/динамики я проверить в песочнице не могу — тестируется на машине пользователя."""

import logging
import os
import queue
import re
import tempfile
import time
import wave
from pathlib import Path

import numpy as np

from services.common.stt import Transcriber
from services.kb.factory import build_search_service
from services.tg_bot.rag import RagAnswerer

from .adapters.mt5_drawing_adapter import MT5DrawingAdapter
from .intent import SYMBOL_ALIASES
from .operator import ControlOperator
from .safety import ControlPolicy
from .wake import extract_command

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16000
FRAME = 1600  # 100 мс
SILENCE_FRAMES = 8  # ~0.8 с тишины = конец фразы
MAX_UTTERANCE_FRAMES = 80  # ~8 с максимум
ENERGY_THRESHOLD = float(os.getenv("JARVIS_ENERGY", "0.010"))
FOLLOWUP_SECONDS = float(os.getenv("JARVIS_FOLLOWUP", "8"))

_ANALYSIS_RE = re.compile(r"проанализ|анализ|что по рынку|что происходит|обстановк")


def wants_analysis(command: str) -> str | None:
    """Команда живого анализа? Возвращает символ (default XAUUSD) или None."""
    low = command.lower()
    if not _ANALYSIS_RE.search(low):
        return None
    for word, symbol in SYMBOL_ALIASES.items():
        if word in low:
            return symbol
    m = re.search(r"\b([a-z]{3,6}\d{0,3})\b", low)
    if m and m.group(1).upper() not in ("H1", "H4", "D1", "M15"):
        return m.group(1).upper()
    return "XAUUSD"


class VoiceAssistant:
    def __init__(self):
        self._q: queue.Queue = queue.Queue()
        self._speaking = False  # глушим микрофон, пока говорим сами (анти-самозахват)
        self._followup_until = 0.0
        self._pending = None
        self._transcriber = Transcriber("small")
        kb_settings, _, self._search = build_search_service()
        self._data_dir = kb_settings.data_dir
        from services.common.llm import build_llm

        self._llm = build_llm()
        self._answerer = RagAnswerer(self._search, self._llm, top_k=5)
        self._operator = ControlOperator(
            MT5DrawingAdapter(),
            ControlPolicy(),
            log_dir=kb_settings.data_dir / "control-log",
        )
        self._engine = None  # AnalysisEngine — лениво, при первом «проанализируй»
        self._tts = _make_tts()

    # -- аудио --------------------------------------------------------------

    def _on_audio(self, indata, frames, time_info, status):
        if status:
            logger.debug("audio status: %s", status)
        if not self._speaking:  # собственный голос из колонок не записываем
            self._q.put(indata.copy())

    def run(self) -> None:
        import sounddevice as sd

        self.say("На связи. Скажите: Джарвис — и команду.")
        logger.info("Слушаю микрофон. Активация: «Джарвис». Ctrl+C — выход.")
        with sd.InputStream(
            samplerate=SAMPLE_RATE, channels=1, dtype="float32",
            blocksize=FRAME, callback=self._on_audio,
        ):
            try:
                self._listen_loop()
            except KeyboardInterrupt:
                logger.info("Остановлено.")

    def _listen_loop(self) -> None:
        collecting = False
        silence = 0
        frames: list[np.ndarray] = []
        while True:
            block = self._q.get()
            rms = float(np.sqrt(np.mean(block**2)))
            voiced = rms >= ENERGY_THRESHOLD

            if not collecting:
                if voiced:
                    collecting = True
                    frames = [block]
                    silence = 0
                continue

            frames.append(block)
            silence = 0 if voiced else silence + 1
            if silence >= SILENCE_FRAMES or len(frames) >= MAX_UTTERANCE_FRAMES:
                collecting = False
                self._process(np.concatenate(frames).flatten())

    # -- обработка фразы ------------------------------------------------------

    def _process(self, audio: np.ndarray) -> None:
        path = _write_wav(audio)
        try:
            transcript = self._transcriber.transcribe(path)
        except Exception:  # noqa: BLE001
            logger.exception("transcribe failed")
            return
        finally:
            path.unlink(missing_ok=True)
        if not transcript:
            return
        logger.info("расслышал: %s", transcript)

        # 1. подтверждение ожидающей команды («да»/«нет» без активации)
        if self._pending is not None and self._handle_confirmation(transcript):
            return

        # 2. слово активации / окно продолжения
        command = extract_command(transcript)
        if command is None:
            if time.time() < self._followup_until:
                # в окне продолжения принимаем ТОЛЬКО команды графика —
                # случайную речь в LLM не шлём
                reply = self._operator.handle(transcript)
                if reply.is_command:
                    self._after_command(reply)
            return
        if not command:
            self.say("Да, слушаю.")
            self._followup_until = time.time() + FOLLOWUP_SECONDS
            return

        # 3. зрение: «что видишь на графике?»
        from .vision import wants_vision

        if wants_vision(command):
            self._run_vision()
            return

        # 4. живой анализ рынка
        symbol = wants_analysis(command)
        if symbol is not None:
            self._run_analysis(symbol)
            return

        # 5. команда графика
        reply = self._operator.handle(command)
        if reply.is_command:
            self._after_command(reply)
            return

        # 6. вопрос к базе знаний
        try:
            answer = self._answerer.answer(command)
            self.say(answer.split("📚")[0])
        except Exception as exc:  # noqa: BLE001
            logger.exception("RAG failed")
            self.say(f"Не смог ответить: {exc}")

    def _handle_confirmation(self, transcript: str) -> bool:
        low = transcript.lower()
        if re.search(r"\b(да|давай|подтверждаю|ок)\b", low):
            reply = self._operator.confirm(self._pending)
            self._pending = None
            self.say(reply.text)
            return True
        if re.search(r"\b(нет|отмена|отставить)\b", low):
            self._pending = None
            self.say("Отменено.")
            return True
        return False

    def _after_command(self, reply) -> None:
        if reply.pending is not None:
            self._pending = reply.pending
        self.say(reply.text)
        self._followup_until = time.time() + FOLLOWUP_SECONDS

    def _run_vision(self) -> None:
        self.say("Смотрю на график.")
        try:
            from .vision import build_facts_line, capture_chart, describe_chart

            shot = capture_chart(self._operator.adapter.bridge, self._data_dir / "screenshots")
            description = describe_chart(shot, build_facts_line())
            self.say(description)
        except Exception as exc:  # noqa: BLE001
            logger.exception("vision failed")
            self.say(f"Не получилось посмотреть: {exc}")

    def _run_analysis(self, symbol: str) -> None:
        self.say(f"Секунду, считаю {symbol}.")
        try:
            from services.analysis.engine import AnalysisEngine
            from services.md.client import MT5Client
            from services.md.config import get_settings as md_settings

            if self._engine is None:
                self._engine = AnalysisEngine(
                    self._search, self._llm, log_dir=self._data_dir / "analysis-log"
                )
            with MT5Client(md_settings().terminal_path) as client:
                snapshot = client.snapshot(symbol)
            report = self._engine.analyze(symbol, snapshot)
            bias_ru = {"long": "лонг", "short": "шорт", "neutral": "нейтрально"}
            speech = (
                f"{report.symbol}: {bias_ru.get(report.bias, report.bias)}, "
                f"уверенность {report.confidence}. {report.analysis}"
            )
            if report.invalidation is not None:
                speech += f" Инвалидация {report.invalidation}."
            self.say(speech)
        except Exception as exc:  # noqa: BLE001
            logger.exception("analysis failed")
            self.say(f"Анализ не удался: {exc}")

    # -- озвучка --------------------------------------------------------------

    def say(self, text: str) -> None:
        clean = re.sub(r"[✅⚠️❓📊🟢🔴⚪ℹ️]", "", text).strip()
        logger.info("говорю: %s", clean[:150])
        if self._tts is None:
            return
        self._speaking = True
        try:
            self._tts(clean)
        except Exception:  # noqa: BLE001
            logger.exception("TTS failed")
        finally:
            self._drain_queue()
            self._speaking = False

    def _drain_queue(self) -> None:
        """Сбросить всё, что успело записаться (хвост собственного голоса)."""
        try:
            while True:
                self._q.get_nowait()
        except queue.Empty:
            pass


def _write_wav(audio: np.ndarray) -> Path:
    pcm = np.clip(audio, -1, 1)
    pcm = (pcm * 32767).astype(np.int16)
    fd = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    with wave.open(fd, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(pcm.tobytes())
    fd.close()
    return Path(fd.name)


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
