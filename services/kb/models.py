"""Data types shared across the knowledge-base pipeline."""

from dataclasses import dataclass


@dataclass
class RawNote:
    rel_path: str  # posix-style path relative to the vault root
    content: str
    mtime: float
    content_hash: str


@dataclass
class Section:
    breadcrumb: str  # heading path, e.g. "Уровни > Зеркальные уровни"
    text: str


@dataclass
class ParsedNote:
    rel_path: str
    title: str
    folder: str  # top-level vault folder = category ("" for vault root)
    tags: list[str]
    # Wiki-link targets. Пока не участвуют в поиске — задел под граф знаний (M5),
    # vault активно использует [[связи]] (knowledge_map.md).
    links: list[str]
    sections: list[Section]
    mtime: float
    content_hash: str


@dataclass
class Chunk:
    id: str
    note_path: str
    title: str
    folder: str
    breadcrumb: str
    tags: str  # space-joined for storage/filtering
    text: str
    mtime: float

    def embed_input(self) -> str:
        """Text sent to the embedder: a location header improves retrieval of short chunks."""
        header = " / ".join(x for x in (self.folder, self.title, self.breadcrumb) if x)
        return f"{header}\n{self.text}" if header else self.text
