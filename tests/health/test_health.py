from services.health.checks import (
    STATUS_FAIL,
    STATUS_OK,
    STATUS_WARN,
    HealthItem,
    _parse_task_state,
    check_disk,
)
from services.health.report import format_health


def test_disk_check_real_path():
    item = check_disk("C:\\")
    assert item.name == "Диск" and item.status in (STATUS_OK, STATUS_WARN)
    assert "ГБ свободно" in item.detail


def test_parse_task_state_ru_and_en():
    assert _parse_task_state("Status:  Running\n") == "Running"
    assert _parse_task_state("Состояние: Готово") == "Готово"
    assert _parse_task_state("no status here") == ""


def test_format_all_ok():
    items = [HealthItem("A", STATUS_OK, "ок"), HealthItem("B", STATUS_OK, "ок")]
    out = format_health(items)
    assert out.startswith("✅ Все системы в норме")
    assert "✅ A: ок" in out


def test_format_with_fail_and_warn():
    items = [
        HealthItem("A", STATUS_FAIL, "упало"),
        HealthItem("B", STATUS_WARN, "хм"),
        HealthItem("C", STATUS_OK, "ок"),
    ]
    out = format_health(items)
    assert out.startswith("❌ Есть проблемы: 1 критичных, 1 предупреждений")
    assert "❌ A: упало" in out and "⚠️ B: хм" in out and "✅ C: ок" in out


def test_format_only_warn():
    out = format_health([HealthItem("A", STATUS_WARN, "хм")])
    assert out.startswith("⚠️ Работает с оговорками")
