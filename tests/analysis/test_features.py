from datetime import datetime, timedelta

from services.analysis.features import (
    atr,
    cluster_levels,
    extract_features,
    find_swings,
    round_levels_near,
    trend_state,
)
from services.md.client import Candle, Tick


def _c(i: int, o: float, h: float, l: float, cl: float, vol: int = 1000) -> Candle:
    return Candle(
        time=datetime(2026, 7, 1) + timedelta(hours=i),
        open=o, high=h, low=l, close=cl,
        tick_volume=vol, spread=20, real_volume=0,
    )


def _wave(prices: list[float]) -> list[Candle]:
    return [_c(i, p, p + 2, p - 2, p) for i, p in enumerate(prices)]


def test_find_swings_detects_peak_and_trough():
    candles = _wave([100, 105, 110, 105, 100, 95, 100, 105])
    swings = find_swings(candles, wing=2)
    kinds = {(s.kind, s.price) for s in swings}
    assert ("high", 112.0) in kinds  # пик на 110+2
    assert ("low", 93.0) in kinds  # впадина на 95-2


def test_atr_positive_and_reasonable():
    candles = _wave([100, 102, 101, 103, 102, 104])
    value = atr(candles, period=5)
    assert 2.0 <= value <= 6.0


UP_PRICES = [100, 102, 104, 106, 105, 104, 103, 105, 107, 109, 111, 110, 109, 108, 110, 112, 114, 116, 115, 114]


def test_trend_up_and_down():
    up = _wave(UP_PRICES)
    down = _wave([216 - p for p in UP_PRICES])
    assert trend_state(up, "H1").direction == "up"
    assert trend_state(down, "H1").direction == "down"


def test_cluster_levels_merges_touches_and_ranks():
    swings = {
        "H1": find_swings(_wave([100, 105, 110, 105, 100, 105, 110.5, 105, 100, 105, 110.2, 105, 100])),
    }
    levels = cluster_levels(swings, zone_width=1.5, current_price=105.0)
    resistances = [l for l in levels if l.price > 105]
    assert resistances, "уровень ~112 должен существовать"
    top = max(resistances, key=lambda l: l.touches)
    assert top.touches >= 3
    assert 110 <= top.price <= 113


def test_single_touch_is_not_a_level():
    swings = {"H1": find_swings(_wave([100, 101, 115, 101, 100, 99, 100, 101]))}
    levels = cluster_levels(swings, zone_width=1.0, current_price=100.0)
    assert all(l.touches >= 2 for l in levels)


def test_round_levels_for_gold():
    rounds = round_levels_near(4031.6, atr_value=30.0)
    assert 4050.0 in rounds and 4000.0 in rounds


def test_extract_features_shape():
    snapshot = {
        "tick": Tick(time=datetime(2026, 7, 1), bid=114.0, ask=114.2),
        "candles": {
            "D1": _wave(UP_PRICES),
            "H4": _wave(UP_PRICES),
            "H1": _wave(UP_PRICES),
            "M15": _wave(UP_PRICES),
        },
    }
    f = extract_features("XAUUSD", snapshot)
    assert f.price == 114.0
    assert f.atr_d1 > 0
    assert len(f.trends) == 4
    assert all(t.direction == "up" for t in f.trends)
    assert f.day_open == 114.0 and f.prev_day_high == 117.0
