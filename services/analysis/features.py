"""Детерминированный экстрактор фич по правилам Герчика из vault.

Всё, что здесь считается, — проверяемая механика без LLM:
- свинг-экстремумы (фрактальные max/min);
- уровни-зоны: кластеризация экстремумов, сила = касания + резкость реакции
  + подтверждение старшим ТФ («Признаки сильного уровня», Уровни/Горизонтальный уровень.md);
- зеркальные уровни (пробит и протестирован с другой стороны);
- структура тренда по ТФ (HH/HL vs LH/LL);
- ATR, круглые числа, положение цены относительно ближайших уровней.

Правило очевидности («если уровень приходится искать — его нет») реализовано
жёстким отбором top-N уровней по силе."""

from dataclasses import dataclass, field
from datetime import datetime

from services.md.client import Candle

ROUND_STEP_BY_PRICE = ((10_000, 100.0), (1_000, 50.0), (100, 10.0), (10, 1.0), (0, 0.1))


@dataclass
class SwingPoint:
    time: datetime
    price: float
    kind: str  # "high" | "low"


@dataclass
class Level:
    price: float  # центр зоны
    zone: float  # полуширина зоны
    touches: int
    kind: str  # "support" | "resistance" | "mirror"
    strength: float  # 0..1
    timeframes: list[str] = field(default_factory=list)
    last_touch: datetime | None = None

    def contains(self, price: float) -> bool:
        return abs(price - self.price) <= self.zone


@dataclass
class TrendState:
    timeframe: str
    direction: str  # "up" | "down" | "range"
    last_swing_high: float | None
    last_swing_low: float | None


@dataclass
class Features:
    symbol: str
    price: float
    atr_d1: float
    atr_h1: float
    trends: list[TrendState]
    levels: list[Level]
    nearest_support: Level | None
    nearest_resistance: Level | None
    round_levels: list[float]
    day_open: float | None
    prev_day_high: float | None
    prev_day_low: float | None


def find_swings(candles: list[Candle], wing: int = 2) -> list[SwingPoint]:
    """Фрактальные экстремумы: бар выше/ниже `wing` соседей с каждой стороны."""
    swings: list[SwingPoint] = []
    for i in range(wing, len(candles) - wing):
        window = candles[i - wing : i + wing + 1]
        c = candles[i]
        if c.high == max(w.high for w in window):
            swings.append(SwingPoint(time=c.time, price=c.high, kind="high"))
        if c.low == min(w.low for w in window):
            swings.append(SwingPoint(time=c.time, price=c.low, kind="low"))
    return swings


def atr(candles: list[Candle], period: int = 14) -> float:
    if len(candles) < 2:
        return 0.0
    trs: list[float] = []
    for prev, cur in zip(candles, candles[1:]):
        trs.append(
            max(cur.high - cur.low, abs(cur.high - prev.close), abs(cur.low - prev.close))
        )
    tail = trs[-period:]
    return sum(tail) / len(tail)


def trend_state(candles: list[Candle], timeframe: str, wing: int = 2) -> TrendState:
    """HH/HL → up, LH/LL → down, иначе range (по двум последним свингам каждого типа)."""
    swings = find_swings(candles, wing)
    highs = [s.price for s in swings if s.kind == "high"]
    lows = [s.price for s in swings if s.kind == "low"]
    direction = "range"
    if len(highs) >= 2 and len(lows) >= 2:
        hh, hl = highs[-1] > highs[-2], lows[-1] > lows[-2]
        lh, ll = highs[-1] < highs[-2], lows[-1] < lows[-2]
        if hh and hl:
            direction = "up"
        elif lh and ll:
            direction = "down"
    return TrendState(
        timeframe=timeframe,
        direction=direction,
        last_swing_high=highs[-1] if highs else None,
        last_swing_low=lows[-1] if lows else None,
    )


