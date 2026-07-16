"""Файловый мост Python↔MQL5-советник.

Почему файлы, а не сокет: MQL5 умеет только ИСХОДЯЩИЕ сокеты (клиент), слушать не может;
файловая очередь в общей папке MT5 (Common\\Files) надёжна на одной машине и требует лишь
включённого «Algo Trading», без разрешений на сокеты/WebRequest.

Протокол: Python атомарно кладёт <id>.req (JSON), советник исполняет и кладёт <id>.res;
Python ждёт <id>.res, читает, удаляет оба файла."""

import json
import os
import time
import uuid
from pathlib import Path

BRIDGE_SUBDIR = "platform_bridge"


class BridgeError(RuntimeError):
    pass


def default_common_files_dir() -> Path:
    """Общая песочница файлов MT5: <commondata_path>\\Files. Определяется через терминал."""
    import MetaTrader5 as mt5

    if not mt5.initialize():
        raise BridgeError(f"MT5 не инициализирован: {mt5.last_error()}")
    info = mt5.terminal_info()
    mt5.shutdown()
    common = getattr(info, "commondata_path", "") if info else ""
    if not common:
        raise BridgeError("Не удалось определить общую папку MT5 (commondata_path).")
    return Path(common) / "Files"


class MT5Bridge:
    def __init__(self, common_files_dir: Path | None = None, timeout: float = 8.0):
        # Папку разрешаем лениво (первый запрос), чтобы конструктор не требовал
        # запущенного MT5 — бот должен стартовать даже при выключенном терминале.
        self._base = common_files_dir
        self._dir = None
        self._in = None
        self._out = None
        self._timeout = timeout

    def _ensure_dirs(self) -> None:
        if self._in is not None:
            return
        base = self._base or default_common_files_dir()
        self._dir = base / BRIDGE_SUBDIR
        self._in = self._dir / "in"
        self._out = self._dir / "out"
        for d in (self._in, self._out):
            d.mkdir(parents=True, exist_ok=True)

    def is_bridge_alive(self, probe_timeout: float = 3.0) -> bool:
        try:
            self.request("ping", {}, timeout=probe_timeout)
            return True
        except BridgeError:
            return False

    def request(self, op: str, params: dict, timeout: float | None = None) -> dict:
        self._ensure_dirs()
        req_id = uuid.uuid4().hex[:12]
        payload = {"id": req_id, "op": op, "params": params}
        req_path = self._in / f"{req_id}.req"
        tmp = self._in / f"{req_id}.req.tmp"
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, req_path)  # атомарная публикация: советник не прочитает полуфайл

        res_path = self._out / f"{req_id}.res"
        deadline = time.time() + (timeout or self._timeout)
        while time.time() < deadline:
            if res_path.exists():
                try:
                    data = json.loads(res_path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    time.sleep(0.05)
                    continue
                res_path.unlink(missing_ok=True)
                req_path.unlink(missing_ok=True)
                if not data.get("ok", False):
                    raise BridgeError(data.get("error", "советник вернул ошибку"))
                return data.get("data", {})
            time.sleep(0.05)

        req_path.unlink(missing_ok=True)
        raise BridgeError(
            "Советник PlatformBridge не ответил. Проверьте: EA прикреплён к графику, "
            "включён «Algo Trading» (зелёная кнопка), в терминале нет ошибок компиляции."
        )
