"""Распознавание речи: faster-whisper локально. GPU (CUDA) → CPU int8 fallback.

Модель грузится лениво при первом вызове и живёт в процессе (одна на бота)."""

import logging
import threading
from pathlib import Path

logger = logging.getLogger(__name__)


class Transcriber:
    def __init__(self, model_size: str = "small", language: str = "ru"):
        self._model_size = model_size
        self._language = language
        self._model = None
        self._lock = threading.Lock()

    def _load(self):
        import numpy as np
        from faster_whisper import WhisperModel

        for device, compute in (("cuda", "float16"), ("cpu", "int8")):
            try:
                model = WhisperModel(self._model_size, device=device, compute_type=compute)
                # Прогрев: CUDA-проблемы (нет cublas/cudnn DLL) всплывают только на
                # инференсе — секунда тишины проверяет весь путь до fallback'а.
                list(model.transcribe(np.zeros(16000, dtype=np.float32), language=self._language)[0])
                logger.info("Whisper %s загружен на %s (%s)", self._model_size, device, compute)
                return model
            except Exception as exc:
                logger.warning("Whisper на %s не поднялся (%s) — пробую дальше", device, exc)
        raise RuntimeError("Не удалось загрузить модель распознавания речи")

    def transcribe(self, audio_path: Path) -> str:
        """Блокирующий вызов — из бота запускать через asyncio.to_thread."""
        with self._lock:  # одна транскрипция за раз: модель не потокобезопасна
            if self._model is None:
                self._model = self._load()
            segments, _info = self._model.transcribe(
                str(audio_path), language=self._language, vad_filter=True
            )
            return " ".join(segment.text.strip() for segment in segments).strip()
