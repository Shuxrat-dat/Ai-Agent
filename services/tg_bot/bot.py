"""Telegram bot: aiogram 3, long polling, allowlist access, RAG answers."""

import asyncio
import logging
from collections import defaultdict, deque

from aiogram import Bot, Dispatcher, F
from aiogram.enums import ChatAction
from aiogram.filters import Command, CommandStart
from aiogram.types import FSInputFile, Message

from services.kb.store import KBStore

from .config import Settings
from .rag import RagAnswerer, RagError, split_for_telegram

logger = logging.getLogger(__name__)

DENIED_TEXT = (
    "⛔ Доступ не настроен. Ваш Telegram ID: {user_id}\n\n"
    "Владелец: добавьте его в .env — TG_ALLOWED_USER_IDS={user_id} — и перезапустите бота."
)
GREETING = (
    "Привет! Я Brain — ассистент по твоей торговой базе знаний (GERCHIK BRAIN).\n\n"
    "Спрашивай обычным текстом: «какие у меня правила отбора уровней?», "
    "«что записано про тильт?», «чек-лист перед входом».\n\n"
    "Команды: /analyze [символ] — анализ рынка по твоей методологии, "
    "/trades [дней] — статистика и дисциплина по реальным сделкам, "
    "/reset — забыть контекст диалога, /stats — размер базы."
)


class BotApp:
    def __init__(
        self,
        settings: Settings,
        answerer: RagAnswerer,
        store: KBStore,
        analyzer=None,  # callable(symbol) -> (text, chart_path|None); None = /analyze отключён
        journal=None,  # callable(days) -> str; None = /trades отключён
    ):
        self.settings = settings
        self.answerer = answerer
        self.store = store
        self.analyzer = analyzer
        self.journal = journal
        self.allowed = settings.allowed_ids()
        # chat_id -> rolling window of {"role","content"} messages
        maxlen = 2 * settings.history_turns
        self._history: dict[int, deque] = defaultdict(lambda: deque(maxlen=maxlen))
        self.dp = Dispatcher()
        self._register()

    def _is_allowed(self, message: Message) -> bool:
        return bool(message.from_user) and message.from_user.id in self.allowed

    async def _deny(self, message: Message) -> None:
        user_id = message.from_user.id if message.from_user else "?"
        logger.warning("Отказ в доступе: user_id=%s", user_id)
        await message.answer(DENIED_TEXT.format(user_id=user_id))

    def _register(self) -> None:
        dp = self.dp

        @dp.message(CommandStart())
        async def on_start(message: Message) -> None:
            if not self._is_allowed(message):
                await self._deny(message)
                return
            await message.answer(GREETING)

        @dp.message(Command("reset"))
        async def on_reset(message: Message) -> None:
            if not self._is_allowed(message):
                await self._deny(message)
                return
            self._history.pop(message.chat.id, None)
            await message.answer("Контекст диалога сброшен.")

        @dp.message(Command("stats"))
        async def on_stats(message: Message) -> None:
            if not self._is_allowed(message):
                await self._deny(message)
                return
            count = await asyncio.to_thread(self.store.count)
            await message.answer(f"В базе знаний {count} чанков из vault GERCHIK BRAIN.")

        @dp.message(Command("analyze"))
        async def on_analyze(message: Message) -> None:
            if not self._is_allowed(message):
                await self._deny(message)
                return
            if self.analyzer is None:
                await message.answer("Анализ рынка недоступен в этой сборке.")
                return
            parts = (message.text or "").split(maxsplit=1)
            symbol = parts[1].strip().upper() if len(parts) > 1 else "XAUUSD"
            await message.bot.send_chat_action(message.chat.id, ChatAction.TYPING)
            try:
                report_text, chart_path = await asyncio.to_thread(self.analyzer, symbol)
            except Exception as exc:  # noqa: BLE001 — ошибка одного анализа не роняет бота
                logger.exception("Analyze failed")
                await message.answer(f"⚠️ Анализ не удался: {exc}")
                return
            if chart_path:
                caption = report_text.splitlines()[0] if report_text else symbol
                await message.answer_photo(FSInputFile(chart_path), caption=caption)
            for part in split_for_telegram(report_text):
                await message.answer(part)

        @dp.message(Command("trades"))
        async def on_trades(message: Message) -> None:
            if not self._is_allowed(message):
                await self._deny(message)
                return
            if self.journal is None:
                await message.answer("Журнал сделок недоступен в этой сборке.")
                return
            parts = (message.text or "").split(maxsplit=1)
            days = int(parts[1]) if len(parts) > 1 and parts[1].strip().isdigit() else 30
            await message.bot.send_chat_action(message.chat.id, ChatAction.TYPING)
            try:
                summary = await asyncio.to_thread(self.journal, days)
            except Exception as exc:  # noqa: BLE001
                logger.exception("Journal failed")
                await message.answer(f"⚠️ Журнал не удался: {exc}")
                return
            for part in split_for_telegram(summary):
                await message.answer(part)

        @dp.message(F.text)
        async def on_question(message: Message) -> None:
            if not self._is_allowed(message):
                await self._deny(message)
                return
            question = (message.text or "").strip()
            if not question:
                return

            await message.bot.send_chat_action(message.chat.id, ChatAction.TYPING)
            history = list(self._history[message.chat.id])
            try:
                reply = await asyncio.to_thread(self.answerer.answer, question, history)
            except RagError as exc:
                await message.answer(f"⚠️ {exc}")
                return
            except Exception:  # noqa: BLE001 — бот не должен умирать от одного вопроса
                logger.exception("Unexpected error answering question")
                await message.answer("⚠️ Внутренняя ошибка — детали в логе процесса.")
                return

            self._history[message.chat.id].append({"role": "user", "content": question})
            self._history[message.chat.id].append({"role": "assistant", "content": reply})
            for part in split_for_telegram(reply):
                await message.answer(part)

    async def run(self) -> None:
        bot = Bot(token=self.settings.tg_bot_token)
        me = await bot.get_me()
        if self.allowed:
            logger.info("Бот @%s запущен; доступ: %s", me.username, sorted(self.allowed))
        else:
            logger.warning(
                "Бот @%s запущен, но TG_ALLOWED_USER_IDS пуст — всем будет показан их ID.",
                me.username,
            )
        await self.dp.start_polling(bot)
