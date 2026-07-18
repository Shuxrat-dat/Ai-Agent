"""Детерминированный разбор русских команд управления графиком MT5 (фаза 2).

Быстрый путь без LLM: покрывает частые формулировки рисования и навигации, легко
тестируется и не тратит токены. LLM-fallback для редких формулировок подключается
позже через parse(..., llm_parser=...)."""

import re

from .commands import ChartCommand, Command, DrawCommand, ObjectCommand, TradeCommand

_NUM = r"(\d[\d  ]*(?:[.,]\d+)?)"

TIMEFRAMES = {
    "m15": "M15", "м15": "M15", "15 минут": "M15", "15м": "M15", "15 мин": "M15",
    "h1": "H1", "н1": "H1", "час": "H1", "часовой": "H1", "1 час": "H1",
    "h4": "H4", "н4": "H4", "4 часа": "H4", "4х": "H4",
    "d1": "D1", "д1": "D1", "день": "D1", "дневной": "D1", "daily": "D1", "дейли": "D1",
}
SYMBOL_ALIASES = {
    "золото": "XAUUSD", "голд": "XAUUSD", "gold": "XAUUSD", "xauusd": "XAUUSD",
    "евро": "EURUSD", "eurusd": "EURUSD", "фунт": "GBPUSD", "gbpusd": "GBPUSD",
    "биток": "BTCUSD", "битка": "BTCUSD", "btcusd": "BTCUSD", "биткоин": "BTCUSD",
    "наздак": "NDX100", "насдак": "NDX100", "ndx100": "NDX100", "nq": "NDX100",
}
ZONE_WORDS = {
    "order block": "order_block", "ордер блок": "order_block", "орлочек": "order_block",
    "fvg": "fvg", "фвг": "fvg", "имбаланс": "fvg", "имбланс": "fvg",
    "ликвидность": "liquidity", "ликвидности": "liquidity",
    "supply": "supply", "предложение": "supply", "накопление": "demand",
    "demand": "demand", "спрос": "demand", "распределение": "supply",
}


def _num(raw: str) -> float:
    return float(raw.replace(" ", "").replace(" ", "").replace(",", "."))


def _normalize_numbers(t: str) -> str:
    """Числительные словами → цифры: «4 тысячи» → «4000», «4.5 тысячи» → «4500».
    Голосовой ввод часто даёт «на 4 тысячи» вместо «4000»."""
    def repl(m):
        value = float(m.group(1).replace(" ", "").replace(",", "."))
        return str(int(round(value * 1000)))

    return re.sub(rf"{_NUM}\s*тысяч\w*", repl, t)


