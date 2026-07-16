from datetime import datetime, timedelta

from services.journal.stats import compute_stats, discipline_flags
from services.journal.trades import build_trades
from services.md.client import DealRecord

T0 = datetime(2026, 7, 1, 10, 0)


def _deal(pos, minutes, entry, dtype, vol=1.0, price=4000.0, profit=0.0, symbol="XAUUSD"):
    return DealRecord(
        time=T0 + timedelta(minutes=minutes), symbol=symbol, type=dtype, entry=entry,
        volume=vol, price=price, profit=profit, commission=-0.5, swap=0.0, fee=0.0,
        position_id=pos,
    )


def test_build_trades_pairs_and_partial_close():
    deals = [
        _deal(1, 0, 0, 0, vol=2.0, price=4000.0),               # вход long 2 лота
        _deal(1, 30, 1, 1, vol=1.0, price=4010.0, profit=100),  # частичный выход
        _deal(1, 60, 1, 1, vol=1.0, price=4020.0, profit=200),  # финальный выход
        _deal(2, 90, 0, 1, vol=1.0, price=4030.0),               # вход short — ОТКРЫТА
    ]
    trades = build_trades(deals)
    assert len(trades) == 1  # открытая позиция не в журнале
    t = trades[0]
    assert t.direction == "long" and t.volume == 2.0
    assert t.close_price == 4015.0  # средневзвешенный выход
    assert t.profit == 100 + 200 - 0.5 * 3
    assert t.duration_minutes == 60.0


def test_stats_basic():
    deals = []
    profits = [100, -50, 80, -50, -50, 120]
    for i, p in enumerate(profits):
        deals.append(_deal(i, i * 100, 0, 0, price=4000))
        deals.append(_deal(i, i * 100 + 10, 1, 1, price=4001, profit=p + 0.5 * 2))
    stats = compute_stats(build_trades(deals))
    assert stats.trades == 6
    assert stats.wins == 3 and stats.losses == 3
    assert stats.max_loss_streak == 2
    assert stats.profit_factor and stats.profit_factor > 1
    assert "XAUUSD" in stats.by_symbol


def test_discipline_volume_bump_and_revenge():
    deals = [
        _deal(1, 0, 0, 0, vol=1.0), _deal(1, 10, 1, 1, vol=1.0, profit=-100),  # лосс
        _deal(2, 15, 0, 0, vol=2.0), _deal(2, 40, 1, 1, vol=2.0, profit=50),   # объём ×2 и вход через 5 мин
    ]
    flags = discipline_flags(build_trades(deals))
    rules = " ".join(f.rule for f in flags)
    assert "риск после убытка" in rules
    assert "отыгрывайся" in rules


def test_no_flags_on_clean_history():
    deals = []
    for i in range(4):
        deals.append(_deal(i, i * 600, 0, 0, vol=1.0))
        deals.append(_deal(i, i * 600 + 60, 1, 1, vol=1.0, profit=50 if i % 2 else -40))
    assert discipline_flags(build_trades(deals)) == []
