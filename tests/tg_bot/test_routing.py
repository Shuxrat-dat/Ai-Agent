"""Проверка приоритета маршрутизации свободного текста в боте:
команда графика → зрение → анализ → вопрос к базе знаний."""

import asyncio

from services.control.operator import OperatorReply
from services.tg_bot.bot import BotApp
from services.tg_bot.config import Settings


class FakeOperator:
    def __init__(self):
        self.calls = []
        self.adapter = object()

    def handle(self, text):
        self.calls.append(text)
        if "нарисуй" in text:
            return OperatorReply(is_command=True, text="✅ нарисовано")
        return OperatorReply(is_command=False)


class FakeAnswerer:
    def __init__(self):
        self.calls = []

    def answer(self, text, history=None):
        self.calls.append(text)
        return f"ответ: {text}"


class FakeBotObj:
    async def send_chat_action(self, *a, **k):
        pass


class FakeMessage:
    def __init__(self, text):
        self.text = text
        self.chat = type("C", (), {"id": 1})()
        self.from_user = type("U", (), {"id": 7963312893})()
        self.bot = FakeBotObj()
        self.answers = []

    async def answer(self, text, **k):
        self.answers.append(text)

    async def answer_photo(self, *a, **k):
        self.answers.append("[photo]")


def _app(analyzer=None, operator=None, answerer=None):
    return BotApp(
        Settings(tg_bot_token="x", tg_allowed_user_ids="7963312893"),
        answerer or FakeAnswerer(),
        store=object(),
        analyzer=analyzer,
        operator=operator,
    )


def _drive(app, text, see_spy, analyze_spy):
    app._do_see = see_spy
    app._do_analyze = analyze_spy
    msg = FakeMessage(text)
    asyncio.run(app._respond(msg, text, reply_voice=False))
    return msg


def test_chart_command_goes_to_operator():
    op = FakeOperator()
    ans = FakeAnswerer()
    app = _app(operator=op, answerer=ans)
    called = {"see": False, "analyze": False}

    async def see(m):
        called["see"] = True

    async def analyze(m, s):
        called["analyze"] = True

    _drive(app, "нарисуй уровень на 4000", see, analyze)
    assert "нарисуй уровень на 4000" in op.calls
    assert not called["see"] and not called["analyze"] and not ans.calls


def test_vision_free_text_calls_see():
    op = FakeOperator()
    ans = FakeAnswerer()
    app = _app(operator=op, answerer=ans)
    called = {"see": False}

    async def see(m):
        called["see"] = True

    async def analyze(m, s):
        pass

    _drive(app, "что видишь на графике", see, analyze)
    assert called["see"] and not ans.calls


def test_analysis_free_text_calls_analyze():
    op = FakeOperator()
    ans = FakeAnswerer()
    app = _app(operator=op, analyzer=lambda s: ("t", None), answerer=ans)
    got = {"symbol": None}

    async def see(m):
        pass

    async def analyze(m, s):
        got["symbol"] = s

    _drive(app, "проанализируй золото", see, analyze)
    assert got["symbol"] == "XAUUSD" and not ans.calls


def test_plain_question_goes_to_rag():
    op = FakeOperator()
    ans = FakeAnswerer()
    app = _app(operator=op, answerer=ans)

    async def see(m):
        raise AssertionError("не должно вызываться")

    async def analyze(m, s):
        raise AssertionError("не должно вызываться")

    _drive(app, "какие у меня правила риск-менеджмента", see, analyze)
    assert ans.calls == ["какие у меня правила риск-менеджмента"]
