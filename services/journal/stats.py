"""Статистика и проверки дисциплины по раундтрипам.

Проверки — детерминированная формализация правил пользователя из vault
(Психология/Жадность и Дисциплина: «Мне запрещено», Риск-менеджмент):
- увеличение объёма сразу после убытка («не увеличивай риск после убытка»);
- повторный вход < N минут после убыточного закрытия («не отыгрывайся»);
- всплески сделок в день против медианы (овертрейдинг);
- разброс размеров убытков (плавающий риск вместо фиксированного)."""

import statistics
from dataclasses import dataclass, field

from .trades import Trade

REVENGE_WINDOW_MINUTES = 15.0
VOLUME_BUMP_FACTOR = 1.5
OVERTRADE_FACTOR = 3


@dataclass
class DisciplineFlag:
    rule: str  # какое правило vault затронуто
    detail: str
    count: int


@dataclass
class JournalStats:
    trades: int = 0
    wins: int = 0
    losses: int = 0
    total_profit: float = 0.0
    profit_factor: float | None = None
    avg_win: float = 0.0
    avg_loss: float = 0.0
    max_win_streak: int = 0
    max_loss_streak: int = 0
    avg_duration_minutes: float = 0.0
    by_symbol: dict[str, dict] = field(default_factory=dict)
    flags: list[DisciplineFlag] = field(default_factory=list)

    @property
    def winrate(self) -> float:
        return round(100.0 * self.wins / self.trades, 1) if self.trades else 0.0


def compute_stats(trades: list[Trade]) -> JournalStats:
    stats = JournalStats()
    if not trades:
        return stats

    wins = [t for t in trades if t.is_win]
    losses = [t for t in trades if not t.is_win]
    gross_win = sum(t.profit for t in wins)
    gross_loss = abs(sum(t.profit for t in losses))

    stats.trades = len(trades)
    stats.wins = len(wins)
    stats.losses = len(losses)
    stats.total_profit = round(sum(t.profit for t in trades), 2)
    stats.profit_factor = round(gross_win / gross_loss, 2) if gross_loss > 0 else None
    stats.avg_win = round(gross_win / len(wins), 2) if wins else 0.0
    stats.avg_loss = round(-gross_loss / len(losses), 2) if losses else 0.0
    stats.avg_duration_minutes = round(
        sum(t.duration_minutes for t in trades) / len(trades), 1
    )
    stats.max_win_streak, stats.max_loss_streak = _streaks(trades)

    for symbol in sorted({t.symbol for t in trades}):
        rows = [t for t in trades if t.symbol == symbol]
        symbol_wins = sum(1 for t in rows if t.is_win)
        stats.by_symbol[symbol] = {
            "trades": len(rows),
            "winrate": round(100.0 * symbol_wins / len(rows), 1),
            "profit": round(sum(t.profit for t in rows), 2),
        }

    stats.flags = discipline_flags(trades)
    return stats


def _streaks(trades: list[Trade]) -> tuple[int, int]:
    max_win = max_loss = cur_win = cur_loss = 0
    for t in trades:
        if t.is_win:
            cur_win, cur_loss = cur_win + 1, 0
        else:
            cur_loss, cur_win = cur_loss + 1, 0
        max_win = max(max_win, cur_win)
        max_loss = max(max_loss, cur_loss)
    return max_win, max_loss


def discipline_flags(trades: list[Trade]) -> list[DisciplineFlag]:
    flags: list[DisciplineFlag] = []

    # 1. Объём вырос сразу после убытка (отыгрыш риском)
    bumps = sum(
        1
        for prev, cur in zip(trades, trades[1:])
        if not prev.is_win and cur.volume >= prev.volume * VOLUME_BUMP_FACTOR
    )
    if bumps:
        flags.append(
            DisciplineFlag(
                rule="Не увеличивай риск после убытка (Психология/Жадность и Дисциплина)",
                detail=f"объём ≥×{VOLUME_BUMP_FACTOR} сразу после убыточной сделки",
                count=bumps,
            )
        )

    # 2. Повторный вход в течение N минут после убыточного закрытия (отыгрыш)
    revenge = sum(
        1
        for prev, cur in zip(trades, trades[1:])
        if not prev.is_win
        and cur.symbol == prev.symbol
        and (cur.open_time - prev.close_time).total_seconds() / 60 < REVENGE_WINDOW_MINUTES
    )
    if revenge:
        flags.append(
            DisciplineFlag(
                rule="Не отыгрывайся (Психология/Жадность и Дисциплина)",
                detail=f"повторный вход быстрее {REVENGE_WINDOW_MINUTES:g} мин после стопа",
                count=revenge,
            )
        )

    # 3. Овертрейдинг: день с числом сделок ≥ ×3 медианы
    per_day: dict[str, int] = {}
    for t in trades:
        key = t.close_time.strftime("%Y-%m-%d")
        per_day[key] = per_day.get(key, 0) + 1
    if len(per_day) >= 5:
        median = statistics.median(per_day.values())
        spikes = sum(1 for v in per_day.values() if v >= max(2, median * OVERTRADE_FACTOR))
        if spikes:
            flags.append(
                DisciplineFlag(
                    rule="Овертрейдинг (Риск-менеджмент: лимиты)",
                    detail=f"дней со сделками ≥×{OVERTRADE_FACTOR} от медианы ({median:g}/день)",
                    count=spikes,
                )
            )

    # 4. Плавающий размер убытка: разброс лоссов против среднего
    loss_values = [abs(t.profit) for t in trades if not t.is_win and t.profit != 0]
    if len(loss_values) >= 10:
        mean_loss = statistics.mean(loss_values)
        big = sum(1 for v in loss_values if v >= mean_loss * 2)
        if big:
            flags.append(
                DisciplineFlag(
                    rule="Риск на сделку должен быть одинаковым (Риск-менеджмент)",
                    detail=f"убытков ≥×2 от среднего ({mean_loss:.0f}$)",
                    count=big,
                )
            )
    return flags


def format_stats(stats: JournalStats, days: int) -> str:
    if not stats.trades:
        return f"За {days} дн. закрытых сделок не найдено."
    lines = [
        f"📒 Журнал за {days} дн. (из истории MT5)",
        "",
        f"Сделок: {stats.trades} · винрейт {stats.winrate}% ({stats.wins}W/{stats.losses}L)",
        f"Итог: {stats.total_profit:+.2f}$ · profit factor: {stats.profit_factor if stats.profit_factor is not None else '∞'}",
        f"Средний вин {stats.avg_win:+.2f}$ · средний лосс {stats.avg_loss:+.2f}$",
        f"Серии: {stats.max_win_streak} побед / {stats.max_loss_streak} убытков подряд",
        f"Среднее удержание: {stats.avg_duration_minutes:g} мин",
        "",
        "По инструментам:",
    ]
    for symbol, row in stats.by_symbol.items():
        lines.append(
            f"• {symbol}: {row['trades']} сделок, {row['winrate']}%, {row['profit']:+.2f}$"
        )
    if stats.flags:
        lines += ["", "⚠️ Дисциплина (по вашим правилам из vault):"]
        for flag in stats.flags:
            lines.append(f"• {flag.count}× {flag.detail} — «{flag.rule}»")
    else:
        lines += ["", "✅ Нарушений ваших правил дисциплины не найдено."]
    return "\n".join(lines)
