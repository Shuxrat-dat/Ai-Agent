"""Settings for the market-data service (env prefix MD_)."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="MD_",
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Путь к terminal64.exe. Пусто = подключиться к запущенному/последнему терминалу.
    terminal_path: str = ""
    # Символы по умолчанию для snapshot-команд (переопределяется аргументами CLI)
    symbols: str = "XAUUSD,EURUSD"

    # Сколько баров тянуть в snapshot() на каждый таймфрейм
    snapshot_d1: int = 30
    snapshot_h4: int = 60
    snapshot_h1: int = 96
    snapshot_m15: int = 96


def get_settings() -> Settings:
    return Settings()
