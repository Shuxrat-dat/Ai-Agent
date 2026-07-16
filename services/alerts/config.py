"""Settings for the proactive alerts monitor (env prefix ALERTS_)."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ALERTS_",
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    watchlist: str = "XAUUSD"  # через запятую
    interval_seconds: int = 300
    cooldown_minutes: int = 90
    # «подход к уровню» = расстояние до края зоны меньше этой доли ATR(H1)
    approach_atr_fraction: float = 0.5
    min_level_strength: float = 0.3
    # тик старше этого — рынок закрыт, алерты не шлём
    stale_tick_minutes: int = 10
    # озвучивать алерты голосовым сообщением вслед за графиком
    voice: bool = True

    data_dir: Path = PROJECT_ROOT / "data"

    def symbols(self) -> list[str]:
        return [s.strip().upper() for s in self.watchlist.split(",") if s.strip()]

    @property
    def state_path(self) -> Path:
        return self.data_dir / "alerts-state.json"


def get_settings() -> Settings:
    return Settings()
