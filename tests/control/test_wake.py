from services.control.wake import extract_command, has_wake_word


def test_wake_with_command():
    assert extract_command("Джарвис, нарисуй уровень на 4000") == "нарисуй уровень на 4000"
    assert extract_command("джарвис переключи на H1") == "переключи на H1"


def test_wake_variants_and_prefix():
    assert extract_command("эй Джарвис, открой золото") == "открой золото"
    assert extract_command("окей джарвес удали все линии") == "удали все линии"
    assert extract_command("Jarvis take screenshot") == "take screenshot"


def test_bare_wake_returns_empty_string():
    assert extract_command("Джарвис") == ""
    assert extract_command("джарвис!") == ""


def test_no_wake_returns_none():
    assert extract_command("нарисуй уровень на 4000") is None
    assert extract_command("какие у меня правила риска") is None
    assert not has_wake_word("просто разговор без активации")


def test_wake_in_middle_is_not_triggered():
    # активатор должен быть в начале, иначе ложные срабатывания
    assert extract_command("я вчера смотрел фильм про джарвиса") is None


def test_wants_vision():
    from services.control.vision import wants_vision

    assert wants_vision("что видишь на графике")
    assert wants_vision("посмотри на график и скажи")
    assert wants_vision("опиши график")
    assert not wants_vision("нарисуй уровень на 4000")
    assert not wants_vision("проанализируй золото")


def test_wants_analysis():
    from services.control.voice_operator import wants_analysis

    assert wants_analysis("проанализируй золото") == "XAUUSD"
    assert wants_analysis("сделай анализ EURUSD") == "EURUSD"
    assert wants_analysis("что по рынку") == "XAUUSD"
    assert wants_analysis("что происходит с наздаком") == "NDX100"
    assert wants_analysis("нарисуй уровень на 4000") is None
    assert wants_analysis("какие правила риска") is None
