"""Аналитический движок (ADR-0003): фичи → LLM-интерпретация → валидаторы → отчёт.

Контракты:
1. Все числа рождаются в экстракторе (features.py) — LLM получает готовый facts-объект.
2. Валидатор чисел: каждое число из ответа LLM сверяется с whitelist фактов;
   несовпадение → одна регенерация → детерминированный шаблон без LLM.
3. Confidence — словами; источники добавляет код из реальной RAG-выдачи;
   каждый анализ пишется в jsonl-журнал (будущий калибровочный/golden-датасет)."""

import json
import logging
import re
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from services.common.llm import LLMError
from services.kb.search import SearchService

from .features import Features, extract_features

logger = logging.getLogger(__name__)

BIAS_VALUES = ("long", "short", "neutral")
CONFIDENCE_VALUES = ("низкая", "средняя", "высокая")

SYSTEM_PROMPT = """Ты — аналитик рынка, работающий строго по методологии Александра Герчика \
(уровни, риск-менеджмент) для трейдера Шухрата (проп-счёт, жёсткие лимиты просадки).

Тебе дают ГОТОВЫЕ вычисленные факты (уровни с силой, структура тренда по таймфреймам, ATR) \
и выдержки из заметок трейдера. Твоя работа — интерпретация, НЕ вычисления.

ЖЁСТКИЕ ПРАВИЛА:
1. Используй ТОЛЬКО числа из блока «Факты». Не вычисляй новые числа, не округляй иначе, \
пиши числа точно как в фактах (точка как разделитель, без пробелов внутри числа).
2. Не называй заметки и источники — их добавит система.
3. Не давай команд «покупай/продавай». Формулируй сценарии: условие → ожидание → инвалидация.
4. Ответ — СТРОГО JSON без пояснений вокруг:
{"bias": "long|short|neutral",
 "confidence": "низкая|средняя|высокая",
 "analysis": "3-6 предложений: что происходит по структуре ТФ и уровням, почему",
 "scenarios": ["сценарий 1", "сценарий 2"],
 "invalidation": <число — цена уровня из фактов, пробой которого ломает основной сценарий>}"""


@dataclass
class AnalysisReport:
    symbol: str
    price: float
    bias: str
    confidence: str
    analysis: str
    scenarios: list[str]
    invalidation: float | None
    sources: list[str]
    generated_by: str  # "llm" | "template"
    model: str
    features: Features


