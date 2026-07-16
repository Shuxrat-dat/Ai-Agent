"""CLI: uv run python -m services.journal.cli <command>"""

import typer
from rich.console import Console

from services.md.client import MT5Client, MT5Error
from services.md.config import get_settings as md_settings

from .stats import compute_stats, format_stats
from .trades import build_trades

app = typer.Typer(help="Журнал: статистика и дисциплина из истории MT5", no_args_is_help=True)
console = Console()


def _trades(days: int):
    with MT5Client(md_settings().terminal_path) as client:
        return build_trades(client.deals(days))


@app.command()
def stats(days: int = typer.Argument(30)) -> None:
    """Сводка за N дней: winrate, profit factor, серии, флаги дисциплины."""
    try:
        trades = _trades(days)
    except MT5Error as exc:
        console.print(f"[red]Ошибка:[/] {exc}")
        raise typer.Exit(1)
    console.print(format_stats(compute_stats(trades), days))


@app.command()
def trades(count: int = typer.Argument(10), days: int = typer.Option(30, "--days")) -> None:
    """Последние N закрытых сделок."""
    try:
        rows = _trades(days)[-count:]
    except MT5Error as exc:
        console.print(f"[red]Ошибка:[/] {exc}")
        raise typer.Exit(1)
    for t in rows:
        emoji = "🟢" if t.is_win else "🔴"
        console.print(
            f"{emoji} {t.close_time:%d.%m %H:%M} {t.symbol} {t.direction} "
            f"{t.volume:g} лот · {t.open_price:g} → {t.close_price:g} · {t.profit:+.2f}$ "
            f"· {t.duration_minutes:g} мин"
        )


if __name__ == "__main__":
    app()
