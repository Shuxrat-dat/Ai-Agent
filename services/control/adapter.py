"""Единый интерфейс адаптера платформы + реестр возможностей.

Ключевая идея (требование честности из ADR-0004): движок НИКОГДА не предполагает, что
платформа что-то умеет. Каждый адаптер декларирует `caps` — множество реально поддержанных
возможностей. Роутер проверяет capability ДО вызова и на неподдержку отдаёт честный отказ,
а не имитацию действия."""

from dataclasses import dataclass, field
from enum import Enum


class Capability(str, Enum):
    # чтение
    ACCOUNT_STATE = "account_state"
    POSITIONS = "positions"
    CHART_STATE = "chart_state"
    SCREENSHOT = "screenshot"
    # навигация графика
    CHART_SYMBOL = "chart_symbol"
    CHART_TIMEFRAME = "chart_timeframe"
    CHART_ZOOM = "chart_zoom"
    CHART_SCROLL = "chart_scroll"
    # рисование
    DRAW_HLINE = "draw_hline"
    DRAW_VLINE = "draw_vline"
    DRAW_TRENDLINE = "draw_trendline"
    DRAW_RAY = "draw_ray"
    DRAW_RECT = "draw_rect"
    DRAW_CHANNEL = "draw_channel"
    DRAW_FIB = "draw_fib"
    DRAW_TEXT = "draw_text"
    DRAW_ZONE = "draw_zone"  # OB/FVG/liquidity/supply/demand — составные
    OBJECT_MOVE = "object_move"
    OBJECT_DELETE = "object_delete"
    OBJECT_STYLE = "object_style"
    OBJECT_LIST = "object_list"
    # торговля
    TRADE_MARKET = "trade_market"
    TRADE_PENDING = "trade_pending"
    TRADE_MODIFY = "trade_modify"
    TRADE_CLOSE = "trade_close"


@dataclass
class ActionResult:
    ok: bool
    message: str
    data: dict = field(default_factory=dict)

    @classmethod
    def unsupported(cls, capability: Capability, platform: str) -> "ActionResult":
        return cls(
            ok=False,
            message=f"Платформа {platform} не поддерживает «{capability.value}» "
            f"через доступный интерфейс (см. матрицу возможностей ADR-0004).",
        )


class PlatformAdapter:
    """База адаптера. Конкретные адаптеры переопределяют методы и заполняют `caps`
    ТОЛЬКО реально поддержанными возможностями. Неподдержанный метод не вызывается
    роутером; прямой вызов возвращает ActionResult.unsupported()."""

    platform: str = "abstract"
    caps: frozenset[Capability] = frozenset()

    def supports(self, capability: Capability) -> bool:
        return capability in self.caps

    def capabilities(self) -> frozenset[Capability]:
        return self.caps

    # --- чтение ---
    def account(self) -> ActionResult:
        return ActionResult.unsupported(Capability.ACCOUNT_STATE, self.platform)

    def positions(self) -> ActionResult:
        return ActionResult.unsupported(Capability.POSITIONS, self.platform)

    def chart_state(self, symbol: str | None = None) -> ActionResult:
        return ActionResult.unsupported(Capability.CHART_STATE, self.platform)

    def screenshot(self) -> ActionResult:
        return ActionResult.unsupported(Capability.SCREENSHOT, self.platform)

    # --- навигация ---
    def change_symbol(self, symbol: str) -> ActionResult:
        return ActionResult.unsupported(Capability.CHART_SYMBOL, self.platform)

    def change_timeframe(self, timeframe: str) -> ActionResult:
        return ActionResult.unsupported(Capability.CHART_TIMEFRAME, self.platform)

    # --- рисование ---
    def draw(self, obj_type: str, params: dict) -> ActionResult:
        return ActionResult.unsupported(Capability.DRAW_HLINE, self.platform)

    def move_object(self, target: str, params: dict) -> ActionResult:
        return ActionResult.unsupported(Capability.OBJECT_MOVE, self.platform)

    def style_object(self, action: str, params: dict) -> ActionResult:
        return ActionResult.unsupported(Capability.OBJECT_STYLE, self.platform)

    def delete_objects(self, params: dict) -> ActionResult:
        return ActionResult.unsupported(Capability.OBJECT_DELETE, self.platform)

    def list_objects(self) -> ActionResult:
        return ActionResult.unsupported(Capability.OBJECT_LIST, self.platform)

    # --- торговля ---
    def place_order(self, params: dict) -> ActionResult:
        return ActionResult.unsupported(Capability.TRADE_MARKET, self.platform)

    def close_position(self, params: dict) -> ActionResult:
        return ActionResult.unsupported(Capability.TRADE_CLOSE, self.platform)

    def modify_position(self, params: dict) -> ActionResult:
        return ActionResult.unsupported(Capability.TRADE_MODIFY, self.platform)
