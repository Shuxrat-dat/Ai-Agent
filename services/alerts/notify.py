"""Отправка алертов в Telegram напрямую через Bot API (httpx) —
без aiogram-диспетчера: это отдельный процесс, ему не нужен поллинг."""

import logging
from pathlib import Path

import httpx

logger = logging.getLogger(__name__)


class TelegramNotifier:
    def __init__(self, token: str, chat_id: int):
        self._base = f"https://api.telegram.org/bot{token}"
        self._chat_id = chat_id

    def send_text(self, text: str) -> bool:
        try:
            response = httpx.post(
                f"{self._base}/sendMessage",
                json={"chat_id": self._chat_id, "text": text},
                timeout=20,
            )
            return bool(response.json().get("ok"))
        except Exception as exc:
            logger.warning("sendMessage failed: %s", exc)
            return False

    def send_audio(self, audio_path: Path, title: str = "Алерт") -> bool:
        try:
            with audio_path.open("rb") as f:
                response = httpx.post(
                    f"{self._base}/sendAudio",
                    data={"chat_id": self._chat_id, "title": title},
                    files={"audio": (audio_path.name, f, "audio/mpeg")},
                    timeout=40,
                )
            return bool(response.json().get("ok"))
        except Exception as exc:
            logger.warning("sendAudio failed: %s", exc)
            return False

    def send_photo(self, photo_path: Path, caption: str) -> bool:
        try:
            with photo_path.open("rb") as f:
                response = httpx.post(
                    f"{self._base}/sendPhoto",
                    data={"chat_id": self._chat_id, "caption": caption[:1024]},
                    files={"photo": (photo_path.name, f, "image/png")},
                    timeout=40,
                )
            return bool(response.json().get("ok"))
        except Exception as exc:
            logger.warning("sendPhoto failed: %s", exc)
            return False
