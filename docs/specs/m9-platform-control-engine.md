# M9 — Platform Control Engine (управление платформами голосом/текстом)

Дата: 2026-07-16 · Статус: design + MVP-скелет · ADR: [0004-platform-control](../adr/0004-platform-control.md)

## Цель

Подсистема, превращающая естественную речь/текст в действия торговой платформы: рисование,
навигация по графику, чтение состояния, позже — торговые операции. Пользователь не лезет в
меню мышкой для рутинных действий. Приоритет платформ: MT5 → Thinkorswim → (TradingView, ATAS).

## Границы (читать первым)

- **Исполнение сделок — за явным гейтом.** По умолчанию движок НЕ отправляет приказы. Ранее
  весь проект был «только анализ»; заказчик расширил скоуп до операций — принимаем, но с
  жёсткой безопасностью и отдельным включением. Я (ассистент) никогда не отправляю реальный
  приказ на живой счёт «в порядке проверки»: тесты исполнения — только на демо и с явным «да».
- **Проп-счёт:** флаг `prop_account_mode` блокирует исполнение (правила FundedNext могут
  запрещать автоматизацию — нарушение = потеря челленджа). Рисование/чтение/анализ безопасны.
- **Честность возможностей:** движок опирается на `capabilities()` адаптера. Неподдержанное
  намерение → понятный отказ, а не имитация. Никаких «предполагаем, что платформа умеет».

## Архитектура и поток

```mermaid
flowchart TD
    A[Голос / Текст] --> B[Wake-word openWakeWord «Jarvis»]
    B --> C[STT faster-whisper]
    A2[Текст в Telegram] --> D
    C --> D[Intent Detection<br/>LLM → типизированная Command]
    D --> E[Валидация схемы + разрешение контекста<br/>«support ниже цены» → конкретный уровень]
    E --> F[Классификация риска + политика подтверждения]
    F -->|нужно| G[Подтверждение с контекстом]
    F -->|read-only/рисование| H[Роутер]
    G -->|да| H
    H --> I{Адаптер поддерживает<br/>capability?}
    I -->|нет| X[Честный отказ]
    I -->|да| J[Platform Adapter]
    J --> K[Исполнение<br/>MT5 Python / MQL5-EA / Schwab API]
    K --> L[ActionResult ok/fail]
    L --> M[Журнал + память + TTS-ответ]
```

## Компоненты

### 1. Command schema (`services/control/commands.py`)
Типизированные команды (pydantic): `ChartCommand`, `DrawCommand`, `ObjectCommand`,
`TradeCommand`, `QueryCommand` — каждая с `action` и параметрами. LLM переводит NL → Command
(structured output, JSON, валидируется — переиспользуем дисциплину валидатора чисел из M4).
Детерминированный быстрый парсер для частых шаблонов («нарисуй линию на 4100»).

### 2. Capability registry + Adapter interface (`services/control/adapter.py`)
`Capability` — перечисление атомарных умений (CHART_SYMBOL, DRAW_HLINE, DRAW_TRENDLINE,
DRAW_FIB, OBJECT_DELETE, TRADE_MARKET, ACCOUNT_STATE, …). `PlatformAdapter` — единый протокол:
`capabilities()`, `chart_state()`, `screenshot()`, `change_symbol()`, `change_timeframe()`,
`draw(...)`, `move_object()`, `delete_objects()`, `list_objects()`, `place_order()`,
`close_position()`, `positions()`, `account()`. Метод есть у всех, но вызывается лишь если
он в `capabilities()`; иначе роутер отдаёт честный отказ. Так переключение платформ не меняет
логику ИИ, а неподдержка видна заранее.

### 3. Context resolver (`services/control/context.py`)
Разрешает относительные намерения в конкретику через наш аналитический слой (M4):
«support ниже текущей цены» → ближайший сильный уровень поддержки из `extract_features`;
«продли текущую трендовую» → выбранный объект из состояния графика (MT5-EA отдаёт selected).

### 4. Safety / confirmation (`services/control/safety.py`)
Классы риска: `READ_ONLY` (авто), `REVERSIBLE` (рисование — авто; «удалить все рисунки» →
подтверждение), `IRREVERSIBLE_TRADE` (деньги — всегда подтверждение), `DESTRUCTIVE`
(close-all/delete-all — всегда подтверждение). Trusted-mode по умолчанию OFF; даже включённый
имеет жёсткие лимиты (max лот, max риск %, allowlist символов) и НИКОГДА не распространяется на
close-all/delete-all. Подтверждение — раунд-трип с контекстом: «5 позиций, +$485, закрыть все?».

