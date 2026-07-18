from services.alerts.detector import detect_events, market_stale
from services.analysis.features import Features, Level, TrendState


def _feats(price: float, levels: list[Level]) -> Features:
    return Features(
        symbol="XAUUSD",
        price=price,
        atr_d1=90.0,
        atr_h1=10.0,
        trends=[TrendState("H1", "range", None, None)],
        levels=levels,
        nearest_support=None,
        nearest_resistance=None,
        round_levels=[],
        day_open=None,
        prev_day_high=None,
        prev_day_low=None,
    )


LEVEL = Level(price=4000.0, zone=5.0, touches=5, kind="mirror", strength=0.8, timeframes=["D1"])
WEAK = Level(price=4100.0, zone=5.0, touches=2, kind="resistance", strength=0.1, timeframes=["M15"])


def test_approach_from_below():
    # зона 3995-4005; цена 3991, до края 4 < 0.5*ATR(10)=5; приближается (prev дальше)
    events = detect_events(_feats(3991.0, [LEVEL]), prev_price=3985.0)
    assert [e.kind for e in events] == ["approach"]
    assert events[0].direction == "снизу"


def test_no_approach_when_moving_away():
    events = detect_events(_feats(3991.0, [LEVEL]), prev_price=3993.0)
    assert events == []


def test_touch_on_zone_entry_only_once():
    entered = detect_events(_feats(3996.0, [LEVEL]), prev_price=3990.0)
    assert [e.kind for e in entered] == ["touch"]
    still_inside = detect_events(_feats(3998.0, [LEVEL]), prev_price=3996.0)
    assert still_inside == []


def test_breakout_crossing_whole_zone():
    events = detect_events(_feats(4008.0, [LEVEL]), prev_price=3992.0)
    assert [e.kind for e in events] == ["breakout"]
    assert events[0].direction == "снизу"


def test_weak_levels_ignored():
    events = detect_events(_feats(4098.0, [WEAK]), prev_price=4090.0)
    assert events == []


def test_market_stale():
    assert market_stale("2026-07-18T12:00:00", "2026-07-18T12:00:00") is True  # тик не изменился
    assert market_stale("2026-07-18T12:00:00", "2026-07-18T12:00:05") is False  # новый тик
    assert market_stale(None, "2026-07-18T12:00:00") is False  # первый цикл


def test_message_is_human_readable():
    event = detect_events(_feats(3996.0, [LEVEL]), prev_price=3990.0)[0]
    text = event.message()
    assert "4000" in text and "зеркальный" in text and "сила 0.80" in text
