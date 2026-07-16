from services.kb.models import RawNote
from services.kb.parser import parse_note


def _raw(content: str, path: str = "Уровни/Зеркальные уровни.md") -> RawNote:
    return RawNote(rel_path=path, content=content, mtime=0.0, content_hash="x")


def test_frontmatter_and_inline_tags():
    note = parse_note(
        _raw("---\ntags: [уровни, трейдинг]\n---\nТекст про #зеркальный_уровень и #BOS.")
    )
    assert "уровни" in note.tags
    assert "трейдинг" in note.tags
    assert "BOS" in note.tags
    assert any(t.startswith("зеркальный") for t in note.tags)


def test_heading_is_not_a_tag():
    note = parse_note(_raw("# Заголовок\n\nОбычный текст без тегов."))
    assert note.tags == []


def test_wikilinks():
    note = parse_note(_raw("См. [[Риск-менеджмент]] и [[Сетапы Герчика/Лимитчик|лимитчик]]."))
    assert "Риск-менеджмент" in note.links
    assert "Сетапы Герчика/Лимитчик" in note.links


def test_folder_and_title():
    note = parse_note(_raw("Текст.", path="Психология/Тильт.md"))
    assert note.folder == "Психология"
    assert note.title == "Тильт"


def test_section_breadcrumbs():
    body = "# Уровни\n\nИнтро.\n\n## Отбор\n\nПравила отбора.\n\n## Работа\n\nКак работать."
    note = parse_note(_raw(body))
    crumbs = [s.breadcrumb for s in note.sections]
    assert crumbs == ["Уровни", "Уровни > Отбор", "Уровни > Работа"]


def test_heading_inside_code_fence_ignored():
    body = "Текст.\n\n```\n# не заголовок\n```\n\nЕщё текст."
    note = parse_note(_raw(body))
    assert len(note.sections) == 1
    assert "# не заголовок" in note.sections[0].text


def test_malformed_frontmatter_does_not_crash():
    note = parse_note(_raw("---\n: {broken yaml [\n---\nТело заметки."))
    assert "Тело заметки" in "".join(s.text for s in note.sections)
