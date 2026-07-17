"""Зрение (фаза 3, ADR-0004): скриншот графика из терминала + локальная vision-модель.

Принцип из вердикта совета: точные числа — из MT5 API (facts), скриншот — только
качественное описание (структура, паттерны, ручная разметка трейдера). Модель прямо
проинструктирована не выдумывать цифры; итоговый текст склеивается из описания и фактов."""

import logging
import re
import shutil
from pathlib import Path

import ollama

logger = logging.getLogger(__name__)

VISION_MODEL = "qwen2.5vl:7b"

VISION_TRIGGER_RE = re.compile(
    r"что видишь|посмотри на график|опиши график|что на графике|глянь на график|что на экране"
)

_PROMPT = """Ты смотришь на скриншот графика из MetaTrader 5 трейдера, работающего по
методологии Александра Герчика (уровни, зоны). Опиши КАЧЕСТВЕННО, по-русски, кратко (4-6 предложений):
1. Общая структура движения (тренд/боковик, характер свечей).
2. Какие объекты разметки видны (линии, зоны, прямоугольники) и как цена ведёт себя рядом.
3. Заметные паттерны у правого края (сжатие, импульс, длинные тени).
ЖЁСТКОЕ ПРАВИЛО: не называй точных цен и чисел — точные значения добавит система.
Не давай торговых рекомендаций."""


def wants_vision(command: str) -> bool:
    return bool(VISION_TRIGGER_RE.search(command.lower()))


def capture_chart(bridge, out_dir: Path) -> Path:
    """Скриншот через советник. EA пишет в локальную папку Files терминала —
    забираем оттуда и кладём к себе."""
    import MetaTrader5 as mt5

    bridge.request("screenshot", {})
    if not mt5.initialize():
        raise RuntimeError(f"MT5 недоступен: {mt5.last_error()}")
    info = mt5.terminal_info()
    mt5.shutdown()
    src = Path(info.data_path) / "MQL5" / "Files" / "platform_bridge_shot.png"
    if not src.exists():
        raise RuntimeError(
            f"Скриншот не найден: {src}. Проверьте, что советник PlatformBridge запущен."
        )
    out_dir.mkdir(parents=True, exist_ok=True)
    dst = out_dir / "terminal-chart.png"
    shutil.copy2(src, dst)
    return dst


def describe_chart(image_path: Path, facts_line: str = "", host: str = "http://127.0.0.1:11434") -> str:
    """Качественное описание скриншота локальной vision-моделью + строка фактов от кода."""
    client = ollama.Client(host=host)
    response = client.chat(
        model=VISION_MODEL,
        messages=[{"role": "user", "content": _PROMPT, "images": [str(image_path)]}],
    )
    description = (response.message.content or "").strip()
    description = re.sub(r"<think>.*?</think>\s*", "", description, flags=re.DOTALL).strip()
    # qwen-vl иногда подмешивает китайские иероглифы в русский текст — вычищаем
    description = re.sub(r"[一-鿿　-〿]+", "", description)
    description = re.sub(r"\s*/\s*\)", ")", re.sub(r"\(\s*/\s*", "(", description))
    if facts_line:
        description += f"\n\nТочные данные: {facts_line}"
    return description


def build_facts_line(symbol: str = "XAUUSD") -> str:
    """Точные числа из MT5 API — единственный источник цифр (ADR-0003/0004)."""
    from services.analysis.features import extract_features
    from services.md.client import MT5Client, MT5Error
    from services.md.config import get_settings as md_settings

    try:
        with MT5Client(md_settings().terminal_path) as client:
            snap = client.snapshot(symbol)
    except MT5Error as exc:
        return f"(данные MT5 недоступны: {exc})"
    feats = extract_features(symbol, snap)
    support = feats.nearest_support.price if feats.nearest_support else "—"
    resistance = feats.nearest_resistance.price if feats.nearest_resistance else "—"
    trends = ", ".join(f"{t.timeframe} {t.direction}" for t in feats.trends)
    return (
        f"{feats.symbol} цена {feats.price}; тренды: {trends}; "
        f"поддержка {support}, сопротивление {resistance}; ATR(D1) {feats.atr_d1}."
    )
