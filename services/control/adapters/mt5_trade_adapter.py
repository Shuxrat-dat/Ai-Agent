"""Торговый адаптер MT5 (фаза 5). Исполнение ТОЛЬКО на демо-счёте.

Главная защита — рантайм, не флаг: перед любой сделкой проверяется account.trade_mode,
и если это не DEMO (напр. FundedNext = REAL), исполнение жёстко отклоняется. Расчёт лота
от риска. Наследует рисование/навигацию от MT5DrawingAdapter."""

import math

from ..adapter import ActionResult, Capability
from .mt5_drawing_adapter import MT5DrawingAdapter

MAGIC = 490001


class MT5TradeAdapter(MT5DrawingAdapter):
    caps = frozenset(
        MT5DrawingAdapter.caps
        | {Capability.TRADE_MARKET, Capability.TRADE_CLOSE, Capability.TRADE_MODIFY}
    )

    def _init_mt5(self):
        """Инициализировать MT5 и вернуть демо-модуль или ActionResult-отказ (жёсткий гейт)."""
        import MetaTrader5 as mt5

        ok = mt5.initialize(self._terminal_path) if self._terminal_path else mt5.initialize()
        if not ok:
            return ActionResult(ok=False, message=f"MT5 не инициализирован: {mt5.last_error()}")
        info = mt5.account_info()
        if info is None:
            mt5.shutdown()
            return ActionResult(ok=False, message="Счёт недоступен — терминал не авторизован")
        if info.trade_mode != mt5.ACCOUNT_TRADE_MODE_DEMO:
            mode = {0: "DEMO", 1: "CONTEST", 2: "REAL"}.get(info.trade_mode, "?")
            mt5.shutdown()
            return ActionResult(
                ok=False,
                message=(
                    f"⛔ Исполнение заблокировано: счёт {info.login} ({info.server}) — {mode}, "
                    "не демо. Торговые операции разрешены только на демо-счёте "
                    "(проп-счёт FundedNext = REAL, автоматизация может стоить челленджа)."
                ),
            )
        return mt5

    def place_order(self, params: dict) -> ActionResult:
        gate = self._init_mt5()
        if isinstance(gate, ActionResult):
            return gate
        mt5 = gate
        try:
            action = params.get("action")
            side = mt5.ORDER_TYPE_BUY if action == "market_buy" else mt5.ORDER_TYPE_SELL
            symbol = _resolve(mt5, params.get("symbol") or "XAUUSD")
            if symbol is None:
                return ActionResult(ok=False, message=f"Символ '{params.get('symbol')}' не найден")
            si = mt5.symbol_info(symbol)
            tick = mt5.symbol_info_tick(symbol)
            if si is None or tick is None:
                return ActionResult(ok=False, message=f"Нет данных по {symbol}")

            price = tick.ask if side == mt5.ORDER_TYPE_BUY else tick.bid
            sl, tp = params.get("sl"), params.get("tp")
            volume = params.get("volume")
            if not volume and params.get("risk_pct") and sl:
                volume = _size_from_risk(mt5, si, price, float(sl), float(params["risk_pct"]))
            volume = _clamp_volume(si, float(volume or si.volume_min))

            request = {
                "action": mt5.TRADE_ACTION_DEAL,
                "symbol": symbol,
                "volume": volume,
                "type": side,
                "price": price,
                "deviation": 30,
                "magic": MAGIC,
                "comment": "PCE",
                "type_time": mt5.ORDER_TIME_GTC,
                "type_filling": _filling(mt5, si),
            }
            if sl:
                request["sl"] = float(sl)
            if tp:
                request["tp"] = float(tp)
            result = mt5.order_send(request)
        finally:
            mt5.shutdown()

        if result is None or result.retcode != mt5.TRADE_RETCODE_DONE:
            return ActionResult(
                ok=False,
                message=f"Ордер отклонён (код {getattr(result, 'retcode', '?')}): "
                f"{getattr(result, 'comment', '')}",
            )
        return ActionResult(
            ok=True,
            message=f"✅ {action} {symbol} {volume} лот по {price}",
            data={"ticket": result.order, "volume": volume, "price": price},
        )

    def modify_position(self, params: dict) -> ActionResult:
        gate = self._init_mt5()
        if isinstance(gate, ActionResult):
            return gate
        mt5 = gate
        try:
            action = params.get("action")
            positions = list(mt5.positions_get() or ())
            if params.get("symbol"):
                target = _resolve(mt5, params["symbol"])
                positions = [p for p in positions if p.symbol == target]
            if params.get("ticket"):
                positions = [p for p in positions if p.ticket == params["ticket"]]
            if not positions:
                return ActionResult(ok=False, message="Позиция не найдена")

            done, errors = 0, []
            for pos in positions:
                new_sl, new_tp = pos.sl, pos.tp
                if action == "break_even":
                    new_sl = pos.price_open
                elif action == "modify_sl" and params.get("price") is not None:
                    new_sl = float(params["price"])
                elif action == "modify_tp" and params.get("price") is not None:
                    new_tp = float(params["price"])
                request = {
                    "action": mt5.TRADE_ACTION_SLTP,
                    "symbol": pos.symbol,
                    "position": pos.ticket,
                    "sl": new_sl,
                    "tp": new_tp,
                    "magic": MAGIC,
                }
                r = mt5.order_send(request)
                if r is not None and r.retcode == mt5.TRADE_RETCODE_DONE:
                    done += 1
                else:
                    errors.append(pos.symbol)
        finally:
            mt5.shutdown()

        if errors:
            return ActionResult(ok=done > 0, message=f"Изменено {done}, ошибки: {', '.join(errors)}")
        return ActionResult(ok=True, message=f"✅ Изменено позиций: {done}")

    def close_position(self, params: dict) -> ActionResult:
        gate = self._init_mt5()
        if isinstance(gate, ActionResult):
            return gate
        mt5 = gate
        try:
            positions = list(mt5.positions_get() or ())
            action = params.get("action")
            if action == "close" and params.get("symbol"):
                target = _resolve(mt5, params["symbol"])
                positions = [p for p in positions if p.symbol == target]
            if not positions:
                return ActionResult(ok=False, message="Открытых позиций нет")

            fraction = 0.5 if action == "close_half" else 1.0
            closed, errors = 0, []
            for pos in positions:
                if _close_one(mt5, pos, fraction):
                    closed += 1
                else:
                    errors.append(pos.symbol)
        finally:
            mt5.shutdown()

        if errors:
            return ActionResult(ok=closed > 0, message=f"Закрыто {closed}, ошибки: {', '.join(errors)}")
        return ActionResult(ok=True, message=f"✅ Закрыто позиций: {closed}")


