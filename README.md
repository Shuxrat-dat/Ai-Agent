# AI Trading Agent

Персональный торговый ИИ-ассистент на Python: RAG по Obsidian, гибридный анализ рынка без галлюцинаций цен, Telegram / голос «Джарвис» / desktop HUD и управление MetaTrader 5 через MQL5-мост — с многоуровневыми safety-гейтами.

Это не обёртка над ChatGPT. Монорепозиторий из **11 сервисов**, ~**6000** строк Python, ADR и спеки милстоунов, тесты на критичных путях. Один мозг (`AgentBrain`) — три интерфейса. Рынок читается через API, уровни рисуются через настоящий Expert Advisor, а не кликами по пикселям.

[Архитектура](ARCHITECTURE.md) · [ADR](docs/adr/) · [Спеки](docs/specs/)

---

## Что внутри

| Слой | Что делает |
|---|---|
| **Knowledge (RAG)** | Obsidian vault → `bge-m3` → LanceDB → гибридный поиск, CLI + HTTP API |
| **Market Data** | MetaTrader 5 read-only: свечи M15/H1/H4/D1, тики, счёт, история сделок |
| **Analysis Engine** | Детерминированные фичи → LLM-интерпретация → валидатор чисел → отчёт + PNG |
| **Platform Control** | NL → typed-команды → policy/safety → capability-router → MT5 / MQL5 Bridge |
| **Interfaces** | Telegram-бот, голосовой оператор (wake-word), PyQt6 HUD |
| **Ops** | Алерты 24/7, журнал дисциплины, healthcheck, автозапуск Windows |

### Почему это не «ещё один AI-бот»

| Типичный подход | Здесь |
|---|---|
| LLM сам «угадывает» уровни и цены | Числа считает код; модель только интерпретирует; валидатор сверяет каждое число |
| Скриншоты, OCR, клики мышью | Read-only MT5 API + MQL5 EA (`ObjectCreate`) по JSON file-протоколу |
| Один скрипт «бот» | Единый `AgentBrain` + три независимых интерфейса |
| «Автоторговля» без тормозов | Четыре барьера до `order_send`; на REAL/проп — отказ по построению |
| Знания модели = истина | Приоритет у vault пользователя (методология, правила, дисциплина) |
| Архитектура «в голове» | ADR со сравнением альтернатив, milestone-спеки, карта сервисов |

---

## Возможности

### База знаний
- Индексация vault → эмбеддинги **bge-m3** (Ollama) → **LanceDB**
- Инкрементальный `watch`, поиск, статистика
- HTTP API: `/search`, `/health`, `/stats`

### Анализ рынка
- Фичи: свинги, уровни-зоны (сила = касания + старший ТФ + свежесть), HH/HL, ATR, круглые числа
- Bias / сценарии / invalidation — только поверх готовых фактов
- Пост-валидация + fallback на детерминированный шаблон без LLM
- PNG-свечной график со зонами в Telegram

### Управление MetaTrader 5
- Команды: chart / draw / object / trade / query
- Рисование: hline, trendline, ray, rectangle, channel, fib, order block, FVG, liquidity…
- Навигация: символ, ТФ, zoom, scroll, screenshot
- Относительные цены: `support_below`, `resistance_above`, `prev_day_high/low`…

### Интерфейсы
1. **Telegram** — текст, голос, `/analyze`, `/see`, `/trades`, `/health`, команды графика  
2. **«Джарвис»** — wake-word → Whisper STT → действие → edge-tts  
3. **Desktop HUD** — орб, статусы моста/модели, лог, микрофон  

### Алерты и дисциплина
- Подход / касание / пробой сильных уровней → Telegram
- Журнал из реальной истории MT5: revenge trading, разгон лота, овертрейдинг, плавающий риск

### Исполнение сделок (opt-in, только демо)

По умолчанию **выключено**. До `order_send` нужно пройти все четыре барьера:

1. `CONTROL_ENABLE_TRADING=false` — торговый адаптер не подключён  
2. `CONTROL_PROP_ACCOUNT_MODE=true` — policy блокирует `TradeCommand`  
3. Runtime: только `ACCOUNT_TRADE_MODE_DEMO` (проп/реал → отказ до отправки)  
4. Подтверждение + лимиты `max_lot` / `max_risk_pct` / allowlist символов  

Market buy/sell, close / close_all / close_half, modify SL/TP, break-even; лот от `%` риска.

---

## Архитектура

```
                    ┌──────────── ЛИЦА ────────────┐
                    │ tg_bot · voice · desktop HUD │
                    └─────────────┬────────────────┘
                                  ▼
                     control.brain.AgentBrain
              (команда / анализ / зрение / RAG)
        ┌──────────┬──────────┬──────────┬─────────┐
        ▼          ▼          ▼          ▼         ▼
     control    analysis     kb       journal   health
        │          │          │          │
        ▼          └────┬─────┘          │
  MQL5 Bridge ──► MT5   common.llm/stt/tts
        │
        ▼
   md (read-only) · alerts (24/7)
```

