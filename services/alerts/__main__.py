"""Монитор уровней: каждые N минут — снапшот watchlist → фичи → события → Telegram.

Запуск: uv run python -m services.alerts            (вечный цикл)
        uv run python -m services.alerts --once     (один проход, для проверки)

Без LLM в цикле: только детерминированный экстрактор — дёшево и не галлюцинирует.
Кулдаун на (символ, уровень, тип события); при закрытом рынке (старый тик) молчит."""

import json
import logging
import os
import sys
import time
from datetime import datetime, timedelta

from services.alerts.config import get_settings
from services.alerts.detector import detect_events, market_stale
from services.analysis.chart import render_chart
from services.analysis.features import extract_features
from services.md.client import MT5Client, MT5Error
from services.md.config import get_settings as md_settings
from services.tg_bot.config import get_settings as tg_settings

from .notify import TelegramNotifier

logger = logging.getLogger(__name__)


def load_state(path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"sent": {}, "last_price": {}}


def save_state(path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def run_cycle(settings, notifier: TelegramNotifier, state: dict) -> int:
    """Один проход по watchlist. Возвращает число отправленных алертов."""
    sent_count = 0
    now = datetime.now()
    cooldown = timedelta(minutes=settings.cooldown_minutes)

    try:
        with MT5Client(md_settings().terminal_path) as client:
            for symbol in settings.symbols():
                try:
                    snap = client.snapshot(symbol)
                except MT5Error as exc:
                    logger.warning("%s: снапшот не удался: %s", symbol, exc)
                    continue

                # «Рынок стоит» определяем по НЕобновлению тика между циклами — это
                # не зависит от часового пояса брокера (сравнение серверного времени
                # с локальным было ненадёжным). Нет нового тика за интервал → пропуск.
                tick_iso = snap["tick"].time.isoformat()
                prev_tick = state.setdefault("last_tick_time", {}).get(symbol)
                state["last_tick_time"][symbol] = tick_iso
                if market_stale(prev_tick, tick_iso):
                    logger.info("%s: тик не обновился — рынок стоит, пропуск", symbol)
                    continue

                feats = extract_features(symbol, snap)
                prev_price = state["last_price"].get(symbol)
                state["last_price"][symbol] = feats.price

                events = detect_events(
                    feats,
                    prev_price,
                    approach_atr_fraction=settings.approach_atr_fraction,
                    min_strength=settings.min_level_strength,
                )
                for event in events:
                    last_sent = state["sent"].get(event.key)
                    if last_sent and now - datetime.fromisoformat(last_sent) < cooldown:
                        continue
                    caption = event.message()
                    ok = False
                    try:
                        chart = render_chart(
                            feats.symbol, "H1", snap["candles"]["H1"], feats.levels,
                            feats.price, settings.data_dir / "charts",
                        )
                        ok = notifier.send_photo(chart, caption)
                    except Exception:
                        logger.exception("chart/send_photo failed — пробую текстом")
                    if not ok:
                        ok = notifier.send_text(caption)
                    if ok:
                        state["sent"][event.key] = now.isoformat(timespec="seconds")
                        sent_count += 1
                        logger.info("алерт: %s", caption)
                        if settings.voice:
                            try:
                                from services.common.tts import synthesize

                                audio = synthesize(
                                    caption.replace("⚠️", "Внимание!"),
                                    settings.data_dir / "voice" / "alert.mp3",
                                )
                                notifier.send_audio(audio, title=f"Алерт {symbol}")
                            except Exception:  # голос — бонус
                                logger.exception("alert TTS failed")
    except MT5Error as exc:
        logger.warning("MT5 недоступен: %s", exc)

    save_state(settings.state_path, state)
    return sent_count


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    settings = get_settings()
    tg = tg_settings()
    allowed = tg.allowed_ids_ordered()  # первый в списке = владелец
    if not tg.tg_bot_token or not allowed:
        sys.exit("Нужны TG_BOT_TOKEN и TG_ALLOWED_USER_IDS в .env")
    notifier = TelegramNotifier(tg.tg_bot_token, allowed[0])

    state = load_state(settings.state_path)
    once = "--once" in sys.argv

    logger.info(
        "Монитор уровней: %s · интервал %dс · кулдаун %d мин",
        ", ".join(settings.symbols()), settings.interval_seconds, settings.cooldown_minutes,
    )
    while True:
        sent = run_cycle(settings, notifier, state)
        if once:
            logger.info("Один проход завершён, алертов отправлено: %d", sent)
            break
        time.sleep(settings.interval_seconds)


if __name__ == "__main__":
    main()
