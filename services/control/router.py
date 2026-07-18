"""Роутер: команда → проверка capability → политика безопасности → адаптер.

Здесь сходятся два гейта: (1) поддерживает ли платформа возможность вообще
(честность из ADR-0004), (2) разрешает ли политика и нужно ли подтверждение."""

from dataclasses import dataclass

from .adapter import ActionResult, Capability, PlatformAdapter
from .commands import (
    ChartCommand,
    Command,
    DrawCommand,
    ObjectCommand,
    QueryCommand,
    TradeCommand,
)
from .safety import ControlPolicy, Decision, evaluate

# Какая capability нужна каждой команде — для честной проверки поддержки.
_DRAW_CAP = {
    "hline": Capability.DRAW_HLINE,
    "vline": Capability.DRAW_VLINE,
    "trendline": Capability.DRAW_TRENDLINE,
    "ray": Capability.DRAW_RAY,
    "rectangle": Capability.DRAW_RECT,
    "channel": Capability.DRAW_CHANNEL,
    "fib": Capability.DRAW_FIB,
    "text": Capability.DRAW_TEXT,
    "order_block": Capability.DRAW_ZONE,
    "fvg": Capability.DRAW_ZONE,
    "liquidity": Capability.DRAW_ZONE,
    "supply": Capability.DRAW_ZONE,
    "demand": Capability.DRAW_ZONE,
}


def required_capability(command: Command) -> Capability:
    if isinstance(command, QueryCommand):
        return {
            "positions": Capability.POSITIONS,
            "account": Capability.ACCOUNT_STATE,
            "balance": Capability.ACCOUNT_STATE,
            "margin": Capability.ACCOUNT_STATE,
            "floating_pnl": Capability.POSITIONS,
            "today_trades": Capability.POSITIONS,
            "risk_exposure": Capability.POSITIONS,
            "chart_state": Capability.CHART_STATE,
        }[command.action]
    if isinstance(command, ChartCommand):
        return {
            "change_symbol": Capability.CHART_SYMBOL,
            "change_timeframe": Capability.CHART_TIMEFRAME,
            "zoom_in": Capability.CHART_ZOOM,
            "zoom_out": Capability.CHART_ZOOM,
            "scroll_left": Capability.CHART_SCROLL,
            "scroll_right": Capability.CHART_SCROLL,
            "screenshot": Capability.SCREENSHOT,
        }[command.action]
    if isinstance(command, DrawCommand):
        return _DRAW_CAP[command.object_type]
    if isinstance(command, ObjectCommand):
        if command.action == "list":
            return Capability.OBJECT_LIST
        if command.action in ("move",):
            return Capability.OBJECT_MOVE
        if command.action in ("set_color", "extend", "rename", "hide", "show", "lock", "unlock"):
            return Capability.OBJECT_STYLE
        return Capability.OBJECT_DELETE
    if isinstance(command, TradeCommand):
        if command.action in ("place_pending", "cancel_pending"):
            return Capability.TRADE_PENDING
        if command.action in ("modify_sl", "modify_tp", "break_even"):
            return Capability.TRADE_MODIFY
        if command.action in ("close", "close_all", "close_half"):
            return Capability.TRADE_CLOSE
        return Capability.TRADE_MARKET
    raise ValueError("неизвестная команда")


@dataclass
class RouteOutcome:
    result: ActionResult | None  # None, если ждём подтверждения
    decision: Decision
    needs_confirmation: bool
    capability: Capability


class Router:
    def __init__(self, adapter: PlatformAdapter, policy: ControlPolicy):
        self.adapter = adapter
        self.policy = policy

    def route(self, command: Command, context: dict | None = None) -> RouteOutcome:
        capability = required_capability(command)

        # Гейт 1: честность возможностей
        if not self.adapter.supports(capability):
            return RouteOutcome(
                result=ActionResult.unsupported(capability, self.adapter.platform),
                decision=Decision(allowed=False, needs_confirmation=False),
                needs_confirmation=False,
                capability=capability,
            )

        # Гейт 2: политика безопасности
        decision = evaluate(command, self.policy)
        if not decision.allowed:
            return RouteOutcome(
                result=ActionResult(ok=False, message=decision.reason),
                decision=decision,
                needs_confirmation=False,
                capability=capability,
            )
        if decision.needs_confirmation:
            return RouteOutcome(
                result=None, decision=decision, needs_confirmation=True, capability=capability
            )

        return RouteOutcome(
            result=self._dispatch(command),
            decision=decision,
            needs_confirmation=False,
            capability=capability,
        )

    def execute_confirmed(self, command: Command) -> ActionResult:
        """Вызывается после явного «да» пользователя на подтверждение."""
        return self._dispatch(command)

    def _dispatch(self, command: Command) -> ActionResult:
        if isinstance(command, QueryCommand):
            if command.action in ("account", "balance", "margin"):
                return self.adapter.account()
            if command.action == "chart_state":
                return self.adapter.chart_state(command.symbol)
            return self.adapter.positions()
        if isinstance(command, ChartCommand):
            if command.action == "change_symbol":
                return self.adapter.change_symbol(command.symbol or "")
            if command.action == "change_timeframe":
                return self.adapter.change_timeframe(command.timeframe or "")
            return self.adapter.screenshot()
        if isinstance(command, DrawCommand):
            return self.adapter.draw(command.object_type, command.model_dump())
        if isinstance(command, ObjectCommand):
            if command.action == "list":
                return self.adapter.list_objects()
            if command.action == "move":
                return self.adapter.move_object(command.target or "current", command.model_dump())
            if command.action in ("set_color", "extend", "rename", "hide", "show", "lock", "unlock"):
                return self.adapter.style_object(command.action, command.model_dump())
            return self.adapter.delete_objects(command.model_dump())
        if isinstance(command, TradeCommand):
            if command.action in ("modify_sl", "modify_tp", "break_even"):
                return self.adapter.modify_position(command.model_dump())
            if command.action in ("close", "close_all", "close_half"):
                return self.adapter.close_position(command.model_dump())
            return self.adapter.place_order(command.model_dump())
        return ActionResult(ok=False, message="неизвестная команда")
