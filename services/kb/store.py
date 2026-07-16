"""LanceDB-backed chunk store.

Per-note replace = delete + add (two calls, single-writer design: в окне между ними
заметка кратко отсутствует в выдаче — это осознанный компромисс M1, не атомарность).
Hybrid (vector + FTS) search with observable fallback to pure vector search."""

import logging
import re

import lancedb
import pyarrow as pa

logger = logging.getLogger(__name__)

TABLE_NAME = "chunks"
_FOLDER_RE = re.compile(r"[\w\s\-.()]+")


def _esc(value: str) -> str:
    return value.replace("'", "''")


def _validate_folder(folder: str) -> None:
    if not _FOLDER_RE.fullmatch(folder):
        raise ValueError(f"Недопустимое имя папки: {folder!r}")


class KBStore:
    def __init__(self, db_path, dim: int):
        db_path.mkdir(parents=True, exist_ok=True)
        self._db = lancedb.connect(str(db_path))
        self._dim = dim
        self._table = None
        self._fts_state: bool | None = None  # None = не проверяли в этом процессе

    def _schema(self) -> pa.Schema:
        return pa.schema(
            [
                pa.field("id", pa.string()),
                pa.field("note_path", pa.string()),
                pa.field("title", pa.string()),
                pa.field("folder", pa.string()),
                pa.field("breadcrumb", pa.string()),
                pa.field("tags", pa.string()),
                pa.field("text", pa.string()),
                pa.field("mtime", pa.float64()),
                pa.field("vector", pa.list_(pa.float32(), self._dim)),
            ]
        )

    @property
    def table(self):
        if self._table is None:
            if TABLE_NAME in self._db.table_names():
                self._table = self._db.open_table(TABLE_NAME)
            else:
                self._table = self._db.create_table(TABLE_NAME, schema=self._schema())
        return self._table

    def reset(self) -> None:
        if TABLE_NAME in self._db.table_names():
            self._db.drop_table(TABLE_NAME)
        self._table = None
        self._fts_state = None

    def delete_note(self, note_path: str) -> None:
        self.table.delete(f"note_path = '{_esc(note_path)}'")

    def add_chunks(self, records: list[dict]) -> None:
        if records:
            self.table.add(records)

    def rebuild_fts(self) -> bool:
        """(Re)build the full-text index. Russian stemming when supported; returns success."""
        attempts = (
            dict(use_tantivy=False, language="Russian", stem=True, remove_stop_words=True),
            dict(use_tantivy=False),
            {},
        )
        for kwargs in attempts:
            try:
                self.table.create_fts_index("text", replace=True, **kwargs)
                self._fts_state = True
                return True
            except TypeError:
                continue  # older lancedb: unknown kwarg — try a simpler signature
            except Exception as exc:
                logger.warning("Не удалось построить FTS-индекс: %s", exc)
                break
        self._fts_state = False
        return False

    def _fts_available(self) -> bool:
        """Authoritative check, cached per process: does a text index exist?"""
        if self._fts_state is None:
            try:
                self._fts_state = any(
                    "text" in (getattr(idx, "columns", None) or [])
                    for idx in self.table.list_indices()
                )
            except Exception as exc:
                logger.warning("list_indices() недоступен (%s) — поиск чисто векторный", exc)
                self._fts_state = False
        return self._fts_state

    def search(
        self,
        vector: list[float],
        query_text: str | None = None,
        k: int = 8,
        folder: str | None = None,
    ) -> list[dict]:
        if folder:
            _validate_folder(folder)
        where = f"folder = '{_esc(folder)}'" if folder else None

        if query_text and self._fts_available():
            try:
                query = self.table.search(query_type="hybrid").vector(vector).text(query_text)
                if where:
                    query = query.where(where)
                return query.limit(k).to_list()
            except Exception as exc:
                # Index exists but the query failed — degrade loudly, not silently.
                logger.warning("Гибридный поиск упал (%s) — векторный fallback", exc)

        query = self.table.search(vector)
        if where:
            query = query.where(where)
        return query.limit(k).to_list()

    def count(self) -> int:
        return self.table.count_rows()

    def folders(self) -> dict[str, int]:
        rows = self.table.to_arrow().column("folder").to_pylist()
        out: dict[str, int] = {}
        for name in rows:
            out[name or "(корень)"] = out.get(name or "(корень)", 0) + 1
        return dict(sorted(out.items(), key=lambda kv: -kv[1]))
