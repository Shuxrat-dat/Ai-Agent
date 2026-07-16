"""Классификация риска команды и политика подтверждения.

Принцип: необратимое и денежное — всегда подтверждение с контекстом; рисование обратимо
(авто), но «удалить всё» — подтверждение. Trusted-mode по умолчанию OFF и НИКОГДА не
распространяется на close-all/delete-all. На проп-счёте исполнение сделок блокируется."""

from dataclasses import dataclass
from enum import Enum

from .commands import (
    ChartCommand,
    Command,
    DrawCommand,
    ObjectCommand,
    QueryCommand,
    TradeCommand,
)


class RiskClass(str, Enum):
    READ_ONLY = "read_only"
    REVERSIBLE = "reversible"  # рисование/навигация
    IRREVERSIBLE_TRADE = "irreversible_trade"  # деньги
    DESTRUCTIVE = "destructive"  # close-all / delete-all


@dataclass
class ControlPolicy:
    trusted_mode: bool = False
    prop_account_mode: bool = True  # проп-счёт: исполнение сделок заблокировано
    max_lot: float = 0.5
    max_risk_pct: float = 1.0
    symbol_allowlist: tuple[str, ...] = ("XAUUSD",)


def classify(command: Command) -> RiskClass:
    if isinstance(command, (QueryCommand,)):
        return RiskClass.READ_ONLY
    if isinstance(command, ChartCommand):
        return RiskClass.READ_ONLY if command.action == "screenshot" else RiskClass.REVERSIBLE
    if isinstance(command, DrawCommand):
        return RiskClass.REVERSIBLE
    if isinstance(command, ObjectCommand):
        return RiskClass.DESTRUCTIVE if command.action in ("delete_all", "delete_kind") else RiskClass.REVERSIBLE
    if isinstance(command, TradeCommand):
        return RiskClass.DESTRUCTIVE if command.action == "close_all" else RiskClass.IRREVERSIBLE_TRADE
    return RiskClass.IRREVERSIBLE_TRADE  # неизвестное — максимально осторожно


@dataclass
class Decision:
    allowed: bool
    needs_confirmation: bool
    reason: str = ""


def evaluate(command: Command, policy: ControlPolicy) -> Decision:
    """Пропускать ли команду и нужно ли подтверждение."""
    risk = classify(command)

    if risk == RiskClass.READ_ONLY:
        return Decision(allowed=True, needs_confirmation=False)

    if risk == RiskClass.REVERSIBLE:
        return Decision(allowed=True, needs_confirmation=False)

    # Денежные операции
    if risk in (RiskClass.IRREVERSIBLE_TRADE, RiskClass.DESTRUCTIVE):
        if isinstance(command, TradeCommand):
            if policy.prop_account_mode:
                return Decision(
                    allowed=False,
                    needs_confirmation=False,
                    reason="Исполнение сделок отключено на проп-счёте (prop_account_mode). "
                    "Правила проп-фирмы могут запрещать автоматизацию — рискуете челленджем. "
                    "Отключите prop_account_mode осознанно и лучше на демо/личном счёте.",
                )
            if command.symbol and command.symbol.upper() not in policy.symbol_allowlist:
                return Decision(
                    allowed=False,
                    needs_confirmation=False,
                    reason=f"{command.symbol} не в allowlist {policy.symbol_allowlist}.",
                )
            if command.volume and command.volume > policy.max_lot:
                return Decision(
                    allowed=False,
                    needs_confirmation=False,
                    reason=f"Объём {command.volume} превышает лимит {policy.max_lot} лот.",
                )
        # trusted_mode НЕ распространяется на destructive — всегда подтверждаем
        if risk == RiskClass.DESTRUCTIVE:
            return Decision(allowed=True, needs_confirmation=True)
        auto = policy.trusted_mode
        return Decision(allowed=True, needs_confirmation=not auto)

    return Decision(allowed=True, needs_confirmation=True)


def confirmation_prompt(command: Command, context: dict) -> str:
    """Текст подтверждения с контекстом (деньги/удаление)."""
    if isinstance(command, TradeCommand) and command.action == "close_all":
        n = context.get("positions", "?")
        pnl = context.get("floating_pnl")
        pnl_text = f", суммарный плавающий PnL {pnl:+.2f}$" if isinstance(pnl, (int, float)) else ""
        return f"Обнаружено {n} открытых позиций{pnl_text}. Закрыть все?"
    if isinstance(command, ObjectCommand) and command.action == "delete_all":
        n = context.get("objects", "?")
        return f"На графике {n} объектов. Удалить все рисунки?"
    if isinstance(command, TradeCommand):
        parts = [command.action]
        if command.symbol:
            parts.append(command.symbol)
        if command.volume:
            parts.append(f"{command.volume} лот")
        return "Подтвердите операцию: " + " ".join(parts) + "?"
    return "Подтвердите действие?"