class AnalysisEngine:
    def __init__(self, search: SearchService, llm, log_dir: Path, rag_top_k: int = 5):
        self._search = search
        self._llm = llm
        self._log_dir = log_dir
        self._top_k = rag_top_k

    def analyze(self, symbol: str, snapshot: dict) -> AnalysisReport:
        feats = extract_features(symbol, snapshot)
        facts = _facts_dict(feats)
        whitelist = _collect_numbers(facts)

        hits = self._retrieve(feats)
        sources = _unique_sources(hits)
        context = "\n\n".join(
            f"[{i}] {h['note_path']}\n{h['text'][:900]}" for i, h in enumerate(hits, 1)
        )

        report = None
        raw = ""
        for attempt in range(2):
            try:
                raw = self._llm.complete(self._messages(facts, context, attempt))
            except LLMError as exc:
                logger.warning("LLM недоступен (%s) — шаблонный отчёт", exc)
                break
            parsed = _parse_llm_json(raw)
            if parsed is None:
                logger.warning("Попытка %d: LLM вернул не-JSON", attempt + 1)
                continue
            problems = _validate(parsed, whitelist)
            if problems:
                logger.warning("Попытка %d: валидатор отклонил: %s", attempt + 1, problems)
                continue
            report = AnalysisReport(
                symbol=feats.symbol,
                price=feats.price,
                bias=parsed["bias"],
                confidence=parsed["confidence"],
                analysis=parsed["analysis"].strip(),
                scenarios=[s.strip() for s in parsed.get("scenarios", []) if s.strip()],
                invalidation=parsed.get("invalidation"),
                sources=sources,
                generated_by="llm",
                model=self._llm.name,
                features=feats,
            )
            break

        if report is None:
            report = _template_report(feats, sources, self._llm.name)

        self._log(report, facts, raw)
        return report

    # -- internals -----------------------------------------------------------

    def _messages(self, facts: dict, context: str, attempt: int) -> list[dict]:
        reminder = (
            "\n\nПРЕДЫДУЩИЙ ОТВЕТ ОТКЛОНЁН ВАЛИДАТОРОМ: были числа не из фактов или не-JSON. "
            "Используй только числа из «Факты», верни строго JSON."
            if attempt
            else ""
        )
        user = (
            f"Факты (вычислены детерминированным кодом):\n{json.dumps(facts, ensure_ascii=False, indent=1)}\n\n"
            f"Выдержки из заметок трейдера:\n{context}\n\n"
            f"Дай интерпретацию по правилам.{reminder}"
        )
        return [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user},
        ]

    def _retrieve(self, feats: Features) -> list[dict]:
        near = feats.nearest_support or feats.nearest_resistance
        situation = "отбой от уровня пробой уровня работа с уровнем сценарии"
        if near and abs(feats.price - near.price) < feats.atr_h1:
            situation = "цена у сильного уровня отбой ложный пробой сценарии"
        hits = self._search.query(situation, k=self._top_k)
        hits += self._search.query("правила риск-менеджмента перед сделкой", k=2)
        return hits[: self._top_k + 2]

    def _log(self, report: AnalysisReport, facts: dict, raw: str) -> None:
        try:
            self._log_dir.mkdir(parents=True, exist_ok=True)
            path = self._log_dir / f"{datetime.now():%Y-%m}.jsonl"
            entry = {
                "ts": datetime.now().isoformat(timespec="seconds"),
                "symbol": report.symbol,
                "facts": facts,
                "llm_raw": raw[-4000:],
                "bias": report.bias,
                "confidence": report.confidence,
                "invalidation": report.invalidation,
                "generated_by": report.generated_by,
                "model": report.model,
            }
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError as exc:  # журнал не должен ронять анализ
            logger.warning("Не удалось записать журнал анализа: %s", exc)


def _facts_dict(f: Features) -> dict:
    return {
        "symbol": f.symbol,
        "price": f.price,
        "atr_d1": f.atr_d1,
        "atr_h1": f.atr_h1,
        "trends": {t.timeframe: t.direction for t in f.trends},
        "mtf_score": _mtf_score(f),
        "levels": [
            {
                "price": l.price,
                "zone": l.zone,
                "kind": l.kind,
                "touches": l.touches,
                "strength": l.strength,
                "timeframes": l.timeframes,
            }
            for l in f.levels
        ],
        "nearest_support": f.nearest_support.price if f.nearest_support else None,
        "nearest_resistance": f.nearest_resistance.price if f.nearest_resistance else None,
        "round_levels": f.round_levels,
        "day_open": f.day_open,
        "prev_day_high": f.prev_day_high,
        "prev_day_low": f.prev_day_low,
    }


def _mtf_score(f: Features) -> str:
    """Механический мультитаймфрейм-скор: D1 весит 3, H4 — 2, H1/M15 — 1."""
    weight = {"D1": 3, "H4": 2, "H1": 1, "M15": 1}
    score = sum(
        weight.get(t.timeframe, 1) * (1 if t.direction == "up" else -1 if t.direction == "down" else 0)
        for t in f.trends
    )
    if score >= 3:
        return f"bullish ({score:+d} из ±7)"
    if score <= -3:
        return f"bearish ({score:+d} из ±7)"
    return f"mixed ({score:+d} из ±7)"


def _collect_numbers(obj) -> set[float]:
    out: set[float] = set()
    if isinstance(obj, bool):
        return out
    if isinstance(obj, (int, float)):
        out.add(round(float(obj), 2))
    elif isinstance(obj, dict):
        for v in obj.values():
            out |= _collect_numbers(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            out |= _collect_numbers(v)
    return out


NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)?")


def validate_numbers(text: str, whitelist: set[float], tolerance: float = 0.02) -> list[str]:
    """Каждое число в тексте должно быть из whitelist (с допуском на хвост округления).
    Малые целые (0–100 без дробной части) разрешены: нумерация, счёт касаний."""
    normalized = re.sub(r"(?<=\d)[  ](?=\d)", "", text)
    problems = []
    for token in NUMBER_RE.findall(normalized):
        value = float(token.replace(",", "."))
        if "." not in token and "," not in token and 0 <= value <= 100:
            continue
        if any(abs(value - w) <= max(tolerance, w * 1e-5) for w in whitelist):
            continue
        problems.append(token)
    return problems


