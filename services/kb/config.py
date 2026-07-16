"""Settings for the knowledge-base service. All values overridable via .env (prefix KB_)."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="KB_",
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    vault_path: Path = Path(r"D:\Gerchik Brain\GERCHIK BRAIN")
    data_dir: Path = PROJECT_ROOT / "data"

    ollama_host: str = "http://127.0.0.1:11434"
    embed_model: str = "bge-m3"
    embed_dim: int = 1024
    embed_batch: int = 16

    chunk_max_chars: int = 1800
    chunk_overlap_chars: int = 200
    # Sections shorter than this are dropped (unless the whole note is that small)
    chunk_min_chars: int = 80

    # Directory names anywhere in the vault whose contents are not knowledge
    exclude_dirs: tuple[str, ...] = (".obsidian", ".git", ".trash", ".smart-env", "copilot")

    api_host: str = "127.0.0.1"
    api_port: int = 8010

    @property
    def db_path(self) -> Path:
        return self.data_dir / "kb"

    @property
    def manifest_path(self) -> Path:
        return self.data_dir / "kb-manifest.json"


def get_settings() -> Settings:
    return Settings()
