"""Unit tests for the MT5 client against a fake mt5 module (no terminal needed)."""

from types import SimpleNamespace

import pytest

from services.md import client as client_mod
from services.md.client import MT5Client, MT5Error


class FakeMT5:
    TIMEFRAME_M15, TIMEFRAME_H1, TIMEFRAME_H4, TIMEFRAME_D1 = 15, 16385, 16388, 16408

    def __init__(self):
        self.symbols = {"XAUUSD.a": SimpleNamespace(name="XAUUSD.a", visible=True)}
        self.rates = [
            {"time": 1752600000, "open": 4000.0, "high": 4010.0, "low": 3995.0,
             "close": 4005.0, "tick_volume": 1200, "spread": 25, "real_volume": 0},
            {"time": 1752603600, "open": 4005.0, "high": 4020.0, "low": 4001.0,
             "close": 4018.0, "tick_volume": 1500, "spread": 25, "real_volume": 0},
        ]
        self.initialized = False

    def initialize(self, *a, **kw):
        self.initialized = True
        return True

    def shutdown(self):
        self.initialized = False

    def last_error(self):
        return (1, "ok")

    def account_info(self):
        return SimpleNamespace(login=111, server="Demo", name="Т", currency="USD")

    def terminal_info(self):
        return SimpleNamespace(company="Broker", path="C:/mt5")

    def symbol_info(self, name):
        return self.symbols.get(name)

    def symbols_get(self, mask):
        prefix = mask.rstrip("*")
        return tuple(v for k, v in self.symbols.items() if k.startswith(prefix))

    def symbol_select(self, name, enable):
        return True

    def copy_rates_from_pos(self, symbol, tf, start, count):
        return self.rates[:count]

    def symbol_info_tick(self, symbol):
        return SimpleNamespace(time=1752607200, bid=4018.5, ask=4019.0)


@pytest.fixture()
def fake(monkeypatch):
    fake = FakeMT5()
    monkeypatch.setattr(client_mod, "mt5", fake)
    return fake


def test_resolve_symbol_with_broker_suffix(fake):
    c = MT5Client()
    c.connect()
    assert c.resolve_symbol("XAUUSD") == "XAUUSD.a"


def test_resolve_symbol_unknown_raises(fake):
    c = MT5Client()
    c.connect()
    with pytest.raises(MT5Error, match="не найден"):
        c.resolve_symbol("NOPE")


def test_candles_conversion(fake):
    c = MT5Client()
    c.connect()
    rows = c.candles("XAUUSD", "H1", 2)
    assert len(rows) == 2
    assert rows[0].open == 4000.0 and rows[1].close == 4018.0
    assert rows[0].time.year >= 2025


def test_unknown_timeframe(fake):
    c = MT5Client()
    c.connect()
    with pytest.raises(MT5Error, match="таймфрейм"):
        c.candles("XAUUSD", "M5", 2)


def test_not_authorized(fake, monkeypatch):
    monkeypatch.setattr(fake, "account_info", lambda: None)
    with pytest.raises(MT5Error, match="не авторизован"):
        MT5Client().connect()


def test_snapshot_shape(fake):
    c = MT5Client()
    c.connect()
    snap = c.snapshot("XAUUSD", counts={"H1": 2, "D1": 1})
    assert snap["symbol"] == "XAUUSD.a"
    assert snap["tick"].bid == 4018.5
    assert set(snap["candles"]) == {"H1", "D1"}
