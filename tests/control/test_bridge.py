"""Проверка файлового протокола моста через фейковый «советник» на Python —
без запущенного MT5. Доказывает, что Python-сторона рисования работает end-to-end;
реальные ObjectCreate проверяются только после установки EA в терминале."""

import json
import threading
import time

import pytest

from services.control.adapter import Capability
from services.control.adapters.mt5_bridge import BridgeError, MT5Bridge
from services.control.adapters.mt5_drawing_adapter import MT5DrawingAdapter
from services.control.commands import DrawCommand
from services.control.router import Router
from services.control.safety import ControlPolicy


class FakeEA:
    """Мимикрия советника: обрабатывает *.req → *.res, как PlatformBridge.mq5."""

    def __init__(self, common_dir):
        self._in = common_dir / "platform_bridge" / "in"
        self._out = common_dir / "platform_bridge" / "out"
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._thread.join(timeout=2)

    def _loop(self):
        while not self._stop.is_set():
            if self._in.exists():
                for req in self._in.glob("*.req"):
                    try:
                        payload = json.loads(req.read_text(encoding="utf-8"))
                    except (OSError, ValueError):
                        continue
                    req.unlink(missing_ok=True)
                    res = {"id": payload["id"], "ok": True, "error": "", "data": {"op": payload["op"]}}
                    (self._out / f"{payload['id']}.res").write_text(
                        json.dumps(res), encoding="utf-8"
                    )
            time.sleep(0.02)


@pytest.fixture()
def bridge(tmp_path):
    ea = FakeEA(tmp_path)
    ea.start()
    yield MT5Bridge(common_files_dir=tmp_path, timeout=3.0)
    ea.stop()


def test_bridge_roundtrip(bridge):
    data = bridge.request("draw_hline", {"price": 4100})
    assert data["op"] == "draw_hline"


def test_bridge_ping_alive(bridge):
    assert bridge.is_bridge_alive()


def test_bridge_timeout_when_no_ea(tmp_path):
    lonely = MT5Bridge(common_files_dir=tmp_path, timeout=0.5)
    with pytest.raises(BridgeError, match="не ответил"):
        lonely.request("draw_hline", {"price": 4100})


def test_drawing_adapter_declares_and_executes(tmp_path):
    ea = FakeEA(tmp_path)
    ea.start()
    try:
        adapter = MT5DrawingAdapter(terminal_path="", bridge=MT5Bridge(common_files_dir=tmp_path, timeout=3.0))
        # честность возможностей: теперь рисование ЗАЯВЛЕНО
        assert adapter.supports(Capability.DRAW_HLINE)
        assert adapter.supports(Capability.CHART_TIMEFRAME)
        router = Router(adapter, ControlPolicy())
        outcome = router.route(DrawCommand(object_type="hline", price=4100))
        assert outcome.result.ok and "hline" in outcome.result.message
    finally:
        ea.stop()


def test_object_manipulation_routes_to_bridge_ops(tmp_path):
    from services.control.commands import ObjectCommand
    from services.control.safety import ControlPolicy

    ea = FakeEA(tmp_path)
    ea.start()
    try:
        adapter = MT5DrawingAdapter(terminal_path="", bridge=MT5Bridge(common_files_dir=tmp_path, timeout=3.0))
        router = Router(adapter, ControlPolicy())
        assert router.route(ObjectCommand(action="set_color", target="last", color="clrRed")).result.ok
        assert router.route(ObjectCommand(action="extend", target="last")).result.ok
        assert router.route(ObjectCommand(action="delete", target="last")).result.ok
    finally:
        ea.stop()


def test_zone_composes_rectangle(tmp_path):
    ea = FakeEA(tmp_path)
    ea.start()
    try:
        adapter = MT5DrawingAdapter(terminal_path="", bridge=MT5Bridge(common_files_dir=tmp_path, timeout=3.0))
        result = adapter.draw("order_block", {"price": 4000, "price2": 4020})
        assert result.ok and "order_block" in result.message
    finally:
        ea.stop()
