"""Проверка здоровья всех подсистем: uv run python -m services.health"""

import logging

from .checks import run_all
from .report import format_health


def main() -> None:
    logging.basicConfig(level=logging.WARNING)
    print(format_health(run_all()))


if __name__ == "__main__":
    main()
