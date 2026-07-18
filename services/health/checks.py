"""Проверки здоровья подсистем. Каждая устойчива к сбоям (никогда не бросает) и
возвращает HealthItem. Собираются в run_all()."""

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

STATUS_OK = "ok"
STATUS_WARN = "warn"
STATUS_FAIL = "fail"


@dataclass
class HealthItem:
    name: str
    status: str  # ok | warn | fail
    detail: str


def _base(model: str) -> str:
    return model.split(":")[0]


def check_ollama(host: str, required: tuple[str, ...]) -> HealthItem:
    try:
        import ollama

        available = {_base(m.model) for m in ollama.Client(host=host).list().models}
    except Exception as exc:  # noqa: BLE001
        return HealthItem("Ollama", STATUS_FAIL, f"недоступна: {exc}")
    missing = [m for m in required if _base(m) not in available]
    if missing:
        return HealthItem("Ollama", STATUS_WARN, f"нет моделей: {', '.join(missing)}")
    return HealthItem("Ollama", STATUS_OK, f"{len(available)} моделей, все нужные на месте")


def check_mt5(terminal_path: str = "") -> HealthItem:
    try:
        from services.md.client import MT5Client, MT5Error

        try:
            with MT5Client(terminal_path) as client:
                acc = client.account()
        except MT5Error as exc:
            return HealthItem("MetaTrader 5", STATUS_FAIL, str(exc))
    except Exception as exc:  # noqa: BLE001
        return HealthItem("MetaTrader 5", STATUS_FAIL, f"ошибка: {exc}")
    return HealthItem(
        "MetaTrader 5", STATUS_OK,
        f"{acc.get('company', '?')} · счёт {acc.get('login')} ({acc.get('server')})",
    )


def check_bridge(terminal_path: str = "") -> HealthItem:
    try:
        from services.control.adapters.mt5_bridge import MT5Bridge

        alive = MT5Bridge(timeout=4.0).is_bridge_alive(probe_timeout=4.0)
    except Exception as exc:  # noqa: BLE001
        return HealthItem("Советник-мост", STATUS_FAIL, f"ошибка: {exc}")
    if alive:
        return HealthItem("Советник-мост", STATUS_OK, "PlatformBridge отвечает")
    return HealthItem(
        "Советник-мост", STATUS_WARN,
        "не отвечает (рисование не работает — проверьте EA и Algo Trading)",
    )


def check_kb() -> HealthItem:
    try:
        from services.kb.config import get_settings
        from services.kb.store import KBStore

        s = get_settings()
        count = KBStore(s.db_path, s.embed_dim).count()
    except Exception as exc:  # noqa: BLE001
        return HealthItem("База знаний", STATUS_FAIL, f"ошибка: {exc}")
    if count == 0:
        return HealthItem("База знаний", STATUS_WARN, "индекс пуст (нужна индексация)")
    return HealthItem("База знаний", STATUS_OK, f"{count} чанков в индексе")


def check_disk(path: str = "D:\\") -> HealthItem:
    try:
        usage = shutil.disk_usage(path)
    except Exception as exc:  # noqa: BLE001
        return HealthItem("Диск", STATUS_FAIL, f"ошибка: {exc}")
    free_gb = usage.free / 2**30
    status = STATUS_OK if free_gb > 10 else STATUS_WARN
    return HealthItem("Диск", status, f"{free_gb:.0f} ГБ свободно на {path}")


def check_tasks(names: tuple[str, ...]) -> list[HealthItem]:
    items: list[HealthItem] = []
    for name in names:
        items.append(_check_task(name))
    return items


def _check_task(name: str) -> HealthItem:
    try:
        out = subprocess.run(
            ["schtasks", "/query", "/tn", name, "/fo", "LIST"],
            capture_output=True, timeout=10,  # байты: декодируем сами (schtasks = OEM cp866)
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception as exc:  # noqa: BLE001
        return HealthItem(f"Задача {name}", STATUS_WARN, f"не проверить: {exc}")
    if out.returncode != 0:
        return HealthItem(f"Задача {name}", STATUS_WARN, "не зарегистрирована")
    state = _parse_task_state(out.stdout.decode("cp866", errors="replace"))
    running = state.lower() in ("running", "выполняется")
    status = STATUS_OK if running else STATUS_WARN
    label = "работает" if running else (state or "неизвестно")
    return HealthItem(f"Задача {name}", status, label)


def _parse_task_state(text: str) -> str:
    for line in text.splitlines():
        low = line.lower()
        if low.strip().startswith("status:") or low.strip().startswith("состояние:"):
            return line.split(":", 1)[1].strip()
    return ""


def run_all() -> list[HealthItem]:
    from services.md.config import get_settings as md_settings

    term = md_settings().terminal_path
    items = [
        check_ollama("http://127.0.0.1:11434", ("bge-m3", "qwen3:8b", "qwen2.5vl:7b")),
        check_mt5(term),
        check_bridge(term),
        check_kb(),
        check_disk("D:\\"),
    ]
    items += check_tasks(
        ("TradingAgent-Bot", "TradingAgent-KBWatch", "TradingAgent-Alerts", "TradingAgent-Jarvis")
    )
    return items
