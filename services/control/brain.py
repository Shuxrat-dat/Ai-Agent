"""Единый «мозг» агента: текст → маршрутизация → ответ.

Общая логика для всех интерфейсов (голосовой оператор, десктоп-окно, при желании
бот): зрение / живой анализ / команда графика / вопрос к базе знаний / подтверждение.
Вынесен отдельно, чтобы интерфейсы не дублировали маршрутизацию."""

import logging
import re
from dataclasses import dataclass
from pathlib import Path

from .intent import SYMBOL_ALIASES

logger = logging.getLogger(__name__)

_ANALYSIS_RE = re.compile(r"проанализ|сделай анализ|что по рынку|что происходит|обстановк")
_YES_RE = re.compile(r"\b(да|давай|подтверждаю|ок|окей|yes)\b", re.IGNORECASE)
_NO_RE = re.compile(r"\b(нет|отмена|отставить|no)\b", re.IGNORECASE)


@dataclass
class BrainReply:
    text: str
    kind: str  # command | confirm | analysis | vision | answer | none
    pending: object | None = None
    image_path: str | None = None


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


class AgentBrain:
    def __init__(self, operator, answerer, search, llm, data_dir: Path):
        self.operator = operator
        self.answerer = answerer
        self.search = search
        self.llm = llm
        self.data_dir = Path(data_dir)
        self._engine = None
        self._pending = None

    @property
    def has_pending(self) -> bool:
        return self._pending is not None

    def handle(self, text: str) -> BrainReply:
        text = (text or "").strip()
        if not text:
            return BrainReply(text="", kind="none")

        # 0. подтверждение ожидающей команды
        if self._pending is not None:
            if _YES_RE.search(text):
                reply = self.operator.confirm(self._pending)
                self._pending = None
                return BrainReply(text=reply.text, kind="command")
            if _NO_RE.search(text):
                self._pending = None
                return BrainReply(text="Отменено.", kind="command")
            self._pending = None  # иная фраза отменяет ожидание и трактуется как новая

        # 1. зрение
        from .vision import wants_vision

        if wants_vision(text):
            return self._vision()

        # 2. живой анализ рынка
        symbol = wants_analysis(text)
        if symbol is not None:
            return self._analysis(symbol)

        # 3. команда графика
        reply = self.operator.handle(text)
        if reply.is_command:
            if reply.pending is not None:
                self._pending = reply.pending
                return BrainReply(text=reply.text, kind="confirm", pending=reply.pending)
            return BrainReply(text=reply.text, kind="command")

        # 4. вопрос к базе знаний
        try:
            answer = self.answerer.answer(text)
            return BrainReply(text=answer, kind="answer")
        except Exception as exc:  # noqa: BLE001
            logger.exception("RAG failed")
            return BrainReply(text=f"Не смог ответить: {exc}", kind="answer")

    # -- тяжёлые операции ----------------------------------------------------

    def _analysis(self, symbol: str) -> BrainReply:
        try:
            from services.analysis.engine import AnalysisEngine
            from services.md.client import MT5Client
            from services.md.config import get_settings as md_settings

            if self._engine is None:
                self._engine = AnalysisEngine(
                    self.search, self.llm, log_dir=self.data_dir / "analysis-log"
                )
            with MT5Client(md_settings().terminal_path) as client:
                snapshot = client.snapshot(symbol)
            report = self._engine.analyze(symbol, snapshot)
            bias_ru = {"long": "лонг", "short": "шорт", "neutral": "нейтрально"}
            text = (
                f"{report.symbol}: {bias_ru.get(report.bias, report.bias)}, "
                f"уверенность {report.confidence}. {report.analysis}"
            )
            if report.invalidation is not None:
                text += f" Инвалидация {report.invalidation}."
            return BrainReply(text=text, kind="analysis")
        except Exception as exc:  # noqa: BLE001
            logger.exception("analysis failed")
            return BrainReply(text=f"Анализ не удался: {exc}", kind="analysis")

    def _vision(self) -> BrainReply:
        try:
            from .vision import build_facts_line, capture_chart, describe_chart

            shot = capture_chart(self.operator.adapter.bridge, self.data_dir / "screenshots")
            description = describe_chart(shot, build_facts_line())
            return BrainReply(text=description, kind="vision", image_path=str(shot))
        except Exception as exc:  # noqa: BLE001
            logger.exception("vision failed")
            return BrainReply(text=f"Не получилось посмотреть: {exc}", kind="vision")


def build_brain() -> AgentBrain:
    """Собрать мозг из готовых сервисов (общая проводка для окна и голоса)."""
    from services.common.llm import build_llm
    from services.kb.factory import build_search_service
    from services.tg_bot.rag import RagAnswerer

    from .adapters.mt5_drawing_adapter import MT5DrawingAdapter
    from .operator import ControlOperator
    from .safety import ControlPolicy

    kb_settings, _, search = build_search_service()
    llm = build_llm()
    answerer = RagAnswerer(search, llm, top_k=5)
    operator = ControlOperator(
        MT5DrawingAdapter(), ControlPolicy(), log_dir=kb_settings.data_dir / "control-log"
    )
    return AgentBrain(operator, answerer, search, llm, kb_settings.data_dir)