def _validate(parsed: dict, whitelist: set[float]) -> list[str]:
    problems = []
    if parsed.get("bias") not in BIAS_VALUES:
        problems.append(f"bias={parsed.get('bias')!r}")
    if parsed.get("confidence") not in CONFIDENCE_VALUES:
        problems.append(f"confidence={parsed.get('confidence')!r}")
    if not str(parsed.get("analysis", "")).strip():
        problems.append("analysis пуст")
    text_blob = " ".join(
        [str(parsed.get("analysis", "")), *map(str, parsed.get("scenarios", []))]
    )
    problems += validate_numbers(text_blob, whitelist)
    inv = parsed.get("invalidation")
    if inv is not None:
        try:
            inv_value = float(inv)
        except (TypeError, ValueError):
            problems.append(f"invalidation={inv!r}")
        else:
            if not any(abs(inv_value - w) <= max(0.02, w * 1e-5) for w in whitelist):
                problems.append(f"invalidation {inv_value} не из фактов")
            else:
                parsed["invalidation"] = inv_value
    return problems


def _parse_llm_json(raw: str) -> dict | None:
    start, end = raw.find("{"), raw.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        parsed = json.loads(raw[start : end + 1])
    except ValueError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _unique_sources(hits: list[dict], cap: int = 4) -> list[str]:
    seen: list[str] = []
    for h in hits:
        if h["note_path"] not in seen:
            seen.append(h["note_path"])
        if len(seen) >= cap:
            break
    return seen


def _template_report(feats: Features, sources: list[str], model: str) -> AnalysisReport:
    """Детерминированный fallback: механическая сводка без LLM (вариант B из ADR-0003)."""
    score_text = _mtf_score(feats)
    bias = "long" if "bullish" in score_text else "short" if "bearish" in score_text else "neutral"
    trends = ", ".join(f"{t.timeframe}:{t.direction}" for t in feats.trends)
    sup = feats.nearest_support.price if feats.nearest_support else None
    res = feats.nearest_resistance.price if feats.nearest_resistance else None
    analysis = (
        f"Механическая сводка (LLM-интерпретация недоступна или отклонена валидатором). "
        f"Структура: {trends}; мультитаймфрейм: {score_text}. Цена {feats.price}, "
        f"ATR(D1) {feats.atr_d1}. Ближайшая поддержка {sup}, сопротивление {res}."
    )
    invalidation = sup if bias == "long" else res if bias == "short" else None
    return AnalysisReport(
        symbol=feats.symbol,
        price=feats.price,
        bias=bias,
        confidence="низкая",
        analysis=analysis,
        scenarios=[],
        invalidation=invalidation,
        sources=sources,
        generated_by="template",
        model=model,
        features=feats,
    )


def format_report(report: AnalysisReport) -> str:
    """Единый текстовый формат для Telegram и CLI."""
    bias_emoji = {"long": "🟢 LONG", "short": "🔴 SHORT", "neutral": "⚪ NEUTRAL"}
    lines = [
        f"📊 {report.symbol} · {report.price}",
        f"{bias_emoji.get(report.bias, report.bias)} · уверенность: {report.confidence}",
        "",
        report.analysis,
    ]
    if report.scenarios:
        lines += ["", "Сценарии:"] + [f"• {s}" for s in report.scenarios]
    if report.invalidation is not None:
        lines += ["", f"Инвалидация: {report.invalidation}"]
    levels = [l for l in report.features.levels]
    if levels:
        lines += ["", "Уровни (сила, касания, ТФ):"]
        for l in levels:
            lines.append(
                f"• {l.price} ±{l.zone} — {l.kind}, {l.strength:.2f}, {l.touches} кас., {'/'.join(l.timeframes)}"
            )
    if report.sources:
        lines += ["", f"📚 Материалы: {', '.join(report.sources)}"]
    lines += ["", "⚠️ Аналитика по вашей методологии, не торговая рекомендация."]
    if report.generated_by == "template":
        lines.append("ℹ️ Ответ собран без LLM (шаблон).")
    return "\n".join(lines)
