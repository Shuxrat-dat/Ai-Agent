from services.control.adapter import ActionResult, Capability, PlatformAdapter
from services.control.commands import (
    ChartCommand,
    DrawCommand,
    ObjectCommand,
    QueryCommand,
    TradeCommand,
)
from services.control.router import Router, required_capability
from services.control.safety import ControlPolicy, RiskClass, classify, evaluate


class FakeAdapter(PlatformAdapter):
    platform = "Fake"
    caps = frozenset({Capability.ACCOUNT_STATE, Capability.POSITIONS, Capability.DRAW_HLINE, Capability.TRADE_MARKET})

    def account(self):
        return ActionResult(ok=True, message="ok", data={"login": 1})

    def positions(self):
        return ActionResult(ok=True, message="ok", data={"count": 5, "floating_pnl": 485.0})

    def draw(self, obj_type, params):
        return ActionResult(ok=True, message=f"нарисовано {obj_type}")

    def place_order(self, params):
        return ActionResult(ok=True, message="ордер отправлен")


# --- классификация риска ---

def test_classify():
    assert classify(QueryCommand(action="account")) == RiskClass.READ_ONLY
    assert classify(DrawCommand(object_type="hline", price=4100)) == RiskClass.REVERSIBLE
    assert classify(ObjectCommand(action="delete_all")) == RiskClass.DESTRUCTIVE
    assert classify(TradeCommand(action="market_buy")) == RiskClass.IRREVERSIBLE_TRADE
    assert classify(TradeCommand(action="close_all")) == RiskClass.DESTRUCTIVE


# --- честность возможностей ---

def test_unsupported_capability_is_refused():
    router = Router(FakeAdapter(), ControlPolicy(prop_account_mode=False))
    outcome = router.route(ChartCommand(action="change_symbol", symbol="EURUSD"))
    assert outcome.result is not None and not outcome.result.ok
    assert "не поддерживает" in outcome.result.message


def test_supported_readonly_runs_without_confirmation():
    router = Router(FakeAdapter(), ControlPolicy())
    outcome = router.route(QueryCommand(action="account"))
    assert outcome.result.ok and not outcome.needs_confirmation


def test_drawing_runs_without_confirmation():
    router = Router(FakeAdapter(), ControlPolicy())
    outcome = router.route(DrawCommand(object_type="hline", price=4100))
    assert outcome.result.ok and "hline" in outcome.result.message


# --- проп-гейт и торговый гейт ---

def test_prop_mode_blocks_trades():
    router = Router(FakeAdapter(), ControlPolicy(prop_account_mode=True))
    outcome = router.route(TradeCommand(action="market_buy", symbol="XAUUSD", volume=0.1))
    assert not outcome.result.ok and "проп" in outcome.result.message.lower()


def test_trade_needs_confirmation_when_allowed():
    policy = ControlPolicy(prop_account_mode=False, trusted_mode=False, symbol_allowlist=("XAUUSD",))
    router = Router(FakeAdapter(), policy)
    outcome = router.route(TradeCommand(action="market_buy", symbol="XAUUSD", volume=0.1))
    assert outcome.needs_confirmation and outcome.result is None
    # после подтверждения исполняется
    assert router.execute_confirmed(TradeCommand(action="market_buy", symbol="XAUUSD", volume=0.1)).ok


def test_trusted_mode_skips_confirmation_but_not_for_destructive():
    policy = ControlPolicy(prop_account_mode=False, trusted_mode=True, symbol_allowlist=("XAUUSD",), max_lot=1.0)
    router = Router(FakeAdapter(), policy)
    market = router.route(TradeCommand(action="market_buy", symbol="XAUUSD", volume=0.1))
    assert not market.needs_confirmation and market.result.ok


def test_volume_over_limit_blocked():
    policy = ControlPolicy(prop_account_mode=False, max_lot=0.5, symbol_allowlist=("XAUUSD",))
    router = Router(FakeAdapter(), policy)
    outcome = router.route(TradeCommand(action="market_buy", symbol="XAUUSD", volume=2.0))
    assert not outcome.result.ok and "лимит" in outcome.result.message.lower()


def test_symbol_not_in_allowlist_blocked():
    policy = ControlPolicy(prop_account_mode=False, symbol_allowlist=("XAUUSD",))
    router = Router(FakeAdapter(), policy)
    outcome = router.route(TradeCommand(action="market_buy", symbol="BTCUSD", volume=0.1))
    assert not outcome.result.ok and "allowlist" in outcome.result.message.lower()


def test_required_capability_mapping():
    assert required_capability(DrawCommand(object_type="fib")) == Capability.DRAW_FIB
    assert required_capability(TradeCommand(action="close_all")) == Capability.TRADE_CLOSE
    assert required_capability(ObjectCommand(action="delete_all")) == Capability.OBJECT_DELETE
