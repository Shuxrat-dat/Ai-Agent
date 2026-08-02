# AI Trading Agent

> Персональный торговый ИИ-ассистент: RAG по вашей базе знаний, анализ рынка без галлюцинаций цен, голос «Джарвис», Telegram и управление MetaTrader 5 — с жёсткими safety-гейтами.

**Не чат-бот с промптом.** Это production-minded монорепозиторий из **11 сервисов**, ~**6000** строк Python, с ADR, спеками милстоунов и тестами на критичных путях. Система думает по вашей методологии (Obsidian vault), читает рынок через API MT5 и рисует уровни через настоящий MQL5-мост — а не кликает по пикселям.

[Архитектура](ARCHITECTURE.md) · [ADR](docs/adr/) · [Спеки](docs/specs/)

---

## Зачем это работодателю

Большинство «AI trading» демо — обёртка над ChatGPT. Здесь другой уровень инженерии:

| Что обычно делают | Что сделано здесь |
|---|---|
| LLM «угадывает» уровни и цены | Числа считает код; LLM только интерпретирует; валидатор сверяет каждое число |
| Скриншоты + OCR / клики мышью | Read-only MT5 API + MQL5 EA с файловым JSON-протоколом |
| Один скрипт «бот» | Единый `AgentBrain` + три интерфейса (Telegram / голос / desktop HUD) |
| «Автоторговля» без тормозов | Четыре независимых барьера до `order_send`; на REAL/проп — отказ по построению |
| Знания модели = «истина» | Приоритет у вашего Obsidian vault (RAG: bge-m3 + LanceDB) |
| README «потом» | ADR со сравнением альтернатив, milestone-спеки, карта сервисов |

Если открыть код — видно границы ответственности, capability-routing, policy-гейты и отказ имитировать неподдерживаемое API.

---

## Возможности

### База знаний (RAG)
- Индексация Obsidian vault → эмбеддинги **bge-m3** (Ollama) → **LanceDB**
- Гибридный поиск, инкрементальный `watch`, CLI и HTTP API (`/search`, `/health`, `/stats`)
- Ответы опираются на ваши правила и заметки, а не на «общие знания» модели

### Анализ рынка
- Детерминированные фичи: свинги, уровни-зоны (сила = касания + старший ТФ + свежесть), HH/HL, ATR, круглые числа
- LLM пишет bias / сценарии / invalidation **только поверх готовых фактов**
- Пост-валидация чисел + fallback на шаблон без LLM
- PNG-график со зонами прямо в Telegram

### Управление MetaTrader 5
- NL → typed-команды (`Chart` / `Draw` / `Object` / `Trade` / `Query`)
- Рисование: hline, trendline, ray, rectangle, channel, fib, order block, FVG, liquidity…
- Навигация: символ, ТФ, zoom, scroll, screenshot
- Относительные цены: `support_below`, `resistance_above`, `prev_day_high/low`…

### Три лица — один мозг
Один `AgentBrain` обслуживает:
1. **Telegram-бот** — текст, голос, `/analyze`, `/see`, `/trades`, `/health`, команды графика  
2. **Голосовой оператор «Джарвис»** — wake-word → Whisper STT → действие → TTS  
3. **Desktop HUD (PyQt6)** — орб, статусы моста/модели, лог, микрофон, команды  

### Алерты и дисциплина
- 24/7 монитор: подход / касание / пробой сильных уровней → Telegram
- Журнал из реальной истории MT5: revenge trading, разгон лота после убытка, овертрейдинг, плавающий риск

### Исполнение сделок (opt-in, только демо)
По умолчанию **выключено**. Чтобы дойти до `order_send`, нужно пройти все четыре барьера:

1. `CONTROL_ENABLE_TRADING=false` → торговый адаптер даже не подключён  
2. `CONTROL_PROP_ACCOUNT_MODE=true` → policy блокирует `TradeCommand`  
3. Runtime: только `ACCOUNT_TRADE_MODE_DEMO` (проп/реал → отказ до отправки)  
4. Подтверждение + лимиты `max_lot` / `max_risk_pct` / allowlist символов  

Market buy/sell, close / close_all / close_half, modify SL/TP, break-even; лот считается от `%` риска.

---

## Архитектура

```
                         ┌────────────── ЛИЦА (интерфейсы) ──────────────┐
                         │  tg_bot      voice_operator      desktop HUD  │
                         └───────┬─────────────┬────────────────┬────────┘
                                 │             │                │
                                 └─────────────┼────────────────┘
                                               ▼
                                  control.brain.AgentBrain
                    (команда / анализ / зрение / RAG — единая маршрутизация)
           ┌───────────────┬───────────────┬───────────────┬──────────────┐
           ▼               ▼               ▼               ▼              ▼
        control         analysis          kb            journal        health
     (платформа)      (фичи + LLM       (Obsidian      (статы +      (пульс
           │           + валидатор)       RAG)          дисциплина)   системы)
           ▼               │               │               │
    MQL5 Bridge ──► MT5    └───────┬───────┘               │
           │                 common.llm / stt / tts        │
           ▼                                                ▼
        md (свечи, тики, счёт, сделки — read-only)     alerts (24/7)
```

Подробнее: [ARCHITECTURE.md](ARCHITECTURE.md).

