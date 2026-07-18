"""Telegram bot: aiogram 3, long polling, allowlist access, RAG answers."""

import asyncio
import logging
import re
from collections import defaultdict, deque

from aiogram import Bot, Dispatcher, F
from aiogram.enums import ChatAction
from aiogram.filters import Command, CommandStart
from aiogram.types import FSInputFile, Message

from services.control.brain import wants_analysis
from services.control.vision import wants_vision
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
    "Спрашивай текстом или голосовым сообщением: «какие у меня правила отбора уровней?», "
    "«что записано про тильт?», «чек-лист перед входом». На голос отвечу голосом.\n\n"
    "Команды: /analyze [символ] — анализ рынка по твоей методологии, "
    "/see — скриншот графика с описанием, "
    "/trades [дней] — статистика и дисциплина по реальным сделкам, "
    "/reset — забыть контекст диалога, /stats — размер базы.\n\n"
    "Управление графиком — обычной фразой: «нарисуй уровень на 4000», "
    "«отметь order block», «переключи на H1», «удали все рисунки».\n\n"
    "Анализ и зрение тоже фразой: «проанализируй золото», «что видишь на графике».\n\n"
    "Проверить, всё ли живо: /health. Помощь: /help."
)


class BotApp:
    def __init__(
        self,
        settings: Settings,
        answerer: RagAnswerer,
        store: KBStore,
        analyzer=None,  # callable(symbol) -> (text, chart_path|None); None = /analyze отключён
        journal=None,  # callable(days) -> str; None = /trades отключён
        transcriber=None,  # Transcriber; None = голосовые не принимаются
        voice_dir=None,  # Path для временных аудиофайлов
        operator=None,  # ControlOperator; None = команды управления графиком отключены
    ):
        self.settings = settings
        self.answerer = answerer
        self.store = store
        self.analyzer = analyzer
        self.journal = journal
        self.transcriber = transcriber
        self.voice_dir = voice_dir
        self.operator = operator
        self._pending_command: dict[int, object] = {}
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

        @dp.message(Command("help"))
        async def on_help(message: Message) -> None:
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
            await self._do_analyze(message, symbol)

        @dp.message(Command("health"))
        async def on_health(message: Message) -> None:
            if not self._is_allowed(message):
                await self._deny(message)
                return
            await message.bot.send_chat_action(message.chat.id, ChatAction.TYPING)

            def check() -> str:
                from services.health.checks import run_all
                from services.health.report import format_health

                return format_health(run_all())

            summary = await asyncio.to_thread(check)
            for part in split_for_telegram(summary):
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

        @dp.message(Command("see"))
        async def on_see(message: Message) -> None:
            if not self._is_allowed(message):
                await self._deny(message)
                return
            if self.operator is None:
                await message.answer("Зрение недоступно в этой сборке.")
                return
            await self._do_see(message)

        @dp.message(F.voice)
        async def on_voice(message: Message) -> None:
            if not self._is_allowed(message):
                await self._deny(message)
                return
            if self.transcriber is None or self.voice_dir is None:
                await message.answer("Голосовые сообщения не поддерживаются в этой сборке.")
                return
            await message.bot.send_chat_action(message.chat.id, ChatAction.TYPING)
            audio_in = self.voice_dir / f"in-{message.chat.id}.ogg"
            audio_in.parent.mkdir(parents=True, exist_ok=True)
            try:
                await message.bot.download(message.voice, destination=str(audio_in))
                question = await asyncio.to_thread(self.transcriber.transcribe, audio_in)
            except Exception:  # noqa: BLE001
                logger.exception("Voice transcription failed")
                await message.answer("⚠️ Не смог распознать голосовое — попробуйте ещё раз.")
                return
            if not question:
                await message.answer("Не расслышал — в сообщении нет речи.")
                return
            await message.answer(f"🎙 Услышал: «{question}»")
            await self._respond(message, question, reply_voice=True)

        @dp.message(F.text)
        async def on_question(message: Message) -> None:
            if not self._is_allowed(message):
                await self._deny(message)
                return
            question = (message.text or "").strip()
            if not question:
                return
            await self._respond(message, question, reply_voice=False)

    async def _respond(self, message: Message, question: str, reply_voice: bool) -> None:
        # 1. Подтверждение ожидающей команды управления
        pending = self._pending_command.get(message.chat.id)
        if pending is not None and self.operator is not None:
            if re.fullmatch(r"\s*(да|yes|подтверждаю|ок|давай)\s*[.!]*", question.lower()):
                self._pending_command.pop(message.chat.id, None)
                reply = await asyncio.to_thread(self.operator.confirm, pending)
                await self._send(message, reply.text, reply_voice)
                return
            if re.fullmatch(r"\s*(нет|no|отмена|отставить)\s*[.!]*", question.lower()):
                self._pending_command.pop(message.chat.id, None)
                await message.answer("Отменено.")
                return

        # 2. Команда управления графиком (перехват до RAG)
        if self.operator is not None:
            try:
                reply = await asyncio.to_thread(self.operator.handle, question)
            except Exception:  # noqa: BLE001 — сбой оператора не должен ломать чат
                logger.exception("Control operator failed")
                reply = None
            if reply is not None and reply.is_command:
                if reply.pending is not None:
                    self._pending_command[message.chat.id] = reply.pending
                await self._send(message, reply.text, reply_voice)
                return

        # 3. Зрение свободным текстом: «что видишь на графике»
        if self.operator is not None and wants_vision(question):
            await self._do_see(message)
            return

        # 4. Анализ свободным текстом: «проанализируй золото», «что по рынку»
        if self.analyzer is not None:
            symbol = wants_analysis(question)
            if symbol is not None:
                await self._do_analyze(message, symbol)
                return

        # 5. Обычный вопрос к базе знаний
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
        await self._send(message, reply, reply_voice)

    async def _do_analyze(self, message: Message, symbol: str) -> None:
        if self.analyzer is None:
            await message.answer("Анализ рынка недоступен в этой сборке.")
            return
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

    async def _do_see(self, message: Message) -> None:
        await message.bot.send_chat_action(message.chat.id, ChatAction.TYPING)

        def look() -> tuple[str, str]:
            from services.control.vision import build_facts_line, capture_chart, describe_chart
            from services.kb.config import get_settings as kb_get

            shot = capture_chart(self.operator.adapter.bridge, kb_get().data_dir / "screenshots")
            return str(shot), describe_chart(shot, build_facts_line())

        try:
            shot_path, description = await asyncio.to_thread(look)
        except Exception as exc:  # noqa: BLE001
            logger.exception("Vision failed")
            await message.answer(f"⚠️ Не получилось посмотреть на график: {exc}")
            return
        await message.answer_photo(FSInputFile(shot_path), caption="Скриншот терминала")
        for part in split_for_telegram(description):
            await message.answer(part)

    async def _send(self, message: Message, text: str, reply_voice: bool) -> None:
        for part in split_for_telegram(text):
            await message.answer(part)
        if reply_voice and self.voice_dir is not None:
            try:
                from services.common.tts import synthesize_async

                speech = text.split("📚")[0].strip()[:800]  # пути заметок не озвучиваем
                audio_out = await synthesize_async(
                    speech, self.voice_dir / f"out-{message.chat.id}.mp3"
                )
                await message.answer_audio(FSInputFile(audio_out), title="Голосовой ответ")
            except Exception:  # noqa: BLE001 — голос — бонус, не критический путь
                logger.exception("TTS reply failed")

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
