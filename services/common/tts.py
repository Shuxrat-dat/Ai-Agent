"""Синтез речи: edge-tts (нейроголоса Microsoft, онлайн, бесплатно).

Осознанный компромисс v1: качество/простота против офлайна — Telegram всё равно
требует сети. Локальная замена (Piper/Silero) — за интерфейсом synthesize()."""

import asyncio
import logging
from pathlib import Path

import edge_tts

logger = logging.getLogger(__name__)

DEFAULT_VOICE = "ru-RU-DmitryNeural"


async def synthesize_async(text: str, out_path: Path, voice: str = DEFAULT_VOICE) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    await edge_tts.Communicate(text, voice).save(str(out_path))
    return out_path


def synthesize(text: str, out_path: Path, voice: str = DEFAULT_VOICE) -> Path:
    """Синхронная обёртка для не-async процессов (алерты)."""
    return asyncio.run(synthesize_async(text, out_path, voice))