**Ключевые решения (ADR):**
- [0001 — RAG-стек](docs/adr/0001-rag-stack.md) — bge-m3 + LanceDB (почему не Chroma/Qdrant)
- [0002 — LLM-провайдер](docs/adr/0002-llm-openai.md) — OpenAI по умолчанию, локальный Ollama как резерв
- [0003 — Движок анализа](docs/adr/0003-analysis-engine.md) — граница «факт ↔ язык», решение прошло llm-council
- [0004 — Platform Control](docs/adr/0004-platform-control.md) — capability matrix, отказ от пиксельной автоматизации

---

## Стек

| Слой | Технологии |
|---|---|
| Язык | Python **3.12** |
| Пакеты | **uv**, pydantic-settings, Typer, Rich |
| RAG | Ollama `bge-m3`, LanceDB, PyArrow, watchdog |
| LLM | OpenAI / Ollama (сменный провайдер) |
| Vision | Ollama `qwen2.5vl` |
| Рынок | MetaTrader5 Python API (read-only) |
| Графика MT5 | MQL5 EA `PlatformBridge.mq5` (JSON file IPC) |
| Telegram | aiogram 3 |
| HTTP | FastAPI + uvicorn |
| Голос | faster-whisper (STT), edge-tts (TTS) |
| Desktop | PyQt6 |
| Тесты | pytest |

Локальный стек: данные и vault остаются на машине; облако — только если явно выбран LLM-провайдер.

---

## Быстрый старт

**Требования:** [uv](https://docs.astral.sh/uv/), [Ollama](https://ollama.com), опционально MetaTrader 5 + Telegram-бот.

```bash
uv sync
ollama pull bge-m3
# опционально для vision / локального чата:
# ollama pull qwen2.5vl:7b
# ollama pull qwen3:8b

cp .env.example .env   # пути к vault, токены, LLM_PROVIDER

uv run python -m services.kb.cli index
uv run python -m services.kb.cli search "правила отбора уровней"
uv run python -m services.kb.cli watch

uv run python -m services.kb.api          # HTTP API → :8010
uv run python -m services.tg_bot          # Telegram
uv run python -m services.desktop         # HUD «Джарвис»
uv run python -m services.control.voice_operator
uv run python -m services.alerts
uv run python -m services.health
```

### Автозапуск (Windows)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install-autostart.ps1
schtasks /run /tn TradingAgent-Bot
```

Задачи: `TradingAgent-Bot`, `TradingAgent-KBWatch`, `TradingAgent-Alerts`, `TradingAgent-Jarvis`.  
Логи: `data\logs\`.

### Пример команд

```text
нарисуй уровень на 4000
отметь order block
переключи на H1
проанализируй золото
что видишь на графике
Джарвис, нарисуй поддержку ниже
```

---

## Структура репозитория

```text
services/
  kb/          # RAG: vault → embeddings → LanceDB (CLI + HTTP)
  md/          # MetaTrader 5 read-only клиент
  analysis/    # фичи, движок, PNG-графики
  journal/     # статистика и дисциплина из истории сделок
  tg_bot/      # Telegram-интерфейс
  control/     # мозг, intent, safety, router, adapters, MQL5-мост, voice
  desktop/     # PyQt6 HUD
  alerts/      # монитор уровней 24/7
  health/      # единый healthcheck
  common/      # LLM / STT / TTS
docs/
  adr/         # архитектурные решения
  specs/       # милстоуны M1–M9
tests/         # зеркало сервисов
scripts/       # автозапуск Windows
```

---

## Безопасность и границы

- `.env` и `data/` в `.gitignore` — секреты и векторная база не попадают в git  
- Рыночный клиент (`md`) — только чтение  
- Рисование — через MQL5 API (`ObjectCreate`), не через UI-автоматизацию  
- Адаптеры объявляют `capabilities()`; роутер честно отклоняет неподдерживаемое  
- Торговля — четыре гейта; на проп/реал `order_send` не вызывается  
- Telegram — allowlist `TG_ALLOWED_USER_IDS`

Скопируйте [`.env.example`](.env.example) → `.env` и заполните свои значения. Никогда не коммитьте реальные токены.

---

## Статус милстоунов

| | Сервис | Статус |
|---|---|---|
| M0 | Фундамент репозитория | ✅ |
| M1 | RAG по Obsidian vault | ✅ MVP |
| M2 | Telegram-бот | ✅ MVP |
| M3 | Рыночные данные (MT5) | ✅ MVP |
| M4 | Аналитический движок v1 | ✅ MVP |
| M5 | Журнал: статистика и дисциплина | ✅ MVP |
| M7-lite | График с уровнями в Telegram | ✅ |
| M8 | Проактивные алерты по уровням | ✅ |
| M8-lite | Автозапуск (Windows Task Scheduler) | ✅ |
| M9 | Platform Control + demo-gated execution | ✅ |

---

## Принципы

1. **Vault > модель** — источник истины по правилам торговли у пользователя.  
2. **Data-first** — рынок через API; скриншот/vision — осознанный резерв.  
3. **Факт отделён от языка** — цены и уровни рождаются в коде.  
4. **Safety by design** — исполнение сделок opt-in и многоуровнево заблокировано.  
5. **Решения через ADR** — каждое важное «почему так» задокументировано со сравнением альтернатив.

---

## Лицензия

Пока без открытой лицензии (personal / portfolio project). Если форкаете для обучения — сохраняйте attribution и не используйте код для несанкционированной торговли на чужих счетах.

---

<p align="center">
  <sub>Собрано как система, которой можно доверять рядом с реальным терминалом — а не как демо «спросил GPT про золото».</sub>
</p>
