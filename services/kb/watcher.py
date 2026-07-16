"""Vault watcher: debounced incremental reindex on markdown changes.

The watch loop must survive transient failures (Ollama restart, file locks):
an error is reported, the trigger is re-armed and the run is retried — the
process keeps watching."""

import threading
import time
from typing import Callable

from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

from .config import Settings
from .indexer import Indexer, IndexReport
from .vault import is_excluded

ERROR_BACKOFF_SECONDS = 15.0


class _MarkdownHandler(FileSystemEventHandler):
    def __init__(self, trigger: Callable[[], None], exclude_dirs: tuple[str, ...]):
        self._trigger = trigger
        self._exclude_dirs = exclude_dirs

    def on_any_event(self, event) -> None:
        if event.is_directory:
            return
        for raw in (getattr(event, "dest_path", "") or "", event.src_path or ""):
            path = str(raw)
            if not path.endswith(".md"):
                continue
            parts = tuple(path.replace("\\", "/").split("/"))
            if is_excluded(parts[:-1], self._exclude_dirs):
                continue
            self._trigger()
            return


def watch(
    settings: Settings,
    indexer: Indexer,
    on_report: Callable[[IndexReport], None],
    on_error: Callable[[Exception], None] | None = None,
    debounce_seconds: float = 2.0,
) -> None:
    """Blocks until KeyboardInterrupt. Bursts of events are coalesced into one index
    run; events arriving during a run re-arm the flag, so nothing is lost."""
    pending = threading.Event()
    observer = Observer()
    observer.schedule(
        _MarkdownHandler(pending.set, settings.exclude_dirs),
        str(settings.vault_path),
        recursive=True,
    )
    observer.start()
    try:
        while True:
            if not pending.wait(timeout=1.0):
                continue
            time.sleep(debounce_seconds)
            pending.clear()
            try:
                report = indexer.run()
            except Exception as exc:  # noqa: BLE001 — the loop must outlive any failure
                if on_error:
                    on_error(exc)
                time.sleep(ERROR_BACKOFF_SECONDS)
                pending.set()  # re-arm: the change that triggered us is not indexed yet
                continue
            if report.changed:
                on_report(report)
    except KeyboardInterrupt:
        pass
    finally:
        observer.stop()
        observer.join()
