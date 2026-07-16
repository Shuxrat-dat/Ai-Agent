"""Single place where the service graph is assembled from Settings —
CLI, HTTP API and future consumers (Telegram bot) must not duplicate this wiring."""

from .config import Settings, get_settings
from .embedder import OllamaEmbedder
from .search import SearchService
from .store import KBStore


def build_components(settings: Settings | None = None) -> tuple[Settings, KBStore, OllamaEmbedder]:
    settings = settings or get_settings()
    store = KBStore(settings.db_path, settings.embed_dim)
    embedder = OllamaEmbedder(settings.ollama_host, settings.embed_model, settings.embed_batch)
    return settings, store, embedder


def build_search_service(
    settings: Settings | None = None,
) -> tuple[Settings, KBStore, SearchService]:
    settings, store, embedder = build_components(settings)
    return settings, store, SearchService(settings, store, embedder)
