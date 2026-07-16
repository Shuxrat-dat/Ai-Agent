"""CLI: uv run python -m services.md.cli <command>"""

import typer
from rich.console import Console
from rich.table import Table

from .client import TIMEFRAMES, MT5Client, MT5Error
from .config import get_settings

app = typer.Typer(help="Рыночные данные из MetaTrader 5 (read-only)", no_args_is_help=True)
console = Console()


def _client() -> MT5Client:
    return MT5Client(get_settings().terminal_path)


def _fail(exc: MT5Error) -> None:
    console.print(f"[red]Ошибка:[/] {exc}")
    raise typer.Exit(1)


@app.command()
def check() -> None:
    """Подключение, брокер и счёт запущенного терминала."""
    try:
        with _client() as c:
            acc = c.account()
    except MT5Error as exc:
        _fail(exc)
    console.print(f"[green]Подключено[/]: {acc['company']} · сервер {acc['server']}")
    console.print(f"Счёт: {acc['login']} ({acc['name']}, {acc['currency']})")
    console.print(f"Терминал: {acc['terminal_path']}")


@app.command()
def candles(
    symbol: str,
    timeframe: str = typer.Option("H1", "-t", help=f"Один из: {', '.join(TIMEFRAMES)}"),
    count: int = typer.Option(10, "-n", min=1, max=5000),
) -> None:
    """Последние N свечей символа."""
    try:
        with _client() as c:
            rows = c.candles(symbol, timeframe, count)
    except MT5Error as exc:
        _fail(exc)
    table = Table(title=f"{symbol} {timeframe.upper()} · время серверное")
    for col in ("время", "open", "high", "low", "close", "объём"):
        table.add_column(col, justify="right")
    for r in rows:
        table.add_row(
            r.time.strftime("%d.%m %H:%M"),
            f"{r.open:g}", f"{r.high:g}", f"{r.low:g}", f"{r.close:g}",
            str(r.tick_volume),
        )
    console.print(table)


@app.command()
def snapshot(symbol: str) -> None:
    """Тик + сводка по всем таймфреймам (пакет, который будет получать M4)."""
    try:
        with _client() as c:
            snap = c.snapshot(symbol)
    except MT5Error as exc:
        _fail(exc)
    tick = snap["tick"]
    console.print(
        f"[bold]{snap['symbol']}[/] · bid {tick.bid:g} / ask {tick.ask:g} · {tick.time:%d.%m %H:%M:%S}"
    )
    table = Table(title="Последний закрытый бар по таймфреймам")
    for col in ("ТФ", "время", "open", "high", "low", "close", "баров в пакете"):
        table.add_column(col, justify="right")
    for tf, rows in snap["candles"].items():
        last = rows[-1]
        table.add_row(
            tf, last.time.strftime("%d.%m %H:%M"),
            f"{last.open:g}", f"{last.high:g}", f"{last.low:g}", f"{last.close:g}",
            str(len(rows)),
        )
    console.print(table)


@app.command()
def symbols(mask: str = typer.Argument("*")) -> None:
    """Поиск символов брокера по маске, напр.: XAU* или *USD*."""
    import MetaTrader5 as mt5

    try:
        with _client():
            found = mt5.symbols_get(mask) or ()
    except MT5Error as exc:
        _fail(exc)
    if not found:
        console.print(f"[yellow]Ничего не найдено по маске {mask!r}[/]")
        return
    table = Table(title=f"Символы по маске {mask!r} ({len(found)})")
    table.add_column("символ")
    table.add_column("описание")
    for s in found[:40]:
        table.add_row(s.name, getattr(s, "description", ""))
    if len(found) > 40:
        console.print(f"…и ещё {len(found) - 40}")
    console.print(table)


if __name__ == "__main__":
    app()
