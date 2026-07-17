"""«Джарвис» — всегда-включённый голосовой оператор на ПК.

Слушает микрофон, детектит речь энергетическим VAD, расшифровывает фразу локальным
Whisper, и если она начинается со слова активации («Джарвис …») — выполняет команду
графика (ControlOperator) или отвечает из базы знаний (RAG), проговаривая ответ вслух.

Запуск: uv run python -m services.control.voice_operator
Микрофон/динамики я проверить в песочнице не могу — тестируется на машине пользователя."""

import logging
import queue
import tempfile
import wave
from pathlib import Path

import numpy as np

from services.common.stt import Transcriber
from services.kb.factory import build_search_service
from services.tg_bot.config import get_settings as tg_settings
from services.tg_bot.rag import RagAnswerer

from .adapters.mt5_drawing_adapter import MT5DrawingAdapter
from .operator import ControlOperator
from .safety import ControlPolicy
from .wake import extract_command

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16000
FRAME = 1600  # 100 мс
SILENCE_FRAMES = 8  # ~0.8 с тишины = конец фразы
MAX_UTTERANCE_FRAMES = 80  # ~8 с максимум
ENERGY_THRESHOLD = 0.010  # порог голоса (RMS); подстраивается под микрофон


class VoiceAssistant:
    def __init__(self):
        self._q: queue.Queue = queue.Queue()
        self._transcriber = Transcriber("small")
        kb_settings, _, search = build_search_service()
        self._answerer = RagAnswerer(
            search, _quiet_llm(), top_k=5
        )
        self._operator = ControlOperator(
            MT5DrawingAdapter(),
            ControlPolicy(),
            log_dir=kb_settings.data_dir / "control-log",
        )
        self._pending = None
        self._tts = _make_tts()

    # -- аудио --------------------------------------------------------------

    def _on_audio(self, indata, frames, time_info, status):
        if status:
            logger.debug("audio status: %s", status)
        self._q.put(indata.copy())

    def run(self) -> None:
        import sounddevice as sd

        self.say("Джарвис на связи. Скажите: Джарвис, и команду.")
        logger.info("Слушаю микрофон. Слово активации: «Джарвис». Ctrl+C — выход.")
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
            done = silence >= SILENCE_FRAMES or len(frames) >= MAX_UTTERANCE_FRAMES
            if done:
                collecting = False
                self._process(np.concatenate(frames).flatten())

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

        # подтверждение ожидающей команды
        if self._pending is not None:
            low = transcript.lower()
            if any(w in low for w in ("да", "давай", "подтверждаю", "ок")):
                reply = self._operator.confirm(self._pending)
                self._pending = None
                self.say(reply.text)
                return
            if any(w in low for w in ("нет", "отмена", "отставить")):
                self._pending = None
                self.say("Отменено.")
                return

        command = extract_command(transcript)
        if command is None:
            return  # без слова активации — игнорируем (это не к нам)
        if not command:
            self.say("Да, слушаю.")
            return

        reply = self._operator.handle(command)
        if reply.is_command:
            if reply.pending is not None:
                self._pending = reply.pending
            self.say(reply.text)
            return

        # не команда графика — вопрос к базе знаний
        try:
            answer = self._answerer.answer(command)
            self.say(answer.split("📚")[0])
        except Exception as exc:  # noqa: BLE001
            logger.exception("RAG failed")
            self.say(f"Не смог ответить: {exc}")

    def say(self, text: str) -> None:
        clean = text.replace("✅", "").replace("⚠️", "").replace("❓", "").replace("📊", "").strip()
        logger.info("говорю: %s", clean[:120])
        if self._tts is not None:
            try:
                self._tts(clean)
            except Exception:  # noqa: BLE001
                logger.exception("TTS failed")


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
    """Локальная озвучка через SAPI5 (pyttsx3) — без сети и без временных файлов."""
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


def _quiet_llm():
    from services.common.llm import build_llm

    return build_llm()


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    # проверим наличие ключей бота не требуется — голос локальный; но нужен доступ к базе
    _ = tg_settings()
    VoiceAssistant().run()


if __name__ == "__main__":
    main()
