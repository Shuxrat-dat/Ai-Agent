"""Пульсирующее «ядро» Джарвиса — фирменная деталь HUD.

Цвет отражает состояние: покой (циан), слушает (зелёный), думает (янтарный)."""

import math

from PyQt6.QtCore import QPointF, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter, QRadialGradient
from PyQt6.QtWidgets import QWidget

STATE_COLORS = {
    "idle": QColor(64, 200, 224),
    "listen": QColor(80, 220, 130),
    "busy": QColor(240, 180, 70),
}


class OrbWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(120, 120)
        self._phase = 0.0
        self._state = "idle"
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(33)  # ~30 FPS

    def set_state(self, state: str) -> None:
        if state in STATE_COLORS:
            self._state = state

    def _tick(self) -> None:
        self._phase = (self._phase + 0.06) % (2 * math.pi)
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx, cy = self.width() / 2, self.height() / 2
        base = STATE_COLORS[self._state]
        pulse = 0.5 + 0.5 * math.sin(self._phase)

        for i, ring in enumerate((1.0, 0.7, 0.45)):
            radius = (self.width() / 2) * ring * (0.85 + 0.15 * pulse)
            alpha = int(40 + 60 * (1 - i / 3) * pulse)
            grad = QRadialGradient(QPointF(cx, cy), radius)
            c = QColor(base)
            c.setAlpha(alpha)
            grad.setColorAt(0.0, c)
            edge = QColor(base)
            edge.setAlpha(0)
            grad.setColorAt(1.0, edge)
            p.setBrush(grad)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(cx, cy), radius, radius)

        core = QColor(base)
        core.setAlpha(230)
        p.setBrush(core)
        p.drawEllipse(QPointF(cx, cy), 14 + 4 * pulse, 14 + 4 * pulse)
        p.end()
