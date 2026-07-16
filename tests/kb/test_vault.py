from services.kb.vault import is_excluded, iter_notes, scan_vault

EXCLUDE = (".obsidian", ".git", ".trash", "copilot")


def test_scan_reads_utf8_and_excludes_service_dirs(tmp_path):
    (tmp_path / "Уровни").mkdir()
    (tmp_path / "Уровни" / "Отбор.md").write_text("# Отбор уровней\n\nТекст.", encoding="utf-8")
    (tmp_path / ".obsidian").mkdir()
    (tmp_path / ".obsidian" / "workspace.md").write_text("x", encoding="utf-8")
    (tmp_path / "copilot").mkdir()
    (tmp_path / "copilot" / "chat.md").write_text("x", encoding="utf-8")

    notes, skipped = iter_notes(tmp_path, EXCLUDE)
    assert [n.rel_path for n in notes] == ["Уровни/Отбор.md"]
    assert skipped == []
    assert "Отбор уровней" in notes[0].content


def test_hash_stable_and_changes_with_content(tmp_path):
    f = tmp_path / "a.md"
    f.write_text("один", encoding="utf-8")
    h1 = iter_notes(tmp_path, EXCLUDE)[0][0].content_hash
    h2 = iter_notes(tmp_path, EXCLUDE)[0][0].content_hash
    f.write_text("два", encoding="utf-8")
    h3 = iter_notes(tmp_path, EXCLUDE)[0][0].content_hash
    assert h1 == h2 != h3


def test_scan_is_stat_only_and_matches_read(tmp_path):
    (tmp_path / "a.md").write_text("содержимое", encoding="utf-8")
    metas = scan_vault(tmp_path, EXCLUDE)
    assert [m.rel_path for m in metas] == ["a.md"]
    assert metas[0].mtime > 0


def test_is_excluded():
    assert is_excluded(("copilot",), EXCLUDE)
    assert is_excluded((".hidden", "x"), EXCLUDE)
    assert not is_excluded(("Уровни",), EXCLUDE)
    assert not is_excluded((), EXCLUDE)
