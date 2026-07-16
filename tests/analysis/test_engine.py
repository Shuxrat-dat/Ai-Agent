from datetime import datetime

from services.analysis.engine import (
    _collect_numbers,
    _parse_llm_json,
    _template_report,
    _validate,
    validate_numbers,
)
from services.analysis.features import Features, Level, TrendState

WHITELIST = {4031.61, 4050.0, 4000.0, 28.5, 4012.35}


def test_validate_numbers_accepts_whitelisted_and_small_ints():
    text = "Цена 4031.61 у сопротивления 4050.0, 3 касания, сценарий 1."
    assert validate_numbers(text, WHITELIST) == []


def test_validate_numbers_rejects_invented():
    text = "Цель 4085.5, стоп 4029.9."
    problems = validate_numbers(text, WHITELIST)
    assert "4085.5" in problems and "4029.9" in problems


def test_validate_numbers_handles_comma_and_thousand_space():
    assert validate_numbers("уровень 4031,61", WHITELIST) == []
    assert validate_numbers("уровень 4 031.61", WHITELIST) == []


def test_parse_llm_json_extracts_object():
    raw = 'Вот ответ:\n{"bias": "long", "confidence": "средняя", "analysis": "т", "scenarios": [], "invalidation": 4000.0}\nконец'
    parsed = _parse_llm_json(raw)
    assert parsed and parsed["bias"] == "long"
    assert _parse_llm_json("никакого json") is None


def test_validate_rejects_bad_enum_and_foreign_invalidation():
    parsed = {
        "bias": "buy",
        "confidence": "78%",
        "analysis": "Цена 4031.61.",
        "scenarios": [],
        "invalidation": 3990.0,
    }
    problems = _validate(parsed, WHITELIST)
    joined = " ".join(problems)
    assert "bias" in joined and "confidence" in joined and "3990" in joined


def _feats() -> Features:
    lvl_s = Level(price=4000.0, zone=5.0, touches=3, kind="support", strength=1.0, timeframes=["D1"])
    lvl_r = Level(price=4050.0, zone=5.0, touches=2, kind="resistance", strength=0.7, timeframes=["H4"])
    return Features(
        symbol="XAUUSD",
        price=4031.61,
        atr_d1=28.5,
        atr_h1=6.2,
        trends=[
            TrendState("D1", "up", 4069.0, 3980.0),
            TrendState("H4", "up", 4040.0, 4010.0),
            TrendState("H1", "range", 4036.0, 4023.0),
            TrendState("M15", "up", 4032.0, 4029.0),
        ],
        levels=[lvl_s, lvl_r],
        nearest_support=lvl_s,
        nearest_resistance=lvl_r,
        round_levels=[4000.0, 4050.0],
        day_open=4062.65,
        prev_day_high=4069.04,
        prev_day_low=4022.96,
    )


def test_template_report_is_deterministic_and_honest():
    report = _template_report(_feats(), ["Уровни/Уровни.md"], "ollama/qwen3:8b")
    assert report.generated_by == "template"
    assert report.bias == "long"  # D1+H4+M15 up = +6
    assert report.confidence == "низкая"
    assert report.invalidation == 4000.0
    assert "Механическая сводка" in report.analysis


def test_collect_numbers_recurses():
    nums = _collect_numbers({"a": 1.5, "b": [{"c": 2}, 3.25], "d": "text", "e": True})
    assert nums == {1.5, 2.0, 3.25}
