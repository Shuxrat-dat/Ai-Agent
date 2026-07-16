"""Склейка сырых сделок MT5 в раундтрипы (одна позиция = одна запись журнала)."""

from dataclasses import dataclass
from datetime import datetime

from services.md.client import DealRecord

DEAL_ENTRY_IN = 0
DEAL_ENTRY_OUT = 1
# У некоторых брокеров разворот позиции = entry 2 (INOUT); учитываем как выход+вход не
# пытаемся — в v1 такие позиции пропускаются как неоднозначные.


@dataclass
class Trade:
    position_id: int
    symbol: str
    direction: str  # "long" | "short"
    volume: float
    open_time: datetime
    close_time: datetime
    open_price: float
    close_price: float
    profit: float  # с комиссиями/свопами/сборами
    duration_minutes: float

    @property
    def is_win(self) -> bool:
        return self.profit > 0


def build_trades(deals: list[DealRecord]) -> list[Trade]:
    """Группировка по position_id. Открытые (без выхода) и неоднозначные пропускаются."""
    by_position: dict[int, list[DealRecord]] = {}
    for deal in deals:
        by_position.setdefault(deal.position_id, []).append(deal)

    trades: list[Trade] = []
    for position_id, group in by_position.items():
        group.sort(key=lambda d: d.time)
        entries = [d for d in group if d.entry == DEAL_ENTRY_IN]
        exits = [d for d in group if d.entry == DEAL_ENTRY_OUT]
        if not entries or not exits:
            continue  # открытая или неполная (за границей окна) позиция
        entry = entries[0]
        exit_volume = sum(d.volume for d in exits)
        if exit_volume <= 0:
            continue
        close_price = sum(d.price * d.volume for d in exits) / exit_volume
        profit = sum(d.profit + d.commission + d.swap + d.fee for d in group)
        close_time = max(d.time for d in exits)
        trades.append(
            Trade(
                position_id=position_id,
                symbol=entry.symbol,
                direction="long" if entry.type == 0 else "short",
                volume=sum(d.volume for d in entries),
                open_time=entry.time,
                close_time=close_time,
                open_price=entry.price,
                close_price=round(close_price, 5),
                profit=round(profit, 2),
                duration_minutes=round((close_time - entry.time).total_seconds() / 60, 1),
            )
        )
    trades.sort(key=lambda t: t.close_time)
    return trades
