"""CLI: uv run python -m services.analysis.cli <command>"""

import typer
from rich.console import Console
from rich.table import Table

from services.common.llm import build_llm
from services.kb.factory import build_search_service
from services.md.client import MT5Client, MT5Error
from services.md.config import get_settings as md_settings

from .engine import AnalysisEngine, format_report
from .features import extract_features

app = typer.Typer(help="Анализ рынка по методологии из vault", no_args_is_help=True)
console = Console()


def _snapshot(symbol: str) -> dict:
    with MT5Client(md_settings().terminal_path) as client:
        return client.snapshot(symbol)


@app.command()
def levels(symbol: str = typer.Argument("XAUUSD")) -> None:
    """Уровни экстрактора — для визуальной сверки с графиком (первый шаг ADR-0003)."""
    try:
        snap = _snapshot(symbol)
    except MT5Error as exc:
        console.print(f"[red]Ошибка:[/] {exc}")
        raise typer.Exit(1)
    feats = extract_features(symbol, snap)
    console.print(
        f"[bold]{feats.symbol}[/] · цена {feats.price} · ATR(D1) {feats.atr_d1} · ATR(H1) {feats.atr_h1}"
    )
    console.print("Тренды: " + ", ".join(f"{t.timeframe}:{t.direction}" for t in feats.trends))
    table = Table(title="Уровни (правило очевидности: только явные)")
    for col in ("цена", "зона ±", "тип", "касаний", "сила", "ТФ"):
        table.add_column(col, justify="right")
    for level in feats.levels:
        table.add_row(
            f"{level.price:g}", f"{level.zone:g}", level.kind,
            str(level.touches), f"{level.strength:.2f}", "/".join(level.timeframes),
        )
    console.print(table)
    console.print(f"Круглые числа рядом: {feats.round_levels}")


@app.command()
def analyze(symbol: str = typer.Argument("XAUUSD")) -> None:
    """Полный анализ: фичи → LLM-интерпретация с RAG → валидированный отчёт + график."""
    from .chart import render_chart

    kb_settings, _, search = build_search_service()
    engine = AnalysisEngine(
        search, build_llm(), log_dir=kb_settings.data_dir / "analysis-log"
    )
    try:
        snap = _snapshot(symbol)
    except MT5Error as exc:
        console.print(f"[red]Ошибка:[/] {exc}")
        raise typer.Exit(1)
    with console.status("[cyan]Анализ…[/]"):
        report = engine.analyze(symbol, snap)
    console.print(format_report(report))
    path = render_chart(
        report.symbol, "H1", snap["candles"]["H1"], report.features.levels,
        report.price, kb_settings.data_dir / "charts",
    )
    console.print(f"График: [green]{path}[/]")


@app.command()
def chart(
    symbol: str = typer.Argument("XAUUSD"),
    timeframe: str = typer.Option("H1", "-t"),
) -> None:
    """Только график с уровнями, без LLM (быстрая визуальная сверка)."""
    from .chart import render_chart
    from services.kb.config import get_settings as kb_get_settings

    try:
        snap = _snapshot(symbol)
    except MT5Error as exc:
        console.print(f"[red]Ошибка:[/] {exc}")
        raise typer.Exit(1)
    feats = extract_features(symbol, snap)
    path = render_chart(
        feats.symbol, timeframe.upper(), snap["candles"][timeframe.upper()],
        feats.levels, feats.price, kb_get_settings().data_dir / "charts",
    )
    console.print(f"График: [green]{path}[/]")


if __name__ == "__main__":
    app()
