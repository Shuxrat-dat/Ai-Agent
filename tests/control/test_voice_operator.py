"""Тесты маршрутизации голосового оператора с внедрённым фейковым мозгом —
без микрофона и TTS (проверяем логику активации/окна продолжения/подтверждения)."""

from services.control.brain import BrainReply
from services.control.voice_operator import VoiceAssistant


class FakeBrain:
    def __init__(self):
        self.calls: list[str] = []
        self._pending = False

    @property
    def has_pending(self) -> bool:
        return self._pending

    def set_pending(self, val: bool) -> None:
        self._pending = val

    def handle(self, text: str) -> BrainReply:
        self.calls.append(text)
        return BrainReply(text=f"ok {text}", kind="command")


def _va(brain):
    va = VoiceAssistant.__new__(VoiceAssistant)  # без __init__ (не грузим Whisper/мозг)
    va._brain = brain
    va._tts = None
    va._listener = None
    va._followup_until = 0.0
    return va


def test_wake_word_triggers_command():
    brain = FakeBrain()
    _va(brain)._on_transcript("Джарвис, нарисуй уровень на 4000")
    assert brain.calls == ["нарисуй уровень на 4000"]


def test_no_wake_no_followup_is_ignored():
    brain = FakeBrain()
    _va(brain)._on_transcript("просто разговор про погоду")
    assert brain.calls == []


def test_followup_accepts_chart_command_without_wake():
    brain = FakeBrain()
    va = _va(brain)
    import time

    va._followup_until = time.time() + 10
    va._on_transcript("удали все линии")  # это команда графика
    assert brain.calls == ["удали все линии"]


def test_followup_ignores_random_speech():
    brain = FakeBrain()
    va = _va(brain)
    import time

    va._followup_until = time.time() + 10
    va._on_transcript("а помнишь мы вчера гуляли")  # не команда — в LLM не уходит
    assert brain.calls == []


def test_pending_confirmation_without_wake():
    brain = FakeBrain()
    brain.set_pending(True)
    va = _va(brain)
    va._on_transcript("да")
    assert brain.calls == ["да"]


def test_bare_wake_asks_and_opens_followup():
    brain = FakeBrain()
    va = _va(brain)
    va._on_transcript("Джарвис")
    assert brain.calls == []  # без команды в мозг не идём
    assert va._followup_until > 0