def parse(text: str, llm_parser=None) -> Command | None:
    """Текст → Command или None (не команда — тогда это обычный вопрос к RAG)."""
    t = _normalize_numbers(text.strip().lower())

    # --- манипуляции с последним объектом (до общего удаления) ---
    if re.search(r"последн|крайн", t):
        if re.search(r"удал|убер|сотр", t):
            return ObjectCommand(action="delete", target="last")
        color = _match_color(t)
        if color and re.search(r"покрас|перекрас|цвет|сделай", t):
            return ObjectCommand(action="set_color", target="last", color=color)
    if re.search(r"продли|удлини|растяни", t):
        return ObjectCommand(action="extend", target="last")

    # --- торговые команды (исполнение за гейтами: демо-счёт + подтверждение) ---
    if re.search(r"безубыт|\bв бу\b", t):
        return TradeCommand(action="break_even", symbol=_symbol_in(t))
    m = re.search(rf"(?:стоп|стоплосс|sl).{{0,20}}?(?:на|до|в)\s*{_NUM}", t)
    if m and re.search(r"передвин|перенес|подвинь|постав|измен|подтян", t):
        return TradeCommand(action="modify_sl", price=_num(m.group(1)), symbol=_symbol_in(t))
    m = re.search(rf"(?:тейк|тэйк|профит|tp).{{0,20}}?(?:на|до|в)\s*{_NUM}", t)
    if m:
        return TradeCommand(action="modify_tp", price=_num(m.group(1)), symbol=_symbol_in(t))
    if re.search(r"\bкупи\b|\bпокупай\b", t):
        return _trade("market_buy", t)
    if re.search(r"\bпродай\b|\bпродавай\b", t):
        return _trade("market_sell", t)
    if re.search(r"\bзакрой\b|\bзакрыть\b", t):
        if re.search(r"\bвсе\b|всё|всех", t):
            return TradeCommand(action="close_all")
        if re.search(r"половин", t):
            return TradeCommand(action="close_half", symbol=_symbol_in(t))
        return TradeCommand(action="close", symbol=_symbol_in(t))

    # --- удаление / очистка ---
    if re.search(r"удал|убер|очист|сотр", t):
        if re.search(r"\bвсе\b|всё|все рисун|всю разметк|все объект", t):
            if re.search(r"лини|трендов", t):
                kind = "trendline" if "трендов" in t else "hline"
                return ObjectCommand(action="delete_kind", object_kind=kind)
            return ObjectCommand(action="delete_all")
        if re.search(r"трендов", t):
            return ObjectCommand(action="delete_kind", object_kind="trendline")
        if re.search(r"горизонт|уровн|лини", t):
            return ObjectCommand(action="delete_kind", object_kind="hline")

    # --- скриншот ---
    if re.search(r"скрин|снимок|сфоткай|сфотографируй", t):
        return ChartCommand(action="screenshot")

    # --- навигация: таймфрейм ---
    if re.search(r"таймфрейм|переключ|поставь|смени", t) or re.search(r"на \w+ ?(минут|час)", t):
        for word, tf in sorted(TIMEFRAMES.items(), key=lambda kv: -len(kv[0])):
            if word in t and not _looks_like_symbol_switch(t):
                return ChartCommand(action="change_timeframe", timeframe=tf)

    # --- навигация: символ ---
    # Явные триггеры → всегда смена символа (даже неизвестный тикер).
    m = re.search(r"(?:открой|переключись на|переключи на|смени символ на|символ)\s+([a-zа-я0-9]+)", t)
    if m:
        token = m.group(1)
        return ChartCommand(action="change_symbol", symbol=SYMBOL_ALIASES.get(token, token.upper()))
    # «покажи X» — символ ТОЛЬКО если X это известный тикер, иначе X может быть зоной
    # («покажи ликвидность» — это рисование, а не смена символа).
    m = re.search(r"покажи\s+([a-zа-я0-9]+)", t)
    if m and m.group(1) in SYMBOL_ALIASES:
        return ChartCommand(action="change_symbol", symbol=SYMBOL_ALIASES[m.group(1)])

    # --- зум / скролл ---
    if re.search(r"приблиз|увеличь|зум", t):
        return ChartCommand(action="zoom_in")
    if re.search(r"отдали|уменьш", t):
        return ChartCommand(action="zoom_out")
    if re.search(r"прокрут|листни|сдвинь", t):
        return ChartCommand(action="scroll_left" if "лев" in t else "scroll_right")

    # --- рисование зон (OB/FVG/ликвидность/...) ---
    if re.search(r"отметь|выдели|нарисуй|покаж", t):
        for word, zone in sorted(ZONE_WORDS.items(), key=lambda kv: -len(kv[0])):
            if word in t:
                return DrawCommand(object_type=zone)

    # --- трендовая от X до Y ---
    m = re.search(rf"трендов\w*.*?{_NUM}.*?(?:до|к|на)\s*{_NUM}", t)
    if m:
        return DrawCommand(object_type="trendline", price=_num(m.group(1)), price2=_num(m.group(2)))

    # --- фибо от X до Y ---
    m = re.search(rf"фиб\w*.*?{_NUM}.*?(?:до|к)\s*{_NUM}", t)
    if m:
        return DrawCommand(object_type="fib", price=_num(m.group(1)), price2=_num(m.group(2)))

    # --- относительные уровни (только с явным глаголом рисования, чтобы не путать
    # команду «нарисуй поддержку» с вопросом «какие уровни поддержки важны?») ---
    if _has_draw_verb(t):
        if re.search(r"поддержк", t):
            return DrawCommand(object_type="hline", relative="support_below")
        if re.search(r"сопротивлен", t):
            return DrawCommand(object_type="hline", relative="resistance_above")
        if re.search(r"(хай|максимум).*вчера|вчерашн\w* (хай|максимум)", t):
            return DrawCommand(object_type="hline", relative="prev_day_high")
        if re.search(r"(лоу|минимум).*вчера|вчерашн\w* (лоу|минимум)", t):
            return DrawCommand(object_type="hline", relative="prev_day_low")
        if re.search(r"(хай|максимум).*дн", t) or re.search(r"дневн\w* (хай|максимум)", t):
            return DrawCommand(object_type="hline", relative="today_high")
        if re.search(r"(лоу|минимум).*дн", t):
            return DrawCommand(object_type="hline", relative="today_low")

    # --- горизонтальная линия / уровень на цене ---
    m = re.search(rf"(?:лини|уровен|отметь|проведи|нарисуй|поставь)\w*.*?{_NUM}", t)
    if m and re.search(r"лини|уровен|отметь|проведи|нарисуй|поставь", t):
        return DrawCommand(object_type="hline", price=_num(m.group(1)))

    # --- LLM-fallback для нераспознанного ---
    if llm_parser is not None:
        return llm_parser(text)
    return None


def _looks_like_symbol_switch(t: str) -> bool:
    return bool(re.search(r"(?:открой|символ на|смени символ)", t))


def _has_draw_verb(t: str) -> bool:
    return bool(re.search(r"нарисуй|проведи|отметь|начерти|добав|поставь|покажи|выдели", t))


COLOR_WORDS = {
    "красн": "clrRed", "зелён": "clrLimeGreen", "зелен": "clrLimeGreen",
    "син": "clrDodgerBlue", "голуб": "clrDodgerBlue", "жёлт": "clrYellow",
    "желт": "clrYellow", "оранж": "clrOrange", "бел": "clrWhite",
    "фиолет": "clrMediumPurple", "сер": "clrGray", "чёрн": "clrBlack", "черн": "clrBlack",
}


def _match_color(t: str) -> str | None:
    for word, color in COLOR_WORDS.items():
        if word in t:
            return color
    return None


def _symbol_in(t: str) -> str | None:
    for word, symbol in SYMBOL_ALIASES.items():
        if word in t:
            return symbol
    m = re.search(r"\b([a-z]{6}|xauusd|eurusd|gbpusd|btcusd)\b", t)
    return m.group(1).upper() if m else None


def _trade(side: str, t: str) -> TradeCommand:
    risk = None
    m = re.search(r"риск\w*\s*(\d+(?:[.,]\d+)?)", t)
    if m:
        risk = float(m.group(1).replace(",", "."))
    return TradeCommand(action=side, symbol=_symbol_in(t), risk_pct=risk)
