"""Микрофон-слушатель: захват → энергетический VAD → Whisper → callback(текст).

Переиспользуется голосовым оператором и десктоп-окном. Флаг `muted` глушит запись,
пока агент говорит сам (анти-самозахват)."""

import logging
import os
import queue
import tempfile
import threading
import wave
from pathlib import Path

import numpy as np

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16000
FRAME = 1600  # 100 мс
SILENCE_FRAMES = 8  # ~0.8 с тишины = конец фразы
MAX_UTTERANCE_FRAMES = 80  # ~8 с максимум
ENERGY_THRESHOLD = float(os.getenv("JARVIS_ENERGY", "0.010"))


class MicListener:
    def __init__(self, transcriber, on_transcript, energy: float = ENERGY_THRESHOLD):
        self._transcriber = transcriber
        self._on_transcript = on_transcript
        self._energy = energy
        self._q: queue.Queue = queue.Queue()
        self._stop = threading.Event()
        self.muted = False

    def _callback(self, indata, frames, time_info, status):
        if status:
            logger.debug("audio status: %s", status)
        if not self.muted:
            self._q.put(indata.copy())

    def run(self) -> None:
        """Блокирующий цикл до stop(). Запускать в отдельном потоке."""
        import sounddevice as sd

        collecting = False
        silence = 0
        frames: list[np.ndarray] = []
        with sd.InputStream(
            samplerate=SAMPLE_RATE, channels=1, dtype="float32",
            blocksize=FRAME, callback=self._callback,
        ):
            while not self._stop.is_set():
                try:
                    block = self._q.get(timeout=0.2)
                except queue.Empty:
                    continue
                rms = float(np.sqrt(np.mean(block**2)))
                voiced = rms >= self._energy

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
                    self._transcribe(np.concatenate(frames).flatten())

    def _transcribe(self, audio: np.ndarray) -> None:
        path = write_wav(audio)
        try:
            text = self._transcriber.transcribe(path)
        except Exception:  # noqa: BLE001
            logger.exception("transcribe failed")
            return
        finally:
            path.unlink(missing_ok=True)
        if text:
            self._on_transcript(text)

    def drain(self) -> None:
        """Сбросить накопленное (хвост собственного голоса после озвучки)."""
        try:
            while True:
                self._q.get_nowait()
        except queue.Empty:
            pass

    def stop(self) -> None:
        self._stop.set()


def write_wav(audio: np.ndarray) -> Path:
    pcm = (np.clip(audio, -1, 1) * 32767).astype(np.int16)
    fd = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    with wave.open(fd, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(pcm.tobytes())
    fd.close()
    return Path(fd.name)
