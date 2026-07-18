"""Тесты торгового адаптера: демо-гейт (главная защита), расчёт лота, интенты.
Через фейковый модуль MetaTrader5 — без терминала и без единой реальной сделки."""

import sys
import types

import pytest

from services.control.adapters.mt5_trade_adapter import (
    MT5TradeAdapter,
    _clamp_volume,
    _size_from_risk,
)
from services.control.commands import TradeCommand
from services.control.intent import parse


def _fake_mt5(trade_mode: int, sent: list):
    m = types.ModuleType("MetaTrader5")
    m.ACCOUNT_TRADE_MODE_DEMO = 0
    m.ACCOUNT_TRADE_MODE_REAL = 2
    m.ORDER_TYPE_BUY, m.ORDER_TYPE_SELL = 0, 1
    m.POSITION_TYPE_BUY = 0
    m.TRADE_ACTION_DEAL = 1
    m.ORDER_TIME_GTC = 0
    m.ORDER_FILLING_FOK, m.ORDER_FILLING_IOC, m.ORDER_FILLING_RETURN = 0, 1, 2
    m.TRADE_RETCODE_DONE = 10009
    m.initialize = lambda *a, **k: True
    m.shutdown = lambda: None
    m.last_error = lambda: (0, "ok")
    m.account_info = lambda: types.SimpleNamespace(
        trade_mode=trade_mode, login=555, server="Demo", balance=10000.0
    )
    si = types.SimpleNamespace(
        volume_min=0.01, volume_max=50.0, volume_step=0.01,
        trade_tick_size=0.01, trade_tick_value=1.0, filling_mode=1, visible=True, name="XAUUSD",
    )
    m.symbol_info = lambda name: si
    m.symbol_info_tick = lambda name: types.SimpleNamespace(bid=4000.0, ask=4000.5)
    m.symbols_get = lambda mask: (si,)
    m.symbol_select = lambda name, on: True
    m.positions_get = lambda: ()

    def order_send(req):
        sent.append(req)
        return types.SimpleNamespace(retcode=m.TRADE_RETCODE_DONE, order=12345, comment="done")

    m.order_send = order_send
    return m


@pytest.fixture()
def real_mt5(monkeypatch):
    sent = []
    monkeypatch.setitem(sys.modules, "MetaTrader5", _fake_mt5(2, sent))  # REAL
    return sent


@pytest.fixture()
def demo_mt5(monkeypatch):
    sent = []
    monkeypatch.setitem(sys.modules, "MetaTrader5", _fake_mt5(0, sent))  # DEMO
    return sent


# -- главная защита: демо-гейт --------------------------------------------

def test_real_account_is_hard_refused(real_mt5):
    r = MT5TradeAdapter(terminal_path="").place_order(
        {"action": "market_buy", "symbol": "XAUUSD", "volume": 0.1}
    )
    assert not r.ok and "заблокировано" in r.message
    assert real_mt5 == []  # НИ ОДНОГО order_send на реальном счёте


def test_close_also_refused_on_real(real_mt5):
    r = MT5TradeAdapter(terminal_path="").close_position({"action": "close_all"})
    assert not r.ok and "заблокировано" in r.message
    assert real_mt5 == []


def test_demo_account_executes(demo_mt5):
    r = MT5TradeAdapter(terminal_path="").place_order(
        {"action": "market_buy", "symbol": "XAUUSD", "volume": 0.1}
    )
    assert r.ok and r.data["ticket"] == 12345
    assert len(demo_mt5) == 1 and demo_mt5[0]["type"] == 0  # BUY


# -- расчёт лота от риска --------------------------------------------------

def test_size_from_risk():
    import types as t

    si = t.SimpleNamespace(volume_min=0.01, trade_tick_size=0.01, trade_tick_value=1.0)
    mt5 = t.SimpleNamespace(account_info=lambda: t.SimpleNamespace(balance=10000.0))
    # риск 1% от 10000 = 100$; стоп 4000→3990 = 10 пунктов = 1000 тиков × 1$ = 1000$/лот
    # лот = 100 / 1000 = 0.1
    lot = _size_from_risk(mt5, si, 4000.0, 3990.0, 1.0)
    assert abs(lot - 0.1) < 1e-9


def test_clamp_volume_step():
    import types as t

    si = t.SimpleNamespace(volume_min=0.01, volume_max=50.0, volume_step=0.01)
    assert _clamp_volume(si, 0.137) == 0.13
    assert _clamp_volume(si, 999) == 50.0


# -- разбор торговых команд ------------------------------------------------

def test_trade_intents():
    assert parse("купи золото риск 1%").action == "market_buy"
    assert parse("купи золото риск 1%").risk_pct == 1.0
    assert parse("продай").action == "market_sell"
    assert parse("закрой все").action == "close_all"
    c = parse("закрой золото")
    assert isinstance(c, TradeCommand) and c.action == "close" and c.symbol == "XAUUSD"


def test_modify_intents():
    assert parse("переведи стоп в безубыток").action == "break_even"
    c = parse("передвинь стоп на 3990")
    assert c.action == "modify_sl" and c.price == 3990.0
    assert parse("поставь тейк на 4050").action == "modify_tp"
    assert parse("поставь тейк на 4050").price == 4050.0


def test_modify_position_on_demo(demo_mt5, monkeypatch):
    import sys
    import types

    mod = sys.modules["MetaTrader5"]
    mod.TRADE_ACTION_SLTP = 6
    pos = types.SimpleNamespace(
        ticket=1, symbol="XAUUSD", sl=0.0, tp=0.0, price_open=4000.0, type=0, volume=0.1
    )
    mod.positions_get = lambda: (pos,)
    r = MT5TradeAdapter(terminal_path="").modify_position({"action": "break_even"})
    assert r.ok and "Изменено позиций: 1" in r.message
    assert demo_mt5[-1]["sl"] == 4000.0  # стоп переставлен в цену входа


def test_modify_refused_on_real(real_mt5):
    r = MT5TradeAdapter(terminal_path="").modify_position({"action": "break_even"})
    assert not r.ok and "заблокировано" in r.message
    assert real_mt5 == []
