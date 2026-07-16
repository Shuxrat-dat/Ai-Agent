"""MT5-адаптер, канал Python (read-only MVP, фаза 0).

Декларирует ТОЛЬКО то, что реально умеет Python-API MT5: чтение счёта, позиций и состояния
рынка. DRAW_*, CHART_SYMBOL/TIMEFRAME и TRADE_* здесь НЕ заявлены — они появятся с MQL5-мостом
(фаза 2) и торговым гейтом (фаза 5). Это и есть честность возможностей, зашитая в код."""

from services.analysis.features import extract_features
from services.md.client import MT5Client, MT5Error
from services.md.config import get_settings as md_settings

from ..adapter import ActionResult, Capability, PlatformAdapter


class MT5Adapter(PlatformAdapter):
    platform = "MetaTrader 5"
    caps = frozenset(
        {
            Capability.ACCOUNT_STATE,
            Capability.POSITIONS,
            Capability.CHART_STATE,
        }
    )

    def __init__(self, terminal_path: str | None = None):
        self._terminal_path = terminal_path if terminal_path is not None else md_settings().terminal_path

    def account(self) -> ActionResult:
        try:
            with MT5Client(self._terminal_path) as client:
                return ActionResult(ok=True, message="счёт получен", data=client.account())
        except MT5Error as exc:
            return ActionResult(ok=False, message=str(exc))

    def positions(self) -> ActionResult:
        import MetaTrader5 as mt5

        try:
            with MT5Client(self._terminal_path):
                raw = mt5.positions_get() or ()
                rows = [
                    {
                        "ticket": p.ticket,
                        "symbol": p.symbol,
                        "type": "buy" if p.type == 0 else "sell",
                        "volume": p.volume,
                        "price_open": p.price_open,
                        "profit": p.profit,
                        "sl": p.sl,
                        "tp": p.tp,
                    }
                    for p in raw
                ]
            floating = round(sum(r["profit"] for r in rows), 2)
            return ActionResult(
                ok=True,
                message=f"{len(rows)} позиций",
                data={"positions": rows, "count": len(rows), "floating_pnl": floating},
            )
        except MT5Error as exc:
            return ActionResult(ok=False, message=str(exc))

    def chart_state(self, symbol: str | None = None) -> ActionResult:
        symbol = symbol or "XAUUSD"
        try:
            with MT5Client(self._terminal_path) as client:
                snap = client.snapshot(symbol)
        except MT5Error as exc:
            return ActionResult(ok=False, message=str(exc))
        feats = extract_features(symbol, snap)
        return ActionResult(
            ok=True,
            message=f"состояние {feats.symbol}",
            data={
                "symbol": feats.symbol,
                "price": feats.price,
                "trends": {t.timeframe: t.direction for t in feats.trends},
                "nearest_support": feats.nearest_support.price if feats.nearest_support else None,
                "nearest_resistance": feats.nearest_resistance.price if feats.nearest_resistance else None,
                "levels": [{"price": l.price, "kind": l.kind, "strength": l.strength} for l in feats.levels],
            },
        )
