from datetime import datetime, timedelta

from services.analysis.chart import render_chart
from services.analysis.features import Level
from services.md.client import Candle


def _candles(n: int = 60) -> list[Candle]:
    rows = []
    price = 4000.0
    for i in range(n):
        drift = 3.0 if (i // 10) % 2 == 0 else -2.0
        o = price
        c = price + drift
        rows.append(
            Candle(
                time=datetime(2026, 7, 1) + timedelta(hours=i),
                open=o, high=max(o, c) + 4, low=min(o, c) - 4, close=c,
                tick_volume=1000, spread=20, real_volume=0,
            )
        )
        price = c
    return rows


def test_render_chart_creates_png(tmp_path):
    candles = _candles()
    levels = [
        Level(price=4010.0, zone=6.0, touches=4, kind="mirror", strength=1.0, timeframes=["D1", "H1"]),
        Level(price=3985.0, zone=6.0, touches=2, kind="support", strength=0.4, timeframes=["H1"]),
        Level(price=9999.0, zone=6.0, touches=2, kind="resistance", strength=0.3, timeframes=["H4"]),  # вне диапазона — не рисуется
    ]
    path = render_chart("XAUUSD", "H1", candles, levels, price=4012.5, out_dir=tmp_path)
    assert path.exists()
    assert path.name == "XAUUSD-H1.png"
    assert path.stat().st_size > 20_000  # не пустышка


def test_render_chart_empty_raises(tmp_path):
    import pytest

    with pytest.raises(ValueError):
        render_chart("XAUUSD", "H1", [], [], 0.0, tmp_path)
