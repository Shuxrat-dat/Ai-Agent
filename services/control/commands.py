"""Типизированные команды платформы. LLM переводит естественный язык в один из этих
объектов (structured output), дальше движок работает только с типами, не со строками."""

from typing import Literal

from pydantic import BaseModel, Field

# --- графика / навигация ---------------------------------------------------


class ChartCommand(BaseModel):
    kind: Literal["chart"] = "chart"
    action: Literal["change_symbol", "change_timeframe", "zoom_in", "zoom_out",
                    "scroll_left", "scroll_right", "screenshot"]
    symbol: str | None = None
    timeframe: str | None = None  # M15/H1/H4/D1


class DrawCommand(BaseModel):
    kind: Literal["draw"] = "draw"
    object_type: Literal[
        "hline", "vline", "trendline", "ray", "rectangle", "channel",
        "fib", "text", "order_block", "fvg", "liquidity", "supply", "demand",
    ]
    # Уровни/точки. Часть может быть относительной («support ниже цены») —
    # разрешается context resolver'ом до передачи адаптеру.
    price: float | None = None
    price2: float | None = None
    time1: str | None = None
    time2: str | None = None
    relative: str | None = None  # напр. "support_below", "today_high", "prev_day_low"
    text: str | None = None
    color: str | None = None


class ObjectCommand(BaseModel):
    kind: Literal["object"] = "object"
    action: Literal["move", "delete", "delete_all", "delete_kind", "rename",
                    "set_color", "extend", "hide", "show", "lock", "unlock", "list"]
    target: str | None = None  # имя объекта или "current"/"selected"
    object_kind: str | None = None  # для delete_kind: "trendline"/"hline"/…
    price: float | None = None
    new_name: str | None = None
    color: str | None = None


class TradeCommand(BaseModel):
    kind: Literal["trade"] = "trade"
    action: Literal["market_buy", "market_sell", "close", "close_all", "close_half",
                    "modify_sl", "modify_tp", "break_even", "place_pending", "cancel_pending"]
    symbol: str | None = None
    volume: float | None = None
    price: float | None = None
    sl: float | None = None
    tp: float | None = None
    risk_pct: float | None = None
    ticket: int | None = None
    pending_type: Literal["buy_limit", "sell_limit", "buy_stop", "sell_stop"] | None = None


class QueryCommand(BaseModel):
    kind: Literal["query"] = "query"
    action: Literal["positions", "account", "balance", "margin", "floating_pnl",
                    "today_trades", "risk_exposure", "chart_state"]
    symbol: str | None = None


Command = ChartCommand | DrawCommand | ObjectCommand | TradeCommand | QueryCommand


class ParsedIntent(BaseModel):
    """Обёртка выхода LLM: сама команда + дословная фраза пользователя для журнала."""

    command: Command = Field(discriminator="kind")
    utterance: str
