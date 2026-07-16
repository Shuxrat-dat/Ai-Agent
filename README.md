# AI Trading Agent

Персональный торговый ИИ-ассистент. Монорепозиторий сервисов: база знаний (Obsidian RAG),
мониторинг рынка, аналитический движок, Telegram-бот, голос, автоматизация.

## Статус

| Милстоун | Сервис | Статус |
|---|---|---|
| M0 | Фундамент репозитория | ✅ |
| M1 | База знаний: RAG по Obsidian vault | ✅ MVP |
| M2 | Telegram-бот | ✅ MVP |
| M3 | Рыночные данные (MetaTrader 5) | ✅ MVP |
| M4 | Аналитический движок v1 | ✅ MVP |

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

# HTTP API (для сторонних потребителей; host/port — из .env KB_API_*)
uv run python -m services.kb.api

# Telegram-бот (нужны TG_BOT_TOKEN и TG_ALLOWED_USER_IDS в .env)
uv run python -m services.tg_bot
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
