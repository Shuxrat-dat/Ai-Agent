"""JARVIS — десктоп-окно торгового ИИ-агента.

Тёмный HUD поверх всех окон: пульсирующее ядро, статусы (мост MT5, модель),
лог действий, поле команды и кнопка микрофона. Под капотом — общий AgentBrain
(рисование/анализ/зрение/RAG) и детерминированный ControlOperator, без пиксельной
автоматизации.

Запуск: uv run python -m services.desktop"""

import logging
import threading

from PyQt6.QtCore import Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .orb import OrbWidget
from .worker import AgentWorker

logger = logging.getLogger(__name__)

STYLE = """
#root { background: #0d1117; border: 1px solid #1f2733; border-radius: 14px; }
QLabel { color: #d1d4dc; }
#title { color: #40c8e0; font-weight: 700; letter-spacing: 3px; }
#log { background: #0a0e14; color: #c8d0da; border: 1px solid #1f2733;
       border-radius: 8px; padding: 8px; }
QLineEdit { background: #0a0e14; color: #e6e9ef; border: 1px solid #2a3340;
            border-radius: 8px; padding: 8px; }
QLineEdit:focus { border: 1px solid #40c8e0; }
QPushButton { background: #182230; color: #d1d4dc; border: 1px solid #2a3340;
              border-radius: 8px; padding: 8px 12px; }
QPushButton:hover { background: #22303f; }
#mic[on="true"] { background: #1f4d2f; border: 1px solid #50dc82; }
.chip { color: #8a94a2; }
"""