def cluster_levels(
    swings_by_tf: dict[str, list[SwingPoint]],
    zone_width: float,
    current_price: float,
    max_levels: int = 8,
) -> list[Level]:
    """Кластеризация свингов всех ТФ в уровни-зоны с оценкой силы.

    Сила = касания (лог-насыщение) + число ТФ, где уровень виден + свежесть.
    Старший ТФ весит больше (правило «старший таймфрейм» из vault)."""
    import math

    tf_weight = {"D1": 3.0, "H4": 2.0, "H1": 1.2, "M15": 1.0}
    points: list[tuple[SwingPoint, str]] = [
        (s, tf) for tf, swings in swings_by_tf.items() for s in swings
    ]
    points.sort(key=lambda p: p[0].price)

    # Кластер растёт, пока точка близка к ЦЕНТРУ кластера (не к последней точке) —
    # иначе консолидация цепным слиянием склеивается в один мега-«уровень».
    clusters: list[list[tuple[SwingPoint, str]]] = []
    center_sum = 0.0
    for point in points:
        if clusters and abs(point[0].price - center_sum / len(clusters[-1])) <= zone_width:
            clusters[-1].append(point)
            center_sum += point[0].price
        else:
            clusters.append([point])
            center_sum = point[0].price

    levels: list[Level] = []
    for cluster in clusters:
        touches = len(cluster)
        if touches < 2:  # одно касание — не уровень («только одно касание» = слабый)
            continue
        prices = [p[0].price for p in cluster]
        center = sum(prices) / len(prices)
        tfs = sorted({tf for _, tf in cluster}, key=lambda t: -tf_weight.get(t, 1.0))
        # Сила: разнообразие ТФ (старший весит больше) × лог-насыщение по касаниям —
        # 5-е касание добавляет меньше, чем 2-е; мега-кластеры не доминируют.
        tf_diversity = sum(tf_weight.get(tf, 1.0) for tf in set(tf for _, tf in cluster))
        weight = tf_diversity * (1.0 + math.log1p(touches))
        kinds = {p[0].kind for p in cluster}
        if "high" in kinds and "low" in kinds and touches >= 3:
            kind = "mirror"  # экстремумы с обеих сторон = уровень менял роль
        elif center < current_price:
            kind = "support"
        else:
            kind = "resistance"
        levels.append(
            Level(
                price=round(center, 2),
                zone=round(zone_width, 2),
                touches=touches,
                kind=kind,
                strength=weight,
                timeframes=tfs,
                last_touch=max(p[0].time for p in cluster),
            )
        )

    levels.sort(key=lambda l: -l.strength)
    kept = levels[:max_levels]  # правило очевидности: только явные уровни
    peak = kept[0].strength if kept else 1.0
    for level in kept:
        level.strength = round(level.strength / peak, 2)
    kept.sort(key=lambda l: l.price)
    return kept


def round_levels_near(price: float, atr_value: float) -> list[float]:
    step = next(s for bound, s in ROUND_STEP_BY_PRICE if price >= bound)
    base = round(price / step) * step
    candidates = [base + k * step for k in (-2, -1, 0, 1, 2)]
    reach = max(atr_value * 3, step)
    return [round(c, 2) for c in candidates if abs(c - price) <= reach]


def extract_features(symbol: str, snapshot: dict) -> Features:
    """snapshot — пакет services/md: {"tick": Tick, "candles": {tf: [Candle]}}."""
    candles: dict[str, list[Candle]] = snapshot["candles"]
    price = snapshot["tick"].bid
    d1, h1 = candles.get("D1", []), candles.get("H1", [])
    atr_d1 = atr(d1)
    atr_h1 = atr(h1)

    swings_by_tf = {tf: find_swings(rows) for tf, rows in candles.items()}
    # ширина зоны уровня: доля дневного ATR («уровень — это область»)
    zone = max(atr_d1 * 0.15, price * 0.0003)
    levels = cluster_levels(swings_by_tf, zone, price)

    supports = [l for l in levels if l.price < price]
    resistances = [l for l in levels if l.price > price]

    trends = [trend_state(rows, tf) for tf, rows in sorted(candles.items())]

    prev_day = d1[-2] if len(d1) >= 2 else None
    return Features(
        symbol=symbol,
        price=price,
        atr_d1=round(atr_d1, 2),
        atr_h1=round(atr_h1, 2),
        trends=trends,
        levels=levels,
        nearest_support=max(supports, key=lambda l: l.price) if supports else None,
        nearest_resistance=min(resistances, key=lambda l: l.price) if resistances else None,
        round_levels=round_levels_near(price, atr_d1),
        day_open=d1[-1].open if d1 else None,
        prev_day_high=prev_day.high if prev_day else None,
        prev_day_low=prev_day.low if prev_day else None,
    )
