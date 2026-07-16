"""Telegram bot: aiogram 3, long polling, allowlist access, RAG answers."""

import asyncio
import logging
from collections import defaultdict, deque

from aiogram import Bot, Dispatcher, F
from aiogram.enums import ChatAction
from aiogram.filters import Command, CommandStart
from aiogram.types import Message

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
    "Команды: /reset — забыть контекст диалога, /stats — размер базы."
)


class BotApp:
    def __init__(self, settings: Settings, answerer: RagAnswerer, store: KBStore):
        self.settings = settings
        self.answerer = answerer
        self.store = store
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
