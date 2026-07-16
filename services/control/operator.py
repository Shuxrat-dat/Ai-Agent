"""Оператор управления: текст/голос → команда → контекст → безопасность → адаптер.

Точка входа для бота. Возвращает готовый ответ и, при необходимости, «ожидающую
подтверждения» команду (её бот хранит на чат и исполняет по «да»)."""

import json
import logging
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from services.md.client import MT5Client, MT5Error
from services.md.config import get_settings as md_settings

from . import intent
from .adapter import PlatformAdapter
from .commands import Command, DrawCommand
from .context import ContextError, resolve
from .router import Router
from .safety import ControlPolicy, confirmation_prompt

logger = logging.getLogger(__name__)


@dataclass
class OperatorReply:
    is_command: bool
    text: str = ""
    pending: Command | None = None  # ждёт подтверждения пользователя


class ControlOperator:
    def __init__(self, adapter: PlatformAdapter, policy: ControlPolicy, log_dir: Path):
        self.adapter = adapter
        self.router = Router(adapter, policy)
        self._log_dir = log_dir

    def handle(self, text: str) -> OperatorReply:
        command = intent.parse(text)
        if command is None:
            return OperatorReply(is_command=False)

        try:
            command = self._resolve_context(command)
        except (ContextError, MT5Error) as exc:
            return OperatorReply(is_command=True, text=f"⚠️ {exc}")

        outcome = self.router.route(command)
        if outcome.needs_confirmation:
            prompt = confirmation_prompt(command, self._confirm_context(command))
            return OperatorReply(is_command=True, text=f"❓ {prompt} (ответьте «да» для подтверждения)", pending=command)

        self._log(command, outcome.result)
        return OperatorReply(is_command=True, text=self._format(outcome.result))

    def confirm(self, command: Command) -> OperatorReply:
        result = self.router.execute_confirmed(command)
        self._log(command, result)
        return OperatorReply(is_command=True, text=self._format(result))

    # --- internals ---

    def _resolve_context(self, command: Command) -> Command:
        if isinstance(command, DrawCommand) and command.relative:
            symbol = command.symbol if getattr(command, "symbol", None) else "XAUUSD"
            with MT5Client(md_settings().terminal_path) as client:
                snap = client.snapshot(symbol)
            return resolve(command, snap)
        return command

    def _confirm_context(self, command: Command) -> dict:
        try:
            pos = self.adapter.positions()
            if pos.ok:
                return {"positions": pos.data.get("count"), "floating_pnl": pos.data.get("floating_pnl")}
        except Exception:  # noqa: BLE001 — контекст для подтверждения не критичен
            pass
        return {}

    @staticmethod
    def _format(result) -> str:
        if result is None:
            return "…"
        return ("✅ " if result.ok else "⚠️ ") + result.message

    def _log(self, command: Command, result) -> None:
        try:
            self._log_dir.mkdir(parents=True, exist_ok=True)
            path = self._log_dir / f"{datetime.now():%Y-%m}.jsonl"
            entry = {
                "ts": datetime.now().isoformat(timespec="seconds"),
                "command": command.model_dump(),
                "ok": bool(result and result.ok),
                "message": result.message if result else "",
            }
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError:
            logger.warning("не удалось записать журнал команд управления")