class JarvisWindow(QWidget):
    submitRequested = pyqtSignal(str)
    voiceHeard = pyqtSignal(str)  # из потока микрофона в UI-поток (только через сигнал!)

    def __init__(self, brain=None):
        super().__init__()
        self._drag = None
        self._mic_thread = None
        self._mic_listener = None
        self._build_ui()
        self._start_worker(brain)

    # -- UI ------------------------------------------------------------------

    def _build_ui(self) -> None:
        self.setWindowTitle("JARVIS")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.resize(420, 560)

        root = QWidget(self)
        root.setObjectName("root")
        root.setStyleSheet(STYLE)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(root)

        layout = QVBoxLayout(root)
        layout.setContentsMargins(16, 14, 16, 16)
        layout.setSpacing(10)

        # заголовок + закрыть
        top = QHBoxLayout()
        title = QLabel("J A R V I S")
        title.setObjectName("title")
        title.setFont(QFont("Segoe UI", 13))
        close = QPushButton("✕")
        close.setFixedWidth(34)
        close.clicked.connect(self.close)
        top.addWidget(title)
        top.addStretch()
        top.addWidget(close)
        layout.addLayout(top)

        self.orb = OrbWidget()
        orb_row = QHBoxLayout()
        orb_row.addStretch()
        orb_row.addWidget(self.orb)
        orb_row.addStretch()
        layout.addLayout(orb_row)

        # статусы
        self.status_mt5 = QLabel("● MT5-мост")
        self.status_llm = QLabel("● модель")
        for chip in (self.status_mt5, self.status_llm):
            chip.setProperty("class", "chip")
        status_row = QHBoxLayout()
        status_row.addStretch()
        status_row.addWidget(self.status_mt5)
        status_row.addWidget(self.status_llm)
        status_row.addStretch()
        layout.addLayout(status_row)

        self.log = QTextEdit()
        self.log.setObjectName("log")
        self.log.setReadOnly(True)
        layout.addWidget(self.log, 1)

        # ввод
        entry_row = QHBoxLayout()
        self.entry = QLineEdit()
        self.entry.setPlaceholderText("Команда: «нарисуй уровень на 4000» или вопрос…")
        self.entry.returnPressed.connect(self._on_enter)
        self.voiceHeard.connect(lambda t: self._log_line("🎙 Вы", t))
        self.mic_btn = QPushButton("🎙")
        self.mic_btn.setObjectName("mic")
        self.mic_btn.setFixedWidth(46)
        self.mic_btn.setCheckable(True)
        self.mic_btn.clicked.connect(self._toggle_mic)
        send = QPushButton("▶")
        send.setFixedWidth(46)
        send.clicked.connect(self._on_enter)
        entry_row.addWidget(self.entry, 1)
        entry_row.addWidget(self.mic_btn)
        entry_row.addWidget(send)
        layout.addLayout(entry_row)

        self._log_line("Джарвис", "На связи. Пишите команду или включите микрофон.")

    # -- воркер --------------------------------------------------------------

    def _start_worker(self, brain) -> None:
        self._thread = QThread(self)
        self._worker = AgentWorker(brain)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.setup)
        self.submitRequested.connect(self._worker.process)
        self._worker.replyReady.connect(self._on_reply)
        self._worker.busy.connect(self._on_busy)
        self._worker.statusUpdate.connect(self._on_status)
        self._thread.start()

        self._status_timer = QTimer(self)
        self._status_timer.timeout.connect(self._worker.refresh_status)
        self._status_timer.start(15000)

    def _on_enter(self) -> None:
        text = self.entry.text().strip()
        if not text:
            return
        self.entry.clear()
        self._log_line("Вы", text)
        self.submitRequested.emit(text)

    def _on_reply(self, text: str, kind: str, image_path: str) -> None:
        who = {"vision": "Джарвис 👁", "analysis": "Джарвис 📊", "error": "⚠️"}.get(kind, "Джарвис")
        self._log_line(who, text)
        if image_path:
            self._log_line("", f"скриншот: {image_path}")

    def _on_busy(self, busy: bool) -> None:
        self.orb.set_state("busy" if busy else ("listen" if self.mic_btn.isChecked() else "idle"))

    def _on_status(self, status: dict) -> None:
        self._set_chip(self.status_mt5, "MT5-мост", status.get("mt5", False))
        self._set_chip(self.status_llm, "модель", status.get("llm", False))

    @staticmethod
    def _set_chip(label: QLabel, name: str, ok: bool) -> None:
        color = "#50dc82" if ok else "#e05555"
        label.setText(f'<span style="color:{color}">●</span> {name}')

    # -- микрофон ------------------------------------------------------------

    def _toggle_mic(self) -> None:
        if self.mic_btn.isChecked():
            self._start_mic()
        else:
            self._stop_mic()

    def _start_mic(self) -> None:
        try:
            from services.common.stt import Transcriber
            from services.control.mic import MicListener

            self._log_line("Джарвис", "Слушаю… (первый раз — секунду на загрузку модели)")
            transcriber = Transcriber("small")
            self._mic_listener = MicListener(transcriber, self._on_voice)
            # Обычный поток, а не QThread: подмена QThread.run атрибутом не работает
            # (start() зовёт виртуальный C++ run). Сигналы Qt потокобезопасны из любого потока.
            self._mic_thread = threading.Thread(target=self._mic_listener.run, daemon=True)
            self._mic_thread.start()
            self.orb.set_state("listen")
        except Exception as exc:  # noqa: BLE001
            logger.exception("mic start failed")
            self._log_line("⚠️", f"Микрофон не запустился: {exc}")
            self.mic_btn.setChecked(False)

    def _stop_mic(self) -> None:
        if self._mic_listener is not None:
            self._mic_listener.stop()
        if self._mic_thread is not None:
            self._mic_thread.join(timeout=1.5)
        self._mic_listener = None
        self._mic_thread = None
        self.orb.set_state("idle")

    def _on_voice(self, transcript: str) -> None:
        # вызывается из потока микрофона — общаемся с UI ТОЛЬКО через сигналы
        from services.control.wake import extract_command

        command = extract_command(transcript)
        effective = command if command else transcript
        self.voiceHeard.emit(transcript)  # лог в UI-поток
        self.submitRequested.emit(effective)  # команда в воркер

    # -- прочее --------------------------------------------------------------

    def _log_line(self, who: str, text: str) -> None:
        prefix = f"<b style='color:#40c8e0'>{who}:</b> " if who else ""
        self.log.append(f"{prefix}{text}")
        self.log.verticalScrollBar().setValue(self.log.verticalScrollBar().maximum())

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event) -> None:
        if self._drag is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, event) -> None:
        self._drag = None

    def closeEvent(self, event) -> None:
        self._stop_mic()
        self._thread.quit()
        self._thread.wait(2000)
        event.accept()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    app = QApplication([])
    window = JarvisWindow()
    window.show()
    app.exec()


if __name__ == "__main__":
    main()
