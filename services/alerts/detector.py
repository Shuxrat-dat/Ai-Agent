"""Детектор событий у сильных уровней. Чистые функции — легко тестировать.

События (методология уровней Герчика):
- approach: цена приближается к зоне уровня (< доля ATR(H1) до края), находясь вне её;
- touch:    цена вошла в зону уровня;
- breakout: цена пересекла всю зону с прошлой проверки (закрепление не проверяем —
            v1 сигналит сам факт, интерпретация за трейдером/движком)."""

from dataclasses import dataclass

from services.analysis.features import Features, Level


@dataclass
class AlertEvent:
    symbol: str
    kind: str  # "approach" | "touch" | "breakout"
    level: Level
    price: float
    direction: str  # "снизу" | "сверху" (откуда цена)

    @property
    def key(self) -> str:
        return f"{self.symbol}:{self.level.price}:{self.kind}"

    def message(self) -> str:
        kind_text = {
            "approach": "цена подходит к уровню",
            "touch": "цена вошла в зону уровня",
            "breakout": "цена пробила зону уровня",
        }[self.kind]
        kind_name = {"support": "поддержка", "resistance": "сопротивление", "mirror": "зеркальный"}
        lvl = self.level
        return (
            f"⚠️ {self.symbol} {self.price:g} — {kind_text} {lvl.price:g} "
            f"({kind_name.get(lvl.kind, lvl.kind)}, сила {lvl.strength:.2f}, "
            f"{lvl.touches} кас., {'/'.join(lvl.timeframes)}), подход {self.direction}."
        )


def market_stale(prev_tick_iso: str | None, current_tick_iso: str) -> bool:
    """Рынок стоит, если тик не обновился с прошлого цикла (не зависит от таймзоны брокера)."""
    return prev_tick_iso is not None and prev_tick_iso == current_tick_iso


def detect_events(
    feats: Features,
    prev_price: float | None,
    approach_atr_fraction: float = 0.5,
    min_strength: float = 0.3,
) -> list[AlertEvent]:
    events: list[AlertEvent] = []
    price = feats.price
    reach = feats.atr_h1 * approach_atr_fraction

    for level in feats.levels:
        if level.strength < min_strength:
            continue
        low, high = level.price - level.zone, level.price + level.zone
        direction = "снизу" if price < level.price else "сверху"

        inside = low <= price <= high
        was_inside = prev_price is not None and low <= prev_price <= high

        if prev_price is not None:
            crossed_up = prev_price < low and price > high
            crossed_down = prev_price > high and price < low
            if crossed_up or crossed_down:
                events.append(
                    AlertEvent(feats.symbol, "breakout", level, price,
                               "снизу" if crossed_up else "сверху")
                )
                continue

        if inside and not was_inside:
            events.append(AlertEvent(feats.symbol, "touch", level, price, direction))
            continue

        if not inside:
            distance = (low - price) if price < low else (price - high)
            approached = prev_price is None or abs(prev_price - level.price) > abs(price - level.price)
            if 0 < distance <= reach and approached:
                events.append(AlertEvent(feats.symbol, "approach", level, price, direction))

    return events
