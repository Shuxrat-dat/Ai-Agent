"""Vault scanner: cheap stat-based enumeration + on-demand reads with content hashes."""

import hashlib
from dataclasses import dataclass
from pathlib import Path

from .models import RawNote


@dataclass
class NoteMeta:
    rel_path: str  # posix-style path relative to the vault root
    abs_path: Path
    mtime: float


def is_excluded(dir_parts: tuple[str, ...], exclude_dirs) -> bool:
    excluded = set(exclude_dirs)
    return any(part in excluded or part.startswith(".") for part in dir_parts)


def scan_vault(vault_path: Path, exclude_dirs: tuple[str, ...]) -> list[NoteMeta]:
    """Enumerate markdown notes without reading их содержимое (stat only)."""
    if not vault_path.is_dir():
        raise FileNotFoundError(f"Vault не найден: {vault_path}")

    metas: list[NoteMeta] = []
    for path in sorted(vault_path.rglob("*.md")):
        rel = path.relative_to(vault_path)
        if is_excluded(rel.parts[:-1], exclude_dirs):
            continue
        try:
            mtime = path.stat().st_mtime
        except OSError:
            continue
        metas.append(NoteMeta(rel_path=rel.as_posix(), abs_path=path, mtime=mtime))
    return metas


def read_note(meta: NoteMeta) -> RawNote | None:
    """Read one note. Returns None when the file is temporarily unreadable
    (e.g. locked by Obsidian mid-save) — the caller must treat that as
    "skip this run", never as "the note was deleted"."""
    try:
        content = meta.abs_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
    return RawNote(
        rel_path=meta.rel_path, content=content, mtime=meta.mtime, content_hash=digest
    )


def iter_notes(
    vault_path: Path, exclude_dirs: tuple[str, ...]
) -> tuple[list[RawNote], list[str]]:
    """Convenience full read of the vault. Returns (notes, skipped_rel_paths)."""
    notes: list[RawNote] = []
    skipped: list[str] = []
    for meta in scan_vault(vault_path, exclude_dirs):
        raw = read_note(meta)
        if raw is None:
            skipped.append(meta.rel_path)
        else:
            notes.append(raw)
    return notes, skipped
