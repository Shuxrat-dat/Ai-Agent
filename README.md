# AI Trading Agent

Персональный торговый ИИ-ассистент. Монорепозиторий сервисов: база знаний (Obsidian RAG),
мониторинг рынка, аналитический движок, Telegram-бот, голос, автоматизация.

## Статус

| Милстоун | Сервис | Статус |
|---|---|---|
| M0 | Фундамент репозитория | ✅ |
| M1 | База знаний: RAG по Obsidian vault | ✅ MVP |
| M2 | Telegram-бот | — |
| M3 | Рыночные данные (MetaTrader 5) | — |
| M4 | Аналитический движок v1 | — |

Дорожная карта и решения: [docs/](docs/) — спеки в `docs/specs/`, архитектурные решения в `docs/adr/`.

## Быстрый старт

Требования: Python 3.12 (ставится автоматически через [uv](https://docs.astral.sh/uv/)), [Ollama](https://ollama.com) запущена локально.

```bash
uv sync                      # окружение и зависимости
ollama pull bge-m3           # эмбеддинг-модель (~1.2 GB, один раз)
cp .env.example .env         # при необходимости поправить пути

uv run python -m services.kb.cli index          # полная индексация vault
uv run python -m services.kb.cli search "правила отбора уровней"
uv run python -m services.kb.cli watch          # авто-переиндексация при изменениях
uv run python -m services.kb.cli stats

# HTTP API (для будущих сервисов: Telegram-бот и т.д.)
uv run uvicorn services.kb.api:app --host 127.0.0.1 --port 8010
```

## Структура

```
services/kb/     # Сервис базы знаний: индексация vault → LanceDB, поиск (CLI + HTTP)
docs/specs/      # Спецификации милстоунов
docs/adr/        # Architecture Decision Records
tests/           # pytest
data/            # (gitignored) векторная база, манифест индекса
```

## Принципы

- Знания пользователя (vault) приоритетнее общих знаний моделей.
- Data-first: рыночные данные берём через API, OCR/скриншоты — последний резерв.
- Система аналитическая: никакого автоматического исполнения сделок.
- Каждое архитектурное решение — через ADR со сравнением альтернатив.
