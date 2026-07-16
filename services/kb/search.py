"""Search facade: embed the query, run hybrid search, shape results for CLI/API/bots."""

import textwrap

from .config import Settings
from .embedder import OllamaEmbedder
from .store import KBStore


class SearchService:
    def __init__(self, settings: Settings, store: KBStore, embedder: OllamaEmbedder):
        self.settings = settings
        self.store = store
        self.embedder = embedder

    def query(self, text: str, k: int = 8, folder: str | None = None) -> list[dict]:
        vector = self.embedder.embed_query(text)
        rows = self.store.search(vector, query_text=text, k=k, folder=folder)
        return [self._format(row) for row in rows]

    @staticmethod
    def _format(row: dict) -> dict:
        score = row.get("_relevance_score")
        if score is None:
            distance = row.get("_distance")
            score = 1.0 / (1.0 + distance) if distance is not None else None
        snippet = textwrap.shorten(row["text"].replace("\n", " "), width=300, placeholder="…")
        return {
            "score": round(float(score), 4) if score is not None else None,
            "note_path": row["note_path"],
            "title": row["title"],
            "folder": row["folder"],
            "breadcrumb": row["breadcrumb"],
            "tags": row.get("tags", ""),
            "snippet": snippet,
            "text": row["text"],
        }
