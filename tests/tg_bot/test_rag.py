from services.tg_bot.config import Settings
from services.tg_bot.rag import build_context, split_for_telegram


def _hit(path: str, text: str, breadcrumb: str = "") -> dict:
    return {"note_path": path, "breadcrumb": breadcrumb, "text": text}


def test_build_context_numbers_and_locations():
    ctx = build_context(
        [
            _hit("Уровни/Отбор.md", "Правила отбора.", "Уровни > Отбор"),
            _hit("Психология/Тильт.md", "Про тильт."),
        ]
    )
    assert "[1] Уровни/Отбор.md › Уровни > Отбор" in ctx
    assert "[2] Психология/Тильт.md" in ctx
    assert "Правила отбора." in ctx


def test_build_context_respects_budget():
    hits = [_hit(f"n{i}.md", "х" * 5000) for i in range(10)]
    ctx = build_context(hits, max_chars=12000)
    assert len(ctx) <= 12500  # блоки + разделители
    assert "[3]" not in ctx  # третий блок уже не влезает


def test_split_short_text_single_part():
    assert split_for_telegram("привет") == ["привет"]


def test_split_long_text_on_paragraphs():
    text = "\n\n".join(f"Абзац {i}. " + "слово " * 100 for i in range(20))
    parts = split_for_telegram(text, limit=1000)
    assert all(len(p) <= 1000 for p in parts)
    assert "".join(parts).replace("\n\n", "").replace(" ", "") == text.replace(
        "\n\n", ""
    ).replace(" ", "")


def test_split_giant_paragraph_hard():
    parts = split_for_telegram("х" * 9000, limit=4096)
    assert all(len(p) <= 4096 for p in parts)
    assert sum(len(p) for p in parts) == 9000


def test_sources_footer_unique_and_capped():
    from services.tg_bot.rag import _with_sources

    hits = [_hit("a.md", "x"), _hit("a.md", "y"), _hit("b.md", "z"), _hit("c.md", "w"), _hit("d.md", "v"), _hit("e.md", "u")]
    out = _with_sources("Ответ.", hits)
    assert out.startswith("Ответ.")
    assert "a.md, b.md, c.md, d.md" in out
    assert "e.md" not in out
    assert _with_sources("Ответ.", []) == "Ответ."


def test_think_block_stripped():
    from services.common.llm import _THINK_RE

    raw = "<think>внутренние рассуждения</think>\nОтвет по делу."
    assert _THINK_RE.sub("", raw).strip() == "Ответ по делу."


def test_allowed_ids_parsing():
    s = Settings(tg_allowed_user_ids=" 123, 456 ;789,,abc ")
    assert s.allowed_ids() == frozenset({123, 456, 789})
    assert Settings(tg_allowed_user_ids="").allowed_ids() == frozenset()


def test_allowed_ids_order_preserved_for_owner():
    # владелец — первый в .env, даже если его ID численно больше (ему идут алерты)
    s = Settings(tg_allowed_user_ids="7963312893,540284031")
    assert s.allowed_ids_ordered() == [7963312893, 540284031]
