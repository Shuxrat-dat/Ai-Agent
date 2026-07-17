from pathlib import Path

from services.control.brain import AgentBrain, BrainReply
from services.control.operator import OperatorReply


class FakeOperator:
    def __init__(self):
        self.adapter = object()
        self.last = None
        self.confirmed = None

    def handle(self, text):
        self.last = text
        if "нарисуй" in text or "переключи" in text:
            return OperatorReply(is_command=True, text=f"✅ выполнено: {text}")
        if "удали все" in text:
            return OperatorReply(is_command=True, text="❓ удалить все?", pending={"cmd": text})
        return OperatorReply(is_command=False)

    def confirm(self, pending):
        self.confirmed = pending
        return OperatorReply(is_command=True, text="✅ подтверждено")


class FakeAnswerer:
    def answer(self, text, history=None):
        return f"ответ из базы: {text}"


def _brain():
    return AgentBrain(FakeOperator(), FakeAnswerer(), search=None, llm=None, data_dir=Path("."))


def test_chart_command_routes_to_operator():
    r = _brain().handle("нарисуй уровень на 4000")
    assert r.kind == "command" and "выполнено" in r.text


def test_question_routes_to_rag():
    r = _brain().handle("какие у меня правила риск-менеджмента")
    assert r.kind == "answer" and "ответ из базы" in r.text


def test_confirmation_flow():
    b = _brain()
    first = b.handle("удали все рисунки")
    assert first.kind == "confirm" and b.has_pending
    done = b.handle("да")
    assert done.kind == "command" and "подтверждено" in done.text
    assert not b.has_pending


def test_cancel_flow():
    b = _brain()
    b.handle("удали все рисунки")
    r = b.handle("нет")
    assert "Отменено" in r.text and not b.has_pending


def test_new_command_supersedes_pending():
    b = _brain()
    b.handle("удали все рисунки")
    r = b.handle("нарисуй уровень на 4000")
    assert r.kind == "command" and not b.has_pending


def test_empty_input():
    assert _brain().handle("   ").kind == "none"
