"""Incremental indexer: stat fast-path → manifest diff → parse/chunk/embed → store.

Crash-resilience: the manifest is persisted after every indexed note, so a killed
process re-embeds at most the note that was in flight. A note whose file is
temporarily unreadable is skipped for the run — never treated as deleted."""

import json
import os
import time
from dataclasses import asdict, dataclass
from typing import Callable

from .chunker import chunk_note
from .config import Settings
from .embedder import OllamaEmbedder
from .models import Chunk
from .parser import parse_note
from .store import KBStore
from .vault import read_note, scan_vault


@dataclass
class IndexReport:
    added: int = 0
    updated: int = 0
    deleted: int = 0
    unchanged: int = 0
    skipped: int = 0
    chunks: int = 0
    seconds: float = 0.0
    fts_ok: bool = True

    @property
    def changed(self) -> bool:
        return bool(self.added or self.updated or self.deleted)


class Indexer:
    def __init__(self, settings: Settings, store: KBStore, embedder: OllamaEmbedder):
        self.settings = settings
        self.store = store
        self.embedder = embedder

    def run(self, full: bool = False, on_note: Callable[[str], None] | None = None) -> IndexReport:
        started = time.time()
        self.embedder.ensure_ready()

        if full:
            self.store.reset()

        metas = scan_vault(self.settings.vault_path, self.settings.exclude_dirs)
        manifest: dict[str, dict] = {} if full else self._load_manifest()
        report = IndexReport()
        manifest_dirty = False

        for meta in metas:
            previous = manifest.get(meta.rel_path)
            # Fast path: same mtime as last run — don't even read the file.
            if previous and previous.get("mtime") == meta.mtime:
                report.unchanged += 1
                continue

            raw = read_note(meta)
            if raw is None:
                report.skipped += 1
                continue

            if previous and previous.get("hash") == raw.content_hash:
                # Touched but identical content: refresh mtime for the fast path.
                previous["mtime"] = raw.mtime
                manifest_dirty = True
                report.unchanged += 1
                continue

            if on_note:
                on_note(meta.rel_path)

            parsed = parse_note(raw)
            chunks = chunk_note(
                parsed,
                max_chars=self.settings.chunk_max_chars,
                overlap=self.settings.chunk_overlap_chars,
                min_chars=self.settings.chunk_min_chars,
            )
            vectors = self.embedder.embed_texts([c.embed_input() for c in chunks]) if chunks else []

            self.store.delete_note(raw.rel_path)
            self.store.add_chunks([_record(c, v) for c, v in zip(chunks, vectors)])

            manifest[raw.rel_path] = {
                "hash": raw.content_hash,
                "mtime": raw.mtime,
                "chunks": len(chunks),
            }
            self._save_manifest(manifest)
            manifest_dirty = False

            report.chunks += len(chunks)
            if previous:
                report.updated += 1
            else:
                report.added += 1

        # Deletion detection uses the stat scan (metas), not successful reads:
        # an unreadable note is present on disk and must not be deleted.
        present = {m.rel_path for m in metas}
        for gone in [p for p in list(manifest) if p not in present]:
            self.store.delete_note(gone)
            del manifest[gone]
            report.deleted += 1
            manifest_dirty = True

        if manifest_dirty:
            self._save_manifest(manifest)

        if report.changed or full:
            report.fts_ok = self.store.rebuild_fts()

        report.seconds = time.time() - started
        return report

    def _load_manifest(self) -> dict[str, dict]:
        try:
            return json.loads(self.settings.manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _save_manifest(self, manifest: dict[str, dict]) -> None:
        path = self.settings.manifest_path
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, path)


def _record(chunk: Chunk, vector: list[float]) -> dict:
    return {**asdict(chunk), "vector": vector}
