"""MT5-адаптер с рисованием и навигацией через MQL5-мост (фаза 2).

Наследует read-only возможности из MT5Adapter и ДОБАВЛЯЕТ те, что реально исполняет
советник: рисование, навигация, скриншот. Составные ICT/SMC-зоны (OB/FVG/ликвидность/
supply/demand) собираются из прямоугольника + подписи здесь, а не выдаются за родной тип."""

from ..adapter import ActionResult, Capability
from .mt5_adapter import MT5Adapter
from .mt5_bridge import BridgeError, MT5Bridge

_ZONE_COLORS = {
    "order_block": "clrSlateGray",
    "fvg": "clrDarkOrange",
    "liquidity": "clrMediumPurple",
    "supply": "clrCrimson",
    "demand": "clrSeaGreen",
}


class MT5DrawingAdapter(MT5Adapter):
    caps = frozenset(
        MT5Adapter.caps
        | {
            Capability.SCREENSHOT,
            Capability.CHART_SYMBOL,
            Capability.CHART_TIMEFRAME,
            Capability.CHART_ZOOM,
            Capability.CHART_SCROLL,
            Capability.DRAW_HLINE,
            Capability.DRAW_VLINE,
            Capability.DRAW_TRENDLINE,
            Capability.DRAW_RAY,
            Capability.DRAW_RECT,
            Capability.DRAW_CHANNEL,
            Capability.DRAW_FIB,
            Capability.DRAW_TEXT,
            Capability.DRAW_ZONE,
            Capability.OBJECT_MOVE,
            Capability.OBJECT_DELETE,
            Capability.OBJECT_STYLE,
            Capability.OBJECT_LIST,
        }
    )

    def __init__(self, terminal_path: str | None = None, bridge: MT5Bridge | None = None):
        super().__init__(terminal_path)
        self._bridge = bridge or MT5Bridge()

    @property
    def bridge(self) -> MT5Bridge:
        return self._bridge

    def _call(self, op: str, params: dict, human: str) -> ActionResult:
        try:
            data = self._bridge.request(op, params)
            return ActionResult(ok=True, message=human, data=data)
        except BridgeError as exc:
            return ActionResult(ok=False, message=str(exc))

    # --- навигация ---
    def change_symbol(self, symbol: str) -> ActionResult:
        return self._call("chart_symbol", {"symbol": symbol}, f"символ → {symbol}")

    def change_timeframe(self, timeframe: str) -> ActionResult:
        return self._call("chart_timeframe", {"timeframe": timeframe}, f"таймфрейм → {timeframe}")

    def screenshot(self) -> ActionResult:
        return self._call("screenshot", {}, "скриншот графика сделан")

    # --- рисование ---
    def draw(self, obj_type: str, params: dict) -> ActionResult:
        if obj_type in _ZONE_COLORS:
            return self._draw_zone(obj_type, params)
        op = {
            "hline": "draw_hline",
            "vline": "draw_vline",
            "trendline": "draw_trendline",
            "ray": "draw_ray",
            "rectangle": "draw_rect",
            "channel": "draw_channel",
            "fib": "draw_fib",
            "text": "draw_text",
        }.get(obj_type)
        if op is None:
            return ActionResult(ok=False, message=f"неизвестный тип объекта: {obj_type}")
        return self._call(op, _clean(params), f"нарисовано: {obj_type}")

    def _draw_zone(self, zone: str, params: dict) -> ActionResult:
        """Зона = прямоугольник (родного типа OB/FVG у MT5 нет — составляем сами)."""
        payload = _clean(params)
        payload["color"] = params.get("color") or _ZONE_COLORS[zone]
        payload["label"] = zone
        return self._call("draw_zone", payload, f"отмечена зона: {zone}")

    def move_object(self, target: str, params: dict) -> ActionResult:
        return self._call("object_move", {"target": target, **_clean(params)}, f"объект перемещён: {target}")

    def style_object(self, action: str, params: dict) -> ActionResult:
        target = params.get("target") or "last"
        if action == "set_color":
            return self._call(
                "object_color", {"target": target, "color": params.get("color")},
                "цвет объекта изменён",
            )
        if action == "extend":
            return self._call("object_extend", {"target": target}, "объект продлён")
        return ActionResult(ok=False, message=f"стиль «{action}» пока не поддержан советником")

    def delete_objects(self, params: dict) -> ActionResult:
        return self._call("object_delete", _clean(params), "объекты удалены")

    def list_objects(self) -> ActionResult:
        return self._call("object_list", {}, "объекты графика")


def _clean(params: dict) -> dict:
    """Убираем служебные/пустые поля перед отправкой советнику."""
    drop = {"kind", "object_type", "relative"}
    return {k: v for k, v in params.items() if v is not None and k not in drop}
