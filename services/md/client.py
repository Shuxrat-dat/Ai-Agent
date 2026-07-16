"""Read-only MetaTrader 5 client.

Attach-only: подключается к уже запущенному и авторизованному терминалу
(авторизацию делает пользователь в самом терминале). Оборачиваются только
функции чтения — торговых обёрток здесь нет и не будет (системная граница).

Время баров — серверное время брокера (так его отдаёт MT5); между таймфреймами
одного брокера оно консистентно."""

from dataclasses import dataclass
from datetime import datetime, timezone

import MetaTrader5 as mt5

TIMEFRAMES = {
    "M15": mt5.TIMEFRAME_M15,
    "H1": mt5.TIMEFRAME_H1,
    "H4": mt5.TIMEFRAME_H4,
    "D1": mt5.TIMEFRAME_D1,
}


class MT5Error(RuntimeError):
    pass


@dataclass
class Candle:
    time: datetime  # открытие бара, серверное время брокера
    open: float
    high: float
    low: float
    close: float
    tick_volume: int
    spread: int
    real_volume: int


@dataclass
class Tick:
    time: datetime
    bid: float
    ask: float


@dataclass
class DealRecord:
    """Сырая сделка из истории счёта (read-only). entry: 0=вход, 1=выход."""

    time: datetime
    symbol: str
    type: int  # 0=buy, 1=sell
    entry: int
    volume: float
    price: float
    profit: float
    commission: float
    swap: float
    fee: float
    position_id: int


class MT5Client:
    def __init__(self, terminal_path: str = ""):
        self._terminal_path = terminal_path
        self._connected = False

    # -- lifecycle ---------------------------------------------------------

    def connect(self) -> None:
        if self._connected:
            return
        ok = mt5.initialize(self._terminal_path) if self._terminal_path else mt5.initialize()
        if not ok:
            raise MT5Error(
                f"Не удалось подключиться к MetaTrader 5 (код {mt5.last_error()}). "
                "Проверьте, что терминал запущен."
            )
        if mt5.account_info() is None:
            self.disconnect()
            raise MT5Error(
                "Терминал MT5 запущен, но не авторизован. Войдите в счёт в самом "
                "терминале (Файл → Подключиться к торговому счёту) и повторите."
            )
        self._connected = True

    def disconnect(self) -> None:
        mt5.shutdown()
        self._connected = False

    def __enter__(self) -> "MT5Client":
        self.connect()
        return self

    def __exit__(self, *exc) -> None:
        self.disconnect()

    # -- reads -------------------------------------------------------------

    def account(self) -> dict:
        info = mt5.account_info()
        if info is None:
            raise MT5Error(f"account_info() недоступен: {mt5.last_error()}")
        terminal = mt5.terminal_info()
        return {
            "login": info.login,
            "server": info.server,
            "name": info.name,
            "currency": info.currency,
            "company": getattr(terminal, "company", ""),
            "terminal_path": getattr(terminal, "path", ""),
        }

    def resolve_symbol(self, name: str) -> str:
        """Точное имя, иначе поиск с брокерским суффиксом: XAUUSD → XAUUSD.a и т.п.
        Символ вне Market Watch добавляется автоматически."""
        info = mt5.symbol_info(name)
        if info is not None:
            self._ensure_visible(name, info)
            return name
        candidates = mt5.symbols_get(f"{name}*") or ()
        if not candidates:
            raise MT5Error(
                f"Символ '{name}' не найден у брокера. Посмотрите доступные: "
                f"cli symbols {name[:3]}*"
            )
        resolved = candidates[0].name
        self._ensure_visible(resolved, candidates[0])
        return resolved

    @staticmethod
    def _ensure_visible(name: str, info) -> None:
        if not getattr(info, "visible", True):
            if not mt5.symbol_select(name, True):
                raise MT5Error(f"Не удалось добавить '{name}' в Market Watch")

    def candles(self, symbol: str, timeframe: str, count: int) -> list[Candle]:
        tf = TIMEFRAMES.get(timeframe.upper())
        if tf is None:
            raise MT5Error(
                f"Неизвестный таймфрейм '{timeframe}'. Доступны: {', '.join(TIMEFRAMES)}"
            )
        resolved = self.resolve_symbol(symbol)
        rates = mt5.copy_rates_from_pos(resolved, tf, 0, count)
        if rates is None or len(rates) == 0:
            raise MT5Error(
                f"Нет истории {resolved} {timeframe} (код {mt5.last_error()}). "
                "Откройте график этого символа в терминале, чтобы докачать историю."
            )
        return [
            Candle(
                time=datetime.fromtimestamp(int(r["time"]), tz=timezone.utc).replace(tzinfo=None),
                open=float(r["open"]),
                high=float(r["high"]),
                low=float(r["low"]),
                close=float(r["close"]),
                tick_volume=int(r["tick_volume"]),
                spread=int(r["spread"]),
                real_volume=int(r["real_volume"]),
            )
            for r in rates
        ]

    def tick(self, symbol: str) -> Tick:
        resolved = self.resolve_symbol(symbol)
        t = mt5.symbol_info_tick(resolved)
        if t is None:
            raise MT5Error(f"Нет тика по {resolved}: {mt5.last_error()}")
        return Tick(
            time=datetime.fromtimestamp(int(t.time), tz=timezone.utc).replace(tzinfo=None),
            bid=float(t.bid),
            ask=float(t.ask),
        )

    def deals(self, days: int = 90) -> list[DealRecord]:
        """История сделок счёта за N дней (только торговые, без балансовых операций)."""
        from datetime import timedelta

        now = datetime.now()
        raw = mt5.history_deals_get(now - timedelta(days=days), now + timedelta(days=1))
        if raw is None:
            raise MT5Error(f"История сделок недоступна: {mt5.last_error()}")
        return [
            DealRecord(
                time=datetime.fromtimestamp(int(d.time), tz=timezone.utc).replace(tzinfo=None),
                symbol=d.symbol,
                type=int(d.type),
                entry=int(d.entry),
                volume=float(d.volume),
                price=float(d.price),
                profit=float(d.profit),
                commission=float(d.commission),
                swap=float(d.swap),
                fee=float(getattr(d, "fee", 0.0)),
                position_id=int(d.position_id),
            )
            for d in raw
            if d.symbol  # балансовые операции (пополнения) имеют пустой символ
        ]

    def snapshot(self, symbol: str, counts: dict[str, int] | None = None) -> dict:
        """Пакет для мультитаймфрейм-анализа (M4): тик + свечи всех ТФ."""
        counts = counts or {"D1": 30, "H4": 60, "H1": 96, "M15": 96}
        resolved = self.resolve_symbol(symbol)
        return {
            "symbol": resolved,
            "tick": self.tick(resolved),
            "candles": {tf: self.candles(resolved, tf, n) for tf, n in counts.items()},
        }
