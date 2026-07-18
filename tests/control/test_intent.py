from services.control.commands import ChartCommand, DrawCommand, ObjectCommand
from services.control.intent import parse


def test_draw_hline_on_price():
    c = parse("нарисуй уровень на 4100")
    assert isinstance(c, DrawCommand) and c.object_type == "hline" and c.price == 4100.0


def test_draw_line_variants():
    for text in ["проведи линию 4100", "поставь горизонтальную линию на 4100", "отметь уровень 4100"]:
        c = parse(text)
        assert isinstance(c, DrawCommand) and c.price == 4100.0


def test_trendline_from_to():
    c = parse("нарисуй трендовую от 4205 до 4158")
    assert isinstance(c, DrawCommand) and c.object_type == "trendline"
    assert c.price == 4205.0 and c.price2 == 4158.0


def test_zone_order_block_and_fvg():
    assert parse("отметь order block").object_type == "order_block"
    assert parse("выдели имбаланс").object_type == "fvg"
    assert parse("покажи ликвидность").object_type == "liquidity"


def test_relative_levels():
    assert parse("нарисуй поддержку ниже цены").relative == "support_below"
    assert parse("отметь сопротивление").relative == "resistance_above"
    assert parse("нарисуй максимум дня").relative == "today_high"
    assert parse("проведи вчерашний минимум").relative == "prev_day_low"


def test_change_timeframe():
    assert parse("переключи на H1").timeframe == "H1"
    assert parse("поставь дневной таймфрейм").timeframe == "D1"
    assert parse("смени на 15 минут").timeframe == "M15"


def test_change_symbol():
    assert parse("открой EURUSD").symbol == "EURUSD"
    assert parse("покажи золото").symbol == "XAUUSD"


def test_delete_commands():
    assert parse("удали все рисунки").action == "delete_all"
    c = parse("удали все трендовые")
    assert isinstance(c, ObjectCommand) and c.action == "delete_kind" and c.object_kind == "trendline"


def test_screenshot_and_zoom():
    assert parse("сделай скриншот").action == "screenshot"
    assert parse("приблизь график").action == "zoom_in"


def test_fib():
    c = parse("нарисуй фибо от 4200 до 4100")
    assert c.object_type == "fib" and c.price == 4200.0 and c.price2 == 4100.0


def test_thousands_word_number():
    assert parse("нарисуй уровень на 4 тысячи").price == 4000.0
    assert parse("проведи линию на 4.5 тысячи").price == 4500.0


def test_delete_last_object():
    c = parse("удали последний уровень")
    assert isinstance(c, ObjectCommand) and c.action == "delete" and c.target == "last"


def test_recolor_last_object():
    c = parse("покрась последнюю линию в красный")
    assert c.action == "set_color" and c.target == "last" and c.color == "clrRed"
    assert parse("сделай последнюю зелёной").color == "clrLimeGreen"


def test_extend_object():
    assert parse("продли трендовую").action == "extend"
    assert parse("удлини последнюю линию").action == "extend"


def test_delete_all_still_works_with_last_block():
    from services.control.commands import ObjectCommand as OC

    c = parse("удали все рисунки")
    assert isinstance(c, OC) and c.action == "delete_all"


def test_non_command_returns_none():
    assert parse("какие у меня правила риск-менеджмента?") is None
    assert parse("что такое зеркальный уровень") is None
