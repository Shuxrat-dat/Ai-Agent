"""Heading-aware chunking: one section = one chunk, oversized sections split by paragraphs."""

import re

from .models import Chunk, ParsedNote


def chunk_note(
    note: ParsedNote,
    max_chars: int = 1800,
    overlap: int = 200,
    min_chars: int = 80,
) -> list[Chunk]:
    pieces: list[tuple[str, str]] = []  # (breadcrumb, text)
    for section in note.sections:
        for piece in split_text(section.text, max_chars, overlap):
            pieces.append((section.breadcrumb, piece))

    kept = [(b, t) for b, t in pieces if len(t) >= min_chars]
    if not kept and pieces:  # a tiny note is still knowledge — keep it whole
        kept = pieces

    return [
        Chunk(
            id=f"{note.rel_path}#{i:04d}",
            note_path=note.rel_path,
            title=note.title,
            folder=note.folder,
            breadcrumb=breadcrumb,
            tags=" ".join(note.tags),
            text=text,
            mtime=note.mtime,
        )
        for i, (breadcrumb, text) in enumerate(kept)
    ]


def split_text(text: str, max_chars: int, overlap: int) -> list[str]:
    if len(text) <= max_chars:
        return [text]

    out: list[str] = []
    current = ""
    for para in re.split(r"\n{2,}", text):
        if len(para) > max_chars:
            if current:
                out.append(current)
                current = ""
            out.extend(_hard_split(para, max_chars, overlap))
        elif current and len(current) + len(para) + 2 > max_chars:
            out.append(current)
            current = para
        else:
            current = f"{current}\n\n{para}" if current else para
    if current:
        out.append(current)
    return out


def _hard_split(text: str, max_chars: int, overlap: int) -> list[str]:
    step = max(1, max_chars - overlap)
    return [text[i : i + max_chars] for i in range(0, len(text), step)]
