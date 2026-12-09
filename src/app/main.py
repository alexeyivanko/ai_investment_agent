import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.exceptions import TelegramNetworkError

from app.bot.handlers import WhitelistMiddleware, router
from app.config import get_settings
from app.db import Database, run_migrations
from app.llm.agent import Agent
from app.llm.client import create_llm_client
from app.llm.history import HistoryStore
from app.llm.prompts import PromptBuilder
from app.llm.tools import build_registry

logger = logging.getLogger("app")


async def wait_for_telegram(bot: Bot) -> None:
    """Ждёт доступности Telegram API с повторами (сеть может быть нестабильной).

    Неверный токен (TelegramUnauthorizedError) не повторяется: это фатальная ошибка.
    """
    delay = 2.0
    while True:
        try:
            me = await bot.get_me(request_timeout=15)
            logger.info("Telegram доступен, бот @%s", me.username)
            return
        except TelegramNetworkError as exc:
            logger.warning("Telegram API недоступен (%s), повтор через %.0f с", exc, delay)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 30.0)


async def main() -> None:
    settings = get_settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    allowed = settings.allowed_user_ids
    if not allowed:
        raise SystemExit("TELEGRAM_ALLOWED_USER_IDS пуст: бот не должен быть доступен всем")

    db = await Database.create(settings.database_url)
    try:
        applied = await run_migrations(db, settings.migrations_dir)
        logger.info("Применены миграции: %s", applied or "новых нет")

        agent = Agent(
            settings=settings,
            llm=create_llm_client(settings),
            tools=build_registry(db, settings.tz),
            history=HistoryStore(db, settings.history_max_messages),
            prompts=PromptBuilder(settings.documentation_dir),
        )

        session = AiohttpSession(
            proxy=settings.telegram_proxy, timeout=settings.telegram_request_timeout
        )
        bot = Bot(
            settings.telegram_bot_token,
            session=session,
            default=DefaultBotProperties(parse_mode=None),
        )
        dp = Dispatcher()
        dp.message.outer_middleware(WhitelistMiddleware(allowed))
        dp.include_router(router)

        try:
            await wait_for_telegram(bot)
            logger.info("Бот запущен (модель %s, %s)", settings.llm_model, settings.llm_base_url)
            await dp.start_polling(bot, agent=agent, allowed_updates=["message"])
        finally:
            await bot.session.close()
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
