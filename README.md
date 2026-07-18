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
| M7-lite | График с уровнями в Telegram | ✅ |
| M8-lite | Автозапуск (планировщик Windows) | ✅ |
| M5 | Журнал: статистика и дисциплина из MT5 | ✅ MVP |
| M8 | Проактивные алерты по уровням | ✅ (задачу зарегистрировать) |

Обзор системы: [ARCHITECTURE.md](ARCHITECTURE.md) — карта 11 сервисов и потоков данных.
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

## Автозапуск (Windows)

Бот и watch-индексация стартуют при входе в систему и перезапускаются при падении:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install-autostart.ps1
# запустить сразу, не дожидаясь перелогина:
schtasks /run /tn TradingAgent-Bot
schtasks /run /tn TradingAgent-KBWatch
```

Логи: `data\logs\bot.log`, `data\logs\kb-watch.log` (ротация на 5 МБ).
Удалить: `schtasks /delete /tn TradingAgent-Bot /f` (и `TradingAgent-KBWatch`).
Для `/analyze` терминал MT5 должен быть запущен и авторизован; Ollama стартует с Windows сама.

## Десктоп-окно «Джарвис» (визуальный HUD)

Тёмное окно поверх всех: пульсирующее ядро, статусы (мост MT5, модель), лог, поле команды
и кнопка микрофона. Рисует уровни и управляет MT5 через тот же движок, что бот.

```bash
uv run python -m services.desktop
# в поле: «нарисуй уровень на 4000», «переключи на H1», «проанализируй золото»,
# «что видишь на графике», или любой вопрос к базе знаний. 🎙 — голосом.
```

## Голосовой оператор «Джарвис» (всегда на ПК, без окна)

Слушает микрофон, реагирует на «Джарвис …», выполняет команды графика и отвечает голосом.
Сначала проверьте вручную, потом добавляйте в автозапуск:

```bash
uv run python -m services.control.voice_operator
# скажите: «Джарвис, нарисуй уровень на 4000»
```

Автозапуск: `install-autostart.ps1` регистрирует задачу `TradingAgent-Jarvis`
(потребует включённый терминал MT5 с советником PlatformBridge для рисования).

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
