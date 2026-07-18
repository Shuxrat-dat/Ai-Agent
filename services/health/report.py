"""Форматирование отчёта здоровья для CLI и Telegram."""

from .checks import STATUS_FAIL, STATUS_OK, STATUS_WARN, HealthItem

_EMOJI = {STATUS_OK: "✅", STATUS_WARN: "⚠️", STATUS_FAIL: "❌"}


def format_health(items: list[HealthItem]) -> str:
    fails = sum(1 for i in items if i.status == STATUS_FAIL)
    warns = sum(1 for i in items if i.status == STATUS_WARN)
    if fails:
        header = f"❌ Есть проблемы: {fails} критичных, {warns} предупреждений"
    elif warns:
        header = f"⚠️ Работает с оговорками: {warns} предупреждений"
    else:
        header = "✅ Все системы в норме"

    lines = [header, ""]
    for item in items:
        lines.append(f"{_EMOJI.get(item.status, '•')} {item.name}: {item.detail}")
    return "\n".join(lines)