Полная карта: [ARCHITECTURE.md](ARCHITECTURE.md).

**ADR:**
- [0001 — RAG-стек](docs/adr/0001-rag-stack.md) — почему bge-m3 + LanceDB
- [0002 — LLM-провайдер](docs/adr/0002-llm-openai.md) — OpenAI / локальный Ollama
- [0003 — Движок анализа](docs/adr/0003-analysis-engine.md) — граница «факт ↔ язык»
- [0004 — Platform Control](docs/adr/0004-platform-control.md) — capability matrix, без пиксельной автоматизации

---

## Стек

| | |
|---|---|
| Язык | Python 3.12 |
| Пакеты | uv, pydantic-settings, Typer, Rich |
| RAG | Ollama `bge-m3`, LanceDB, PyArrow, watchdog |
| LLM / Vision | OpenAI или Ollama; `qwen2.5vl` для зрения |
| Рынок / график | MetaTrader5 API · MQL5 `PlatformBridge.mq5` |
| Telegram / HTTP | aiogram 3 · FastAPI + uvicorn |
| Голос / UI | faster-whisper · edge-tts · PyQt6 |
| Тесты | pytest |

Данные и vault остаются на машине; облако — только если явно выбран LLM-провайдер.

---

## Быстрый старт

**Нужно:** [uv](https://docs.astral.sh/uv/), [Ollama](https://ollama.com). Опционально — MetaTrader 5 и Telegram-бот.

```bash
uv sync
ollama pull bge-m3
# ollama pull qwen2.5vl:7b   # vision
# ollama pull qwen3:8b       # локальный чат

cp .env.example .env

uv run python -m services.kb.cli index
uv run python -m services.kb.cli search "правила отбора уровней"
uv run python -m services.kb.cli watch

uv run python -m services.kb.api                 # HTTP → :8010
uv run python -m services.tg_bot
uv run python -m services.desktop                # HUD
uv run python -m services.control.voice_operator # «Джарвис»
uv run python -m services.alerts
uv run python -m services.health
```

**Автозапуск (Windows):**

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install-autostart.ps1
schtasks /run /tn TradingAgent-Bot
```

Задачи: `TradingAgent-Bot`, `TradingAgent-KBWatch`, `TradingAgent-Alerts`, `TradingAgent-Jarvis`. Логи — `data\logs\`.

**Примеры команд:**

```text
нарисуй уровень на 4000
отметь order block
переключи на H1
проанализируй золото
что видишь на графике
Джарвис, нарисуй поддержку ниже
```

---

## Структура

```text
services/
  kb/          # RAG: vault → embeddings → LanceDB
  md/          # MT5 read-only
  analysis/    # фичи, движок, PNG
  journal/     # статистика и дисциплина
  tg_bot/      # Telegram
  control/     # мозг, intent, safety, adapters, MQL5-мост, voice
  desktop/     # PyQt6 HUD
  alerts/      # монитор уровней
  health/      # healthcheck
  common/      # LLM / STT / TTS
docs/adr/      # архитектурные решения
docs/specs/    # милстоуны M1–M9
tests/
scripts/       # автозапуск Windows
```

---

## Безопасность

- `.env` и `data/` в `.gitignore`
- `md` — только чтение рынка
- Рисование через MQL5 API, не UI-автоматизация
- Адаптеры декларируют `capabilities()`; неподдерживаемое отклоняется честно
- Торговля — четыре гейта; на проп/реал `order_send` не вызывается
- Telegram — allowlist `TG_ALLOWED_USER_IDS`

Скопируйте [`.env.example`](.env.example) → `.env`. Реальные токены в git не коммитьте.

---

## Милстоуны

| | | |
|---|---|---|
| M0 | Фундамент репозитория | ✅ |
| M1 | RAG по Obsidian vault | ✅ MVP |
| M2 | Telegram-бот | ✅ MVP |
| M3 | Рыночные данные (MT5) | ✅ MVP |
| M4 | Аналитический движок v1 | ✅ MVP |
| M5 | Журнал: статистика и дисциплина | ✅ MVP |
| M7-lite | График с уровнями в Telegram | ✅ |
| M8 | Проактивные алерты по уровням | ✅ |
| M8-lite | Автозапуск Windows | ✅ |
| M9 | Platform Control + demo-gated execution | ✅ |

---

## Принципы

1. **Vault > модель** — правила торговли задаёт пользователь.  
2. **Data-first** — рынок через API; vision — осознанный резерв.  
3. **Факт ≠ язык** — цены и уровни рождаются в коде.  
4. **Safety by design** — исполнение opt-in и многоуровнево заблокировано.  
5. **Решения через ADR** — каждое «почему так» задокументировано.

---

Personal / portfolio project. Без открытой лицензии на текущий момент.
