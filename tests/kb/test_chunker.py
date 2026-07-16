from services.kb.chunker import chunk_note, split_text
from services.kb.models import ParsedNote, Section


def _note(sections: list[Section]) -> ParsedNote:
    return ParsedNote(
        rel_path="Уровни/Тест.md",
        title="Тест",
        folder="Уровни",
        tags=["уровни"],
        links=[],
        sections=sections,
        mtime=0.0,
        content_hash="x",
    )


def test_small_note_single_chunk():
    chunks = chunk_note(_note([Section("Тест", "Достаточно длинный текст заметки про уровни и их отбор на дневном графике.")]))
    assert len(chunks) == 1
    assert chunks[0].id == "Уровни/Тест.md#0000"
    assert chunks[0].folder == "Уровни"


def test_tiny_sections_dropped_but_tiny_note_kept():
    long = "Длинный осмысленный раздел про правила работы с уровнями. " * 5
    chunks = chunk_note(_note([Section("A", "Ок."), Section("B", long)]), min_chars=80)
    assert all(len(c.text) >= 80 for c in chunks)

    only_tiny = chunk_note(_note([Section("A", "Ок.")]), min_chars=80)
    assert len(only_tiny) == 1  # a tiny note is still kept


def test_split_respects_max_chars():
    text = "\n\n".join(f"Абзац номер {i}. " + "слово " * 40 for i in range(20))
    pieces = split_text(text, max_chars=500, overlap=100)
    assert len(pieces) > 1
    assert all(len(p) <= 500 for p in pieces)


def test_hard_split_of_giant_paragraph_has_overlap():
    text = "х" * 2000
    pieces = split_text(text, max_chars=500, overlap=100)
    assert all(len(p) <= 500 for p in pieces)
    assert pieces[0][-100:] == pieces[1][:100]


def test_embed_input_contains_location_header():
    chunks = chunk_note(_note([Section("Отбор", "Правила отбора уровней по методологии.")]))
    header = chunks[0].embed_input().splitlines()[0]
    assert "Уровни" in header and "Тест" in header and "Отбор" in header
