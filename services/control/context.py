"""Разрешение относительных намерений в конкретные числа через аналитический слой (M4).

«support ниже цены» → цена ближайшего сильного уровня поддержки; «хай дня» → dayHigh и т.д.
Работает поверх снапшота MT5 (services/md) + extract_features (services/analysis)."""

from services.analysis.features import extract_features

from .commands import Command, DrawCommand


class ContextError(RuntimeError):
    pass


def resolve(command: Command, snapshot: dict) -> Command:
    """Возвращает команду с проставленными конкретными ценами. Не-относительные — как есть."""
    if not isinstance(command, DrawCommand) or not command.relative:
        return command

    feats = extract_features(snapshot.get("symbol") or "XAUUSD", snapshot)
    rel = command.relative

    price: float | None = None
    if rel == "support_below":
        price = feats.nearest_support.price if feats.nearest_support else None
    elif rel == "resistance_above":
        price = feats.nearest_resistance.price if feats.nearest_resistance else None
    elif rel == "today_high":
        price = max((c.high for c in snapshot["candles"]["D1"][-1:]), default=None)
    elif rel == "today_low":
        price = min((c.low for c in snapshot["candles"]["D1"][-1:]), default=None)
    elif rel == "prev_day_high":
        price = feats.prev_day_high
    elif rel == "prev_day_low":
        price = feats.prev_day_low

    if price is None:
        raise ContextError(f"Не удалось определить уровень для «{rel}» из текущего графика.")

    return command.model_copy(update={"price": round(price, 2), "relative": None})
