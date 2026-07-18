"""Конфиг Platform Control Engine. Исполнение сделок ВЫКЛЮЧЕНО по умолчанию и требует
двух явных опт-инов (enable_trading + отключение prop_account_mode) плюс демо-терминала."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

from .safety import ControlPolicy

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class ControlSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="CONTROL_",
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Мастер-выключатель торгового адаптера. False → адаптер без торговых возможностей,
    # сделки отклоняются на уровне capability. Ставить True осознанно и только на демо.
    enable_trading: bool = False
    # Дополнительный блок: на проп-счёте сделки запрещены (правила проп-фирм).
    prop_account_mode: bool = True
    trusted_mode: bool = False
    max_lot: float = 0.5
    max_risk_pct: float = 1.0
    symbol_allowlist: str = "XAUUSD"

    def allowlist(self) -> tuple[str, ...]:
        return tuple(s.strip().upper() for s in self.symbol_allowlist.split(",") if s.strip())

    def to_policy(self) -> ControlPolicy:
        return ControlPolicy(
            trusted_mode=self.trusted_mode,
            prop_account_mode=self.prop_account_mode,
            max_lot=self.max_lot,
            max_risk_pct=self.max_risk_pct,
            symbol_allowlist=self.allowlist(),
        )


def build_operator(log_dir: Path):
    """Единая сборка ControlOperator: выбирает торговый или только-рисующий адаптер
    по настройкам. Используется и мозгом, и ботом."""
    from .operator import ControlOperator

    settings = ControlSettings()
    if settings.enable_trading:
        from .adapters.mt5_trade_adapter import MT5TradeAdapter

        adapter = MT5TradeAdapter()
    else:
        from .adapters.mt5_drawing_adapter import MT5DrawingAdapter

        adapter = MT5DrawingAdapter()
    return ControlOperator(adapter, settings.to_policy(), log_dir=log_dir)
