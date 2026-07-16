"""CLI: index / search / watch / stats.

Usage: uv run python -m services.kb.cli <command>
"""

import typer
from rich.console import Console
from rich.table import Table

from .embedder import EmbeddingError
from .factory import build_components
from .indexer import Indexer, IndexReport
from .search import SearchService

app = typer.Typer(help="База знаний: индексация и поиск по Obsidian vault", no_args_is_help=True)
console = Console()


def _print_report(report: IndexReport) -> None:
    line = (
        f"[green]Готово[/]: +{report.added} новых · ~{report.updated} обновлено · "
        f"-{report.deleted} удалено · {report.unchanged} без изменений · "
        f"{report.chunks} чанков · {report.seconds:.1f}s"
    )
    if report.skipped:
        line += f" · [yellow]{report.skipped} пропущено (файл занят — подхватится в следующий раз)[/]"
    if not report.fts_ok:
        line += " · [yellow]полнотекстовый индекс недоступен, поиск чисто векторный[/]"
    console.print(line)


@app.command()
def index(full: bool = typer.Option(False, "--full", help="Полная переиндексация с нуля")) -> None:
    """Проиндексировать vault (инкрементально по умолчанию)."""
    settings, store, embedder = build_components()
    indexer = Indexer(settings, store, embedder)
    try:
        with console.status("[cyan]Индексация…[/]"):
            report = indexer.run(full=full, on_note=lambda p: console.log(p))
    except (EmbeddingError, FileNotFoundError) as exc:
        console.print(f"[red]Ошибка:[/] {exc}")
        raise typer.Exit(1)
    _print_report(report)


@app.command()
def search(
    query: str,
    k: int = typer.Option(8, "-k", help="Сколько результатов"),
    folder: str = typer.Option(None, "--folder", "-f", help="Фильтр по папке-категории"),
) -> None:
    """Семантический + полнотекстовый поиск по базе знаний."""
    settings, store, embedder = build_components()
    service = SearchService(settings, store, embedder)
    try:
        hits = service.query(query, k=k, folder=folder)
    except (EmbeddingError, ValueError) as exc:
        console.print(f"[red]Ошибка:[/] {exc}")
        raise typer.Exit(1)

    if not hits:
        console.print("[yellow]Ничего не найдено.[/]")
        return
    table = Table(show_lines=True)
    table.add_column("score", justify="right", style="cyan", no_wrap=True)
    table.add_column("заметка", style="green")
    table.add_column("раздел", style="magenta")
    table.add_column("фрагмент")
    for hit in hits:
        table.add_row(
            f"{hit['score']:.3f}" if hit["score"] is not None else "—",
            hit["note_path"],
            hit["breadcrumb"] or "—",
            hit["snippet"],
        )
    console.print(table)


@app.command()
def watch() -> None:
    """Следить за vault и переиндексировать изменения автоматически."""
    from .watcher import watch as run_watch

    settings, store, embedder = build_components()
    indexer = Indexer(settings, store, embedder)
    console.print(f"[cyan]Слежу за[/] {settings.vault_path} — Ctrl+C для выхода")
    run_watch(
        settings,
        indexer,
        _print_report,
        on_error=lambda exc: console.print(f"[red]Ошибка индексации:[/] {exc} — повторю позже"),
    )
    console.print("Остановлено.")


@app.command()
def stats() -> None:
    """Размер индекса и распределение по категориям."""
    settings, store, _ = build_components()
    console.print(f"Vault: [green]{settings.vault_path}[/]")
    console.print(f"Чанков в индексе: [cyan]{store.count()}[/]")
    table = Table(title="По категориям")
    table.add_column("папка")
    table.add_column("чанков", justify="right")
    for folder, count in store.folders().items():
        table.add_row(folder, str(count))
    console.print(table)


if __name__ == "__main__":
    app()
