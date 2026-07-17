"""Распознавание слова активации в расшифровке фразы («Джарвис …»).

Чистая функция — тестируется без микрофона. Whisper по-русски отдаёт «джарвис»,
«джарвес», «джавис», иногда «jarvis» — принимаем варианты и отрезаем префикс,
оставляя саму команду."""

import re

WAKE_VARIANTS = (
    "джарвис", "джарвес", "джарвиз", "джавис", "джарис", "жарвис",
    "jarvis", "джервис", "дарвис",
)
_WAKE_RE = re.compile(
    r"^\s*(?:эй[,\s]+|окей[,\s]+|hey[,\s]+|ok[,\s]+)?(" + "|".join(WAKE_VARIANTS) + r")\b[\s,.!]*",
    re.IGNORECASE,
)


def extract_command(transcript: str) -> str | None:
    """Если фраза начинается со слова активации — вернуть остаток (команду),
    иначе None. Пустой остаток («просто Джарвис») → '' (обращение без команды)."""
    m = _WAKE_RE.match(transcript.strip())
    if not m:
        return None
    return transcript.strip()[m.end():].strip()


def has_wake_word(transcript: str) -> bool:
    return extract_command(transcript) is not None