# -- вспомогательное ---------------------------------------------------------


def _resolve(mt5, name: str) -> str | None:
    """Резолв символа с брокерским суффиксом (аналог MT5Client.resolve_symbol)."""
    info = mt5.symbol_info(name)
    if info is None:
        candidates = mt5.symbols_get(f"{name}*") or ()
        if not candidates:
            return None
        info = candidates[0]
        name = info.name
    if not getattr(info, "visible", True):
        mt5.symbol_select(name, True)
    return name


def _size_from_risk(mt5, si, entry: float, sl: float, risk_pct: float) -> float:
    acc = mt5.account_info()
    balance = acc.balance if acc else 0.0
    risk_amount = balance * risk_pct / 100.0
    stop_dist = abs(entry - sl)
    if stop_dist <= 0 or si.trade_tick_size <= 0 or si.trade_tick_value <= 0:
        return si.volume_min
    loss_per_lot = (stop_dist / si.trade_tick_size) * si.trade_tick_value
    return risk_amount / loss_per_lot if loss_per_lot > 0 else si.volume_min


def _clamp_volume(si, volume: float) -> float:
    volume = max(si.volume_min, min(si.volume_max, volume))
    step = si.volume_step or 0.01
    return round(math.floor(volume / step) * step, 2)


def _filling(mt5, si):
    mode = getattr(si, "filling_mode", 0)
    if mode & 1:
        return mt5.ORDER_FILLING_FOK
    if mode & 2:
        return mt5.ORDER_FILLING_IOC
    return mt5.ORDER_FILLING_RETURN


def _close_one(mt5, pos, fraction: float) -> bool:
    si = mt5.symbol_info(pos.symbol)
    tick = mt5.symbol_info_tick(pos.symbol)
    if si is None or tick is None:
        return False
    volume = _clamp_volume(si, pos.volume * fraction)
    side = mt5.ORDER_TYPE_SELL if pos.type == mt5.POSITION_TYPE_BUY else mt5.ORDER_TYPE_BUY
    price = tick.bid if side == mt5.ORDER_TYPE_SELL else tick.ask
    request = {
        "action": mt5.TRADE_ACTION_DEAL,
        "symbol": pos.symbol,
        "volume": volume,
        "type": side,
        "position": pos.ticket,
        "price": price,
        "deviation": 30,
        "magic": MAGIC,
        "comment": "PCE close",
        "type_time": mt5.ORDER_TIME_GTC,
        "type_filling": _filling(mt5, si),
    }
    result = mt5.order_send(request)
    return result is not None and result.retcode == mt5.TRADE_RETCODE_DONE