### 5. Platform adapters (`services/control/adapters/`)
- `mt5_adapter.py` — Python-канал (данные/счёт; MVP: read-only состояние, позиции, счёт).
- `mt5_bridge.py` + `bridge/PlatformBridge.mq5` — сокет-мост к EA (рисование/навигация) — фаза 2.
- `schwab_adapter.py` — Schwab Trader API (приказы/данные ToS) — фаза 6.
- `tos_ui_adapter.py` — UI-автоматизация ToS (графика) — best-effort, отложено.

### 6. Voice operator (`services/control/voice_operator.py`) — фаза 4
openWakeWord слушает «Jarvis» → пишет фразу → STT → в пайплайн → TTS-ответ.

### 7. Vision (`services/control/vision.py`) — фаза 3
Скриншот → мультимодальный LLM для качественного разбора экрана; точные числа — из MT5 API.

## MQL5-мост (ядро рисования MT5)

EA `PlatformBridge.mq5` на графике слушает локальный сокет, принимает JSON
`{op, params, req_id}`, исполняет `ObjectCreate/ObjectMove/ObjectsDeleteAll/ChartSetSymbolPeriod/
ChartScreenShot/ChartNavigate`, возвращает `{req_id, ok, error}`. Python-адаптер — тонкий клиент.
ICT/SMC-объекты (OB, FVG, зоны, session box) собираются из прямоугольников/линий логикой в EA.

## MCP (по запросу заказчика)

Движок можно опубликовать как MCP-серверы (drawing, chart-state, market-data, screenshot,
trading, voice) поверх тех же адаптеров — тогда любой MCP-клиент (в т.ч. Claude) вызывает
функции платформы как инструменты. Это транспорт-фасад, не необходимость для собственного бота;
внедрять после фазы 2, когда адаптеры стабильны. Гейты безопасности остаются на уровне движка.

## Роадмап MVP → полный контроль

| Фаза | Содержание | Деньги? | Зависимости |
|---|---|---|---|
| 0 | Дизайн + скелет: Command, Capability, Adapter, safety, read-only MT5 | нет | — |
| 1 | Intent-пайплайн (LLM→Command), context resolver, роутер, подтверждения; текстовые команды в боте | нет | 0 |
| 2 | MQL5-EA-мост: рисование (hline/trend/rect/fib/text, move/delete, snap) + навигация (символ/ТФ/зум/скролл) + скриншот графика | нет | 1 |
| 3 | Зрение: скриншот → мультимодальный разбор, слияние с состоянием MT5 | нет | 2 |
| 4 | Голосовой оператор: wake-word «Jarvis» + полный голосовой цикл | нет | 1–3 |
| 5 | **Торговые команды MT5** (order_send): демо-first, prop-guard, подтверждение, лимиты риска | **да** | 1, явное «да» |
| 6 | Thinkorswim: Schwab API (приказы/данные, OAuth); UI-графика best-effort | да | 5 |
| 7 | TradingView / ATAS | зависит | — |

## Критерии приёмки фазы 0 (эта поставка)

1. `Capability`, `PlatformAdapter`, типизированные Command, классификатор риска и политика
   подтверждения — реализованы и покрыты тестами.
2. Read-only MT5-адаптер отдаёт состояние/позиции/счёт и декларирует ТОЛЬКО реально
   поддержанные возможности (без DRAW_*/TRADE_* — они появятся в фазах 2/5).
3. Роутер на неподдержанное намерение возвращает честный отказ (тест).
4. Никакого кода, отправляющего реальные приказы, в этой поставке нет.

## Тестирование, логи, конфиг

- Юнит-тесты: классификация риска, гейтинг по capability, разрешение контекста на синтетике.
- Каждая команда → jsonl-журнал (intent, разрешённые параметры, риск, подтверждение, результат).
- Конфиг (`.env`, prefix `CONTROL_`): `trusted_mode` (off), `prop_account_mode` (on),
  `max_lot`, `max_risk_pct`, `symbol_allowlist`, `wake_word`, `voice`.
